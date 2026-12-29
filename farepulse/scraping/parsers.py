"""HTML fare-table and Schema.org Flight JSON-LD parsers."""

from __future__ import annotations

import json
import re
from typing import Any

from bs4 import BeautifulSoup

_DURATION_ISO_RE = re.compile(r"PT(?:(\d+)H)?(?:(\d+)M)?", re.IGNORECASE)
_DURATION_HUMAN_RE = re.compile(r"(?:(\d+)\s*h)?\s*(?:(\d+)\s*m)?", re.IGNORECASE)
_PRICE_RE = re.compile(r"([€$£₹]|USD|EUR|GBP|INR|AED|SGD|JPY)?\s*([\d,]+(?:\.\d{1,2})?)", re.IGNORECASE)
_STOPS_RE = re.compile(r"(\d+)\s*stop", re.IGNORECASE)


def parse_duration_minutes(raw: str | int | None) -> int:
    """Parse ISO-8601 durations (PT2H15M) or human strings (2h 15m, 135m) into minutes."""
    if raw is None:
        return 0
    if isinstance(raw, (int, float)):
        return max(0, int(raw))
    text = str(raw).strip()
    if text.isdigit():
        return int(text)

    iso_match = _DURATION_ISO_RE.fullmatch(text)
    if iso_match and (iso_match.group(1) or iso_match.group(2)):
        hours = int(iso_match.group(1) or 0)
        mins = int(iso_match.group(2) or 0)
        return hours * 60 + mins

    h_match = _DURATION_HUMAN_RE.search(text)
    if h_match and (h_match.group(1) or h_match.group(2)):
        hours = int(h_match.group(1) or 0)
        mins = int(h_match.group(2) or 0)
        return hours * 60 + mins
    return 0


def parse_price(raw: str | float | int | None, default_currency: str = "USD") -> tuple[float, str]:
    """Extract numeric fare amount and currency code from strings like '$249.50' or '₹5,890'."""
    if raw is None:
        return 0.0, default_currency
    if isinstance(raw, (int, float)):
        return float(raw), default_currency
    text = str(raw).strip()
    match = _PRICE_RE.search(text)
    if not match:
        return 0.0, default_currency
    cur_raw = (match.group(1) or default_currency).strip().upper()
    sym_map = {"$": "USD", "€": "EUR", "£": "GBP", "₹": "INR", "¥": "JPY"}
    currency = sym_map.get(cur_raw, cur_raw)
    amount = float(match.group(2).replace(",", ""))
    return amount, currency


def parse_stops(raw: str | int | None) -> int:
    """Normalize 'Nonstop' / 'Direct' / '1 stop' / '2' into an integer stop count."""
    if raw is None:
        return 0
    if isinstance(raw, int):
        return max(0, raw)
    text = str(raw).strip().lower()
    if text.isdigit():
        return int(text)
    if "nonstop" in text or "non-stop" in text or "direct" in text:
        return 0
    match = _STOPS_RE.search(text)
    if match:
        return int(match.group(1))
    return 0


def _split_iso_datetime(value: str | None) -> tuple[str, str]:
    if not value:
        return "", "00:00"
    raw = str(value).strip()
    if "T" in raw:
        date_part, time_part = raw.split("T", 1)
        return date_part[:10], time_part[:5]
    return raw[:10], "00:00"


def _extract_json_ld_objects(soup: BeautifulSoup) -> list[dict[str, Any]]:
    objects: list[dict[str, Any]] = []
    for tag in soup.find_all("script", type="application/ld+json"):
        raw = (tag.string or tag.get_text() or "").strip()
        if not raw:
            continue
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, list):
            objects.extend(item for item in payload if isinstance(item, dict))
        elif isinstance(payload, dict):
            if "@graph" in payload and isinstance(payload["@graph"], list):
                objects.extend(item for item in payload["@graph"] if isinstance(item, dict))
            else:
                objects.append(payload)
    return objects


