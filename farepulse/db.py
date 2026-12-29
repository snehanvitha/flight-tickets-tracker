"""DuckDB analytical warehouse for FarePulse."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Mapping, Sequence

import duckdb
import pandas as pd

from farepulse.config import DEFAULT_DB_PATH, ensure_data_dir
from farepulse.models import FlightOffer, utcnow_iso

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS crawl_runs (
    run_id VARCHAR PRIMARY KEY,
    started_at VARCHAR,
    finished_at VARCHAR,
    source VARCHAR,
    offers_ingested INTEGER DEFAULT 0,
    routes_covered INTEGER DEFAULT 0,
    status VARCHAR,
    notes VARCHAR
);

CREATE TABLE IF NOT EXISTS flight_offers (
    offer_id VARCHAR PRIMARY KEY,
    origin VARCHAR,
    destination VARCHAR,
    route_code VARCHAR,
    departure_date VARCHAR,
    departure_time VARCHAR,
    arrival_time VARCHAR,
    airline VARCHAR,
    flight_number VARCHAR,
    cabin_class VARCHAR,
    stops INTEGER,
    stop_cities VARCHAR,
    duration_minutes INTEGER,
    price_original DOUBLE,
    currency_original VARCHAR,
    price_usd DOUBLE,
    distance_km INTEGER,
    price_per_km DOUBLE,
    baggage_included BOOLEAN,
    refundable BOOLEAN,
    seats_remaining INTEGER,
    booking_url VARCHAR,
    observed_at VARCHAR,
    observed_date VARCHAR,
    days_until_departure INTEGER,
    data_source VARCHAR,
    metadata_json VARCHAR
);

CREATE TABLE IF NOT EXISTS eval_runs (
    eval_id VARCHAR PRIMARY KEY,
    evaluated_at VARCHAR,
    model_name VARCHAR,
    report_json VARCHAR
);
"""


