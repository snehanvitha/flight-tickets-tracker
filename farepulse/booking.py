"""Ticket-booking search, nearby-date comparison, and demo PNR helpers."""

from __future__ import annotations

import hashlib
from datetime import date, timedelta
from typing import Any

import pandas as pd

from farepulse.analytics import compute_best_value_scores, enrich_with_deal_labels
from farepulse.config import DEFAULT_ROUTES_PATH
from farepulse.seed_data import generate_route_date_offers


def search_flights_for_day(
    latest_df: pd.DataFrame,
    origin: str,
    destination: str,
    travel_date: date,
    cabin_class: str = "All",
    max_stops: int = 2,
    sort_by: str = "Cheapest",
    baggage_only: bool = False,
    allow_estimated_fallback: bool = True,
    routes_path: str = str(DEFAULT_ROUTES_PATH),
) -> tuple[pd.DataFrame, bool]:
    """Return all flights matching a booking search query for a single date.

    Returns ``(results_df, used_estimated_fallback)``.
    """
    o_up, d_up = origin.strip().upper(), destination.strip().upper()
    date_str = travel_date.isoformat()

    if not latest_df.empty:
        mask = (
            (latest_df["origin"].str.upper() == o_up)
            & (latest_df["destination"].str.upper() == d_up)
            & (latest_df["departure_date"].astype(str).str[:10] == date_str)
        )
        matched = latest_df[mask].copy()
    else:
        matched = pd.DataFrame()

    used_estimated = False
    if matched.empty and allow_estimated_fallback and o_up != d_up:
        est_offers = generate_route_date_offers(o_up, d_up, travel_date, routes_path=routes_path)
        matched = pd.DataFrame([o.to_dict() for o in est_offers])
        used_estimated = True

    if matched.empty:
        return matched, used_estimated

    if cabin_class and cabin_class != "All":
        matched = matched[matched["cabin_class"].str.lower() == cabin_class.lower()]
    matched = matched[matched["stops"] <= max_stops]
    if baggage_only:
        matched = matched[matched["baggage_included"] == True]  # noqa: E712

    if matched.empty:
        return matched, used_estimated

    matched = compute_best_value_scores(enrich_with_deal_labels(matched))

    if sort_by == "Fastest":
        matched = matched.sort_values(["duration_minutes", "price_usd"], ascending=[True, True])
    elif sort_by == "Best Value":
        matched = matched.sort_values(["value_score", "price_usd"], ascending=[False, True])
    elif sort_by == "Earliest Departure":
        matched = matched.sort_values(["departure_time", "price_usd"], ascending=[True, True])
    else:
        matched = matched.sort_values(["price_usd", "duration_minutes"], ascending=[True, True])

    return matched.reset_index(drop=True), used_estimated


def get_nearby_date_fares(
    latest_df: pd.DataFrame,
    origin: str,
    destination: str,
    center_date: date,
    window_days: int = 3,
    cabin_class: str = "All",
    routes_path: str = str(DEFAULT_ROUTES_PATH),
) -> pd.DataFrame:
    """Return cheapest fare for each date in ``[center_date - window, center_date + window]``."""
    rows: list[dict[str, Any]] = []
    for offset in range(-window_days, window_days + 1):
        d = center_date + timedelta(days=offset)
        day_df, is_est = search_flights_for_day(
            latest_df=latest_df,
            origin=origin,
            destination=destination,
            travel_date=d,
            cabin_class=cabin_class,
            max_stops=2,
            sort_by="Cheapest",
            allow_estimated_fallback=True,
            routes_path=routes_path,
        )
        if day_df.empty:
            continue
        rows.append(
            {
                "date": d.isoformat(),
                "label": d.strftime("%a, %d %b"),
                "min_price_usd": float(day_df["price_usd"].min()),
                "flight_count": int(len(day_df)),
                "is_selected": offset == 0,
                "is_estimated": is_est,
            }
        )
    return pd.DataFrame(rows)


def generate_demo_pnr(
    offer_id: str,
    passenger_name: str,
    travel_date: str,
) -> str:
    """Generate a deterministic 6-character demo PNR booking reference."""
    raw = f"{offer_id}:{passenger_name.strip().lower()}:{travel_date}".encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest().upper()
    # Map hex to readable alphanumeric flight code
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(alphabet[int(digest[i : i + 2], 16) % len(alphabet)] for i in range(0, 12, 2))


def format_duration_hhmm(minutes: int) -> str:
    m = max(0, int(minutes))
    return f"{m // 60}h {m % 60:02d}m"