def parse_json_ld_flights(html_text: str, source_url: str = "") -> list[dict[str, Any]]:
    """Extract flight offers encoded in Schema.org `Flight` JSON-LD blocks."""
    soup = BeautifulSoup(html_text or "", "lxml")
    results: list[dict[str, Any]] = []

    for obj in _extract_json_ld_objects(soup):
        obj_type = str(obj.get("@type", "")).lower()
        if obj_type != "flight":
            continue

        dep_airport = obj.get("departureAirport") or {}
        arr_airport = obj.get("arrivalAirport") or {}
        provider = obj.get("provider") or {}
        offers = obj.get("offers") or {}
        if isinstance(offers, list):
            offers = offers[0] if offers else {}

        dep_date, dep_time = _split_iso_datetime(obj.get("departureTime"))
        _, arr_time = _split_iso_datetime(obj.get("arrivalTime"))
        price_val, currency = parse_price(
            offers.get("price"),
            default_currency=str(offers.get("priceCurrency") or "USD").upper(),
        )

        origin = str(dep_airport.get("iataCode") or "").upper()
        destination = str(arr_airport.get("iataCode") or "").upper()
        if not origin or not destination or price_val <= 0:
            continue

        results.append(
            {
                "origin": origin,
                "destination": destination,
                "departure_date": dep_date,
                "departure_time": dep_time,
                "arrival_time": arr_time,
                "airline": str(provider.get("name") or "Unknown Airline"),
                "flight_number": str(obj.get("flightNumber") or "N/A"),
                "cabin_class": str(obj.get("cabinClass") or offers.get("category") or "Economy"),
                "stops": parse_stops(obj.get("stops", 0)),
                "stop_cities": str(obj.get("stopCities") or ""),
                "duration_minutes": parse_duration_minutes(obj.get("estimatedFlightDuration")),
                "price_original": price_val,
                "currency_original": currency,
                "baggage_included": bool(obj.get("baggageIncluded", True)),
                "refundable": bool(obj.get("refundable", False)),
                "seats_remaining": offers.get("inventoryLevel"),
                "booking_url": str(offers.get("url") or source_url),
                "data_source": "html_scrape",
                "metadata": {"format": "json_ld", "source_url": source_url},
            }
        )
    return results


def parse_html_fare_table(html_text: str, source_url: str = "") -> list[dict[str, Any]]:
    """Extract flight rows from semantic HTML tables tagged with `data-flight-table` or matching headers."""
    soup = BeautifulSoup(html_text or "", "lxml")
    tables = soup.find_all("table", attrs={"data-flight-table": True})
    if not tables:
        tables = soup.find_all("table")

    results: list[dict[str, Any]] = []
    for table in tables:
        header_row = table.find("tr")
        if not header_row:
            continue
        headers = [th.get_text(" ", strip=True).lower() for th in header_row.find_all(["th", "td"])]
        if not any(h in headers for h in ("price", "fare")) or not any(
            h in headers for h in ("origin", "from", "route")
        ):
            continue

        for tr in table.find_all("tr")[1:]:
            cells = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
            if len(cells) < len(headers):
                continue
            row = dict(zip(headers, cells))

            route_raw = row.get("route", "")
            if route_raw and ("-" in route_raw or "→" in route_raw):
                parts = re.split(r"\s*(?:-|→|to)\s*", route_raw, maxsplit=1)
                origin, destination = parts[0].strip().upper(), parts[1].strip().upper()
            else:
                origin = (row.get("origin") or row.get("from") or "").strip().upper()
                destination = (row.get("destination") or row.get("to") or "").strip().upper()

            price_raw = row.get("price") or row.get("fare") or ""
            price_val, currency = parse_price(price_raw, default_currency=(row.get("currency") or "USD"))
            if not origin or not destination or price_val <= 0:
                continue

            link_tag = tr.find("a", href=True)
            booking_url = str(link_tag["href"]) if link_tag else source_url
            bag_raw = (row.get("baggage") or "").lower()
            ref_raw = (row.get("refundable") or "").lower()

            results.append(
                {
                    "origin": origin,
                    "destination": destination,
                    "departure_date": (row.get("date") or row.get("departure_date") or "").strip(),
                    "departure_time": (row.get("dep_time") or row.get("departure_time") or "09:00").strip(),
                    "arrival_time": (row.get("arr_time") or row.get("arrival_time") or "12:00").strip(),
                    "airline": (row.get("airline") or row.get("carrier") or "Unknown Airline").strip(),
                    "flight_number": (row.get("flight") or row.get("flight_number") or "N/A").strip(),
                    "cabin_class": (row.get("cabin") or row.get("cabin_class") or "Economy").strip(),
                    "stops": parse_stops(row.get("stops", 0)),
                    "stop_cities": (row.get("stop_cities") or "").strip(),
                    "duration_minutes": parse_duration_minutes(row.get("duration") or "120m"),
                    "price_original": price_val,
                    "currency_original": currency,
                    "baggage_included": bag_raw in ("yes", "true", "included", "1", "checked"),
                    "refundable": ref_raw in ("yes", "true", "refundable", "1"),
                    "seats_remaining": None,
                    "booking_url": booking_url,
                    "data_source": "html_scrape",
                    "metadata": {"format": "html_table", "source_url": source_url},
                }
            )
    return results


def parse_public_flight_page(html_text: str, source_url: str = "") -> list[dict[str, Any]]:
    """Parse both Schema.org JSON-LD blocks and semantic HTML fare tables from a page."""
    return [
        *parse_json_ld_flights(html_text, source_url=source_url),
        *parse_html_fare_table(html_text, source_url=source_url),
    ]
