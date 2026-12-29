"""Typed data models for FarePulse."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def make_offer_id(
    origin: str,
    destination: str,
    departure_date: str,
    airline: str,
    flight_number: str,
    cabin_class: str,
    observed_date: str,
    data_source: str,
) -> str:
    raw = (
        f"{origin.upper()}:{destination.upper()}:{departure_date}:"
        f"{airline.lower()}:{flight_number.upper()}:{cabin_class.lower()}:"
        f"{observed_date}:{data_source}"
    )
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


@dataclass
class FlightOffer:
    """Normalized flight fare observation stored in DuckDB."""

    offer_id: str
    origin: str
    destination: str
    route_code: str
    departure_date: str  # YYYY-MM-DD
    departure_time: str  # HH:MM
    arrival_time: str  # HH:MM
    airline: str
    flight_number: str
    cabin_class: str  # Economy, Premium Economy, Business
    stops: int
    stop_cities: str
    duration_minutes: int
    price_original: float
    currency_original: str
    price_usd: float
    distance_km: int
    price_per_km: float
    baggage_included: bool
    refundable: bool
    seats_remaining: int | None
    booking_url: str
    observed_at: str = field(default_factory=utcnow_iso)
    observed_date: str = ""
    days_until_departure: int = 0
    data_source: str = "seed"  # "seed", "html_scrape", "amadeus_api"
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
