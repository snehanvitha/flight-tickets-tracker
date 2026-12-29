"""Unit tests for ticket-booking search, nearby dates, currency formatting, and demo PNR."""

from __future__ import annotations

from datetime import date

import pandas as pd

from farepulse.booking import (
    format_duration_hhmm,
    generate_demo_pnr,
    get_nearby_date_fares,
    search_flights_for_day,
)
from farepulse.config import convert_from_usd, format_price
from farepulse.seed_data import generate_seed_offers


def _seed_latest_df() -> pd.DataFrame:
    offers = generate_seed_offers(base_date=date(2026, 12, 29), horizon_days=10, snapshot_days=2)
    df = pd.DataFrame([o.to_dict() for o in offers])
    # Keep latest observation per unique flight
    return df.sort_values("observed_date").drop_duplicates(
        subset=["route_code", "departure_date", "airline", "flight_number", "cabin_class"],
        keep="last",
    )


def test_search_both_directions_exact_day() -> None:
    latest = _seed_latest_df()
    out_df, is_est_out = search_flights_for_day(latest, "DEL", "BOM", date(2027, 1, 2), sort_by="Cheapest")
    ret_df, is_est_ret = search_flights_for_day(latest, "BOM", "DEL", date(2027, 1, 4), sort_by="Fastest")

    assert not out_df.empty and not is_est_out
    assert not ret_df.empty and not is_est_ret
    assert (out_df["price_usd"].iloc[:-1].values <= out_df["price_usd"].iloc[1:].values).all()
    assert (ret_df["duration_minutes"].iloc[:-1].values <= ret_df["duration_minutes"].iloc[1:].values).all()


def test_search_falls_back_to_estimated_schedule_for_custom_route_or_date() -> None:
    latest = _seed_latest_df()
    df, is_est = search_flights_for_day(latest, "ORD", "DEL", date(2027, 8, 15))
    assert not df.empty
    assert is_est is True
    assert set(df["data_source"].unique()) == {"estimated_demo"}


def test_nearby_dates_and_currency_and_pnr() -> None:
    latest = _seed_latest_df()
    nearby = get_nearby_date_fares(latest, "DEL", "BOM", date(2027, 1, 3), window_days=2)
    assert len(nearby) == 5
    assert nearby["is_selected"].sum() == 1

    assert convert_from_usd(100.0, "USD") == 100.0
    assert convert_from_usd(100.0, "INR") > 8000.0
    assert format_price(100.0, "INR").startswith("₹")
    assert format_duration_hhmm(135) == "2h 15m"

    pnr1 = generate_demo_pnr("offer-1", "Aarav Sharma", "2027-01-03")
    pnr2 = generate_demo_pnr("offer-1", "Aarav Sharma", "2027-01-03")
    assert len(pnr1) == 6
    assert pnr1 == pnr2