class FarePulseDB:
    """Typed wrapper around embedded DuckDB for flight fare storage and SQL analytics."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        if str(self.db_path) != ":memory:":
            ensure_data_dir(self.db_path)
        self.conn = duckdb.connect(str(self.db_path))
        self.conn.execute(SCHEMA_SQL)

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "FarePulseDB":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def start_run(self, source: str, notes: str = "") -> str:
        run_id = uuid.uuid4().hex[:12]
        self.conn.execute(
            """
            INSERT INTO crawl_runs (run_id, started_at, source, status, notes)
            VALUES (?, ?, ?, 'running', ?)
            """,
            [run_id, utcnow_iso(), source, notes],
        )
        return run_id

    def finish_run(
        self,
        run_id: str,
        offers_ingested: int,
        routes_covered: int,
        status: str = "completed",
        notes: str = "",
    ) -> None:
        self.conn.execute(
            """
            UPDATE crawl_runs
            SET finished_at = ?,
                offers_ingested = ?,
                routes_covered = ?,
                status = ?,
                notes = CASE WHEN ? <> '' THEN ? ELSE notes END
            WHERE run_id = ?
            """,
            [utcnow_iso(), offers_ingested, routes_covered, status, notes, notes, run_id],
        )

    def upsert_offers(self, offers: Sequence[FlightOffer]) -> int:
        if not offers:
            return 0
        records = [
            {
                "offer_id": o.offer_id,
                "origin": o.origin.upper(),
                "destination": o.destination.upper(),
                "route_code": o.route_code or f"{o.origin.upper()}-{o.destination.upper()}",
                "departure_date": o.departure_date,
                "departure_time": o.departure_time,
                "arrival_time": o.arrival_time,
                "airline": o.airline,
                "flight_number": o.flight_number,
                "cabin_class": o.cabin_class,
                "stops": int(o.stops),
                "stop_cities": o.stop_cities,
                "duration_minutes": int(o.duration_minutes),
                "price_original": float(o.price_original),
                "currency_original": o.currency_original,
                "price_usd": float(o.price_usd),
                "distance_km": int(o.distance_km),
                "price_per_km": float(o.price_per_km),
                "baggage_included": bool(o.baggage_included),
                "refundable": bool(o.refundable),
                "seats_remaining": o.seats_remaining,
                "booking_url": o.booking_url,
                "observed_at": o.observed_at,
                "observed_date": o.observed_date or o.observed_at[:10],
                "days_until_departure": int(o.days_until_departure),
                "data_source": o.data_source,
                "metadata_json": json.dumps(o.metadata or {}),
            }
            for o in offers
        ]
        df = pd.DataFrame(records)
        self.conn.register("_tmp_offers", df)
        try:
            self.conn.execute(
                """
                INSERT OR REPLACE INTO flight_offers (
                    offer_id, origin, destination, route_code, departure_date,
                    departure_time, arrival_time, airline, flight_number, cabin_class,
                    stops, stop_cities, duration_minutes, price_original, currency_original,
                    price_usd, distance_km, price_per_km, baggage_included, refundable,
                    seats_remaining, booking_url, observed_at, observed_date,
                    days_until_departure, data_source, metadata_json
                )
                SELECT
                    offer_id, origin, destination, route_code, departure_date,
                    departure_time, arrival_time, airline, flight_number, cabin_class,
                    stops, stop_cities, duration_minutes, price_original, currency_original,
                    price_usd, distance_km, price_per_km, baggage_included, refundable,
                    seats_remaining, booking_url, observed_at, observed_date,
                    days_until_departure, data_source, metadata_json
                FROM _tmp_offers
                """
            )
        finally:
            self.conn.unregister("_tmp_offers")
        return len(records)

    def clear_source(self, data_source: str) -> None:
        self.conn.execute("DELETE FROM flight_offers WHERE data_source = ?", [data_source])

    def load_offers_df(self, latest_only: bool = False) -> pd.DataFrame:
        if not latest_only:
            return self.conn.execute(
                "SELECT * FROM flight_offers ORDER BY route_code, departure_date, price_usd"
            ).df()
        return self.conn.execute(
            """
            SELECT *
            FROM (
                SELECT *,
                       ROW_NUMBER() OVER (
                           PARTITION BY route_code, departure_date, airline, flight_number, cabin_class
                           ORDER BY observed_date DESC, observed_at DESC
                       ) AS rn
                FROM flight_offers
            )
            WHERE rn = 1
            ORDER BY route_code, departure_date, price_usd
            """
        ).df().drop(columns=["rn"])

    def load_runs_df(self) -> pd.DataFrame:
        return self.conn.execute("SELECT * FROM crawl_runs ORDER BY started_at DESC").df()

    def save_eval_run(self, report: Mapping[str, Any]) -> str:
        eval_id = uuid.uuid4().hex[:12]
        self.conn.execute(
            """
            INSERT INTO eval_runs (eval_id, evaluated_at, model_name, report_json)
            VALUES (?, ?, ?, ?)
            """,
            [
                eval_id,
                str(report.get("evaluated_at", utcnow_iso())),
                str(report.get("model_name", "unknown")),
                json.dumps(report),
            ],
        )
        return eval_id

    def load_latest_eval_report(self) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT report_json FROM eval_runs ORDER BY evaluated_at DESC LIMIT 1"
        ).fetchone()
        return json.loads(row[0]) if row else None

    def summary_stats(self) -> dict[str, Any]:
        row = self.conn.execute(
            """
            SELECT
                COUNT(*) AS total_offers,
                COUNT(DISTINCT route_code) AS routes,
                COUNT(DISTINCT airline) AS airlines,
                COUNT(DISTINCT departure_date) AS travel_dates,
                COUNT(DISTINCT observed_date) AS snapshot_days,
                MIN(price_usd) AS min_price_usd,
                AVG(price_usd) AS avg_price_usd
            FROM flight_offers
            """
        ).fetchone()
        return {
            "total_offers": int(row[0] or 0),
            "routes": int(row[1] or 0),
            "airlines": int(row[2] or 0),
            "travel_dates": int(row[3] or 0),
            "snapshot_days": int(row[4] or 0),
            "min_price_usd": round(float(row[5]), 2) if row[5] is not None else None,
            "avg_price_usd": round(float(row[6]), 2) if row[6] is not None else None,
        }
