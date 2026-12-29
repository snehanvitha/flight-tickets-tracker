"""Scrapy item pipeline that normalizes currencies, computes price/km, and writes to DuckDB."""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any

from farepulse.config import DEFAULT_DB_PATH, load_routes_config, normalize_to_usd
from farepulse.db import FarePulseDB
from farepulse.models import FlightOffer, make_offer_id, utcnow_iso

logger = logging.getLogger(__name__)


def _compute_days_until(dep_date: str, obs_date: str) -> int:
    try:
        dep = date.fromisoformat(dep_date[:10])
        obs = date.fromisoformat(obs_date[:10])
        return max(0, (dep - obs).days)
    except ValueError:
        return 0


def item_to_flight_offer(
    raw: dict[str, Any],
    distance_map: dict[str, int] | None = None,
    observed_at: str | None = None,
) -> FlightOffer:
    """Convert a parsed dictionary or Scrapy item into a normalized FlightOffer."""
    origin = str(raw.get("origin") or "").strip().upper()
    destination = str(raw.get("destination") or "").strip().upper()
    route_code = f"{origin}-{destination}"

    if distance_map is None:
        routes, _, _, _ = load_routes_config()
        distance_map = {r.route_code: r.distance_km for r in routes}

    dist_km = int(raw.get("distance_km") or distance_map.get(route_code) or 1500)
    price_orig = float(raw.get("price_original") or 0.0)
    currency = str(raw.get("currency_original") or "USD").strip().upper()
    price_usd = normalize_to_usd(price_orig, currency)
    price_per_km = round(price_usd / max(1, dist_km), 4)

    obs_iso = observed_at or utcnow_iso()
    obs_date = obs_iso[:10]
    dep_date = str(raw.get("departure_date") or obs_date)[:10]
    airline = str(raw.get("airline") or "Unknown Airline").strip()
    flight_no = str(raw.get("flight_number") or "N/A").strip().upper()
    cabin = str(raw.get("cabin_class") or "Economy").strip().title()
    data_source = str(raw.get("data_source") or "html_scrape")

    seats_raw = raw.get("seats_remaining")
    try:
        seats = int(seats_raw) if seats_raw is not None and str(seats_raw).strip() != "" else None
    except (TypeError, ValueError):
        seats = None

    return FlightOffer(
        offer_id=make_offer_id(origin, destination, dep_date, airline, flight_no, cabin, obs_date, data_source),
        origin=origin,
        destination=destination,
        route_code=route_code,
        departure_date=dep_date,
        departure_time=str(raw.get("departure_time") or "09:00")[:5],
        arrival_time=str(raw.get("arrival_time") or "12:00")[:5],
        airline=airline,
        flight_number=flight_no,
        cabin_class=cabin,
        stops=max(0, int(raw.get("stops") or 0)),
        stop_cities=str(raw.get("stop_cities") or ""),
        duration_minutes=max(1, int(raw.get("duration_minutes") or 120)),
        price_original=round(price_orig, 2),
        currency_original=currency,
        price_usd=price_usd,
        distance_km=dist_km,
        price_per_km=price_per_km,
        baggage_included=bool(raw.get("baggage_included", True)),
        refundable=bool(raw.get("refundable", False)),
        seats_remaining=seats,
        booking_url=str(raw.get("booking_url") or ""),
        observed_at=obs_iso,
        observed_date=obs_date,
        days_until_departure=_compute_days_until(dep_date, obs_date),
        data_source=data_source,
        metadata=dict(raw.get("metadata") or {}),
    )


class FarePulseDuckDBPipeline:
    """Batches scraped FlightOfferItems into DuckDB."""

    def __init__(self, db_path: str = str(DEFAULT_DB_PATH), batch_size: int = 50) -> None:
        self.db_path = db_path
        self.batch_size = batch_size
        self.db: FarePulseDB | None = None
        self._buffer: list[FlightOffer] = []
        self._distance_map: dict[str, int] = {}
        self._total = 0

    @classmethod
    def from_crawler(cls, crawler: Any) -> "FarePulseDuckDBPipeline":
        db_path = crawler.settings.get("FAREPULSE_DB_PATH", str(DEFAULT_DB_PATH))
        return cls(db_path=str(db_path))

    def open_spider(self, spider: Any) -> None:
        routes, _, _, _ = load_routes_config()
        self._distance_map = {r.route_code: r.distance_km for r in routes}
        self.db = FarePulseDB(self.db_path)
        self._buffer = []
        self._total = 0

    def process_item(self, item: Any, spider: Any) -> Any:
        offer = item_to_flight_offer(dict(item), distance_map=self._distance_map)
        if not offer.origin or not offer.destination or offer.price_usd <= 0:
            return item
        self._buffer.append(offer)
        if len(self._buffer) >= self.batch_size:
            self._flush()
        return item

    def close_spider(self, spider: Any) -> None:
        self._flush()
        logger.info("Spider %s persisted %d flight offers to %s", spider.name, self._total, self.db_path)
        if self.db is not None:
            self.db.close()
            self.db = None

    def _flush(self) -> None:
        if not self._buffer or self.db is None:
            return
        self._total += self.db.upsert_offers(self._buffer)
        self._buffer.clear()
