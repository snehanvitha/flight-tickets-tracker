"""Optional official Amadeus Flight Offers Self-Service API connector (stdlib urllib)."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from farepulse.scraping.parsers import parse_duration_minutes

_TOKEN_URLS = {
    "test": "https://test.api.amadeus.com/v1/security/oauth2/token",
    "prod": "https://api.amadeus.com/v1/security/oauth2/token",
}
_SEARCH_URLS = {
    "test": "https://test.api.amadeus.com/v2/shopping/flight-offers",
    "prod": "https://api.amadeus.com/v2/shopping/flight-offers",
}


def parse_amadeus_response(
    payload: dict[str, Any],
    origin: str,
    destination: str,
    departure_date: str,
    cabin_class: str = "ECONOMY",
) -> list[dict[str, Any]]:
    """Parse Amadeus Flight Offers JSON response into normalized offer dicts."""
    carriers = (payload.get("dictionaries") or {}).get("carriers") or {}
    results: list[dict[str, Any]] = []

    for offer in payload.get("data", []) or []:
        itineraries = offer.get("itineraries") or []
        if not itineraries:
            continue
        outbound = itineraries[0]
        segments = outbound.get("segments") or []
        if not segments:
            continue

        first_seg = segments[0]
        last_seg = segments[-1]
        dep_iso = str((first_seg.get("departure") or {}).get("at") or "")
        arr_iso = str((last_seg.get("arrival") or {}).get("at") or "")
        carrier_code = str(first_seg.get("carrierCode") or "XX")
        airline_name = str(carriers.get(carrier_code) or carrier_code).title()
        flight_no = f"{carrier_code}{first_seg.get('number', '')}"

        stops = max(0, len(segments) - 1)
        stop_cities = ",".join(
            str((seg.get("arrival") or {}).get("iataCode") or "")
            for seg in segments[:-1]
        )

        price_block = offer.get("price") or {}
        total_price = float(price_block.get("grandTotal") or price_block.get("total") or 0.0)
        currency = str(price_block.get("currency") or "USD").upper()
        if total_price <= 0:
            continue

        traveler_pricings = offer.get("travelerPricings") or []
        baggage_inc = False
        if traveler_pricings:
            fare_details = (traveler_pricings[0].get("fareDetailsBySegment") or [{}])[0]
            bags = fare_details.get("includedCheckedBags") or {}
            baggage_inc = bool(bags.get("quantity", 0) > 0 or bags.get("weight", 0) > 0)

        results.append(
            {
                "origin": origin.upper(),
                "destination": destination.upper(),
                "departure_date": dep_iso[:10] if dep_iso else departure_date,
                "departure_time": dep_iso[11:16] if len(dep_iso) >= 16 else "00:00",
                "arrival_time": arr_iso[11:16] if len(arr_iso) >= 16 else "00:00",
                "airline": airline_name,
                "flight_number": flight_no,
                "cabin_class": cabin_class.replace("_", " ").title(),
                "stops": stops,
                "stop_cities": stop_cities,
                "duration_minutes": parse_duration_minutes(outbound.get("duration")),
                "price_original": total_price,
                "currency_original": currency,
                "baggage_included": baggage_inc,
                "refundable": False,
                "seats_remaining": offer.get("numberOfBookableSeats"),
                "booking_url": "",
                "data_source": "amadeus_api",
                "metadata": {"offer_api_id": offer.get("id"), "carrier_code": carrier_code},
            }
        )
    return results


class AmadeusClient:
    """Zero-dependency client for the official Amadeus Self-Service Flight Offers API."""

    def __init__(
        self,
        client_id: str | None = None,
        client_secret: str | None = None,
        env: str = "test",
    ) -> None:
        self.client_id = client_id or os.getenv("AMADEUS_CLIENT_ID", "")
        self.client_secret = client_secret or os.getenv("AMADEUS_CLIENT_SECRET", "")
        self.env = env if env in ("test", "prod") else "test"
        self._token: str | None = None

    @property
    def is_configured(self) -> bool:
        return bool(self.client_id and self.client_secret)

    def _get_token(self) -> str:
        if self._token:
            return self._token
        if not self.is_configured:
            raise RuntimeError(
                "Missing AMADEUS_CLIENT_ID / AMADEUS_CLIENT_SECRET environment variables. "
                "Register for a free Amadeus Self-Service test key or run `farepulse seed` / `farepulse scrape`."
            )
        body = urllib.parse.urlencode(
            {
                "grant_type": "client_credentials",
                "client_id": self.client_id,
                "client_secret": self.client_secret,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            _TOKEN_URLS[self.env],
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        self._token = str(data["access_token"])
        return self._token

    def search_flights(
        self,
        origin: str,
        destination: str,
        departure_date: str,
        adults: int = 1,
        cabin_class: str = "ECONOMY",
        max_results: int = 15,
    ) -> list[dict[str, Any]]:
        token = self._get_token()
        params = urllib.parse.urlencode(
            {
                "originLocationCode": origin.upper(),
                "destinationLocationCode": destination.upper(),
                "departureDate": departure_date,
                "adults": adults,
                "travelClass": cabin_class.upper(),
                "currencyCode": "USD",
                "max": max_results,
            }
        )
        req = urllib.request.Request(
            f"{_SEARCH_URLS[self.env]}?{params}",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=25) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        return parse_amadeus_response(
            payload,
            origin=origin,
            destination=destination,
            departure_date=departure_date,
            cabin_class=cabin_class,
        )
