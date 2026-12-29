"""Flight route, travel-date, airline, deal, and best-value comparison analytics."""

from __future__ import annotations

import numpy as np
import pandas as pd

_WEEKDAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def enrich_with_deal_labels(df: pd.DataFrame) -> pd.DataFrame:
    """Annotate each offer with % delta vs. route+cabin median and a deal tier label."""
    if df.empty:
        return df.copy()
    out = df.copy()
    medians = out.groupby(["route_code", "cabin_class"])["price_usd"].transform("median")
    out["route_median_usd"] = medians.round(2)
    out["pct_vs_median"] = (((out["price_usd"] - medians) / medians.replace(0, np.nan)) * 100.0).fillna(0.0).round(1)

    def _label(pct: float) -> str:
        if pct <= -18.0:
            return "Steal"
        if pct <= -7.0:
            return "Good Deal"
        if pct <= 10.0:
            return "Fair"
        return "High"

    out["deal_tier"] = out["pct_vs_median"].map(_label)
    return out


def compute_best_value_scores(
    df: pd.DataFrame,
    price_weight: float = 0.55,
    duration_weight: float = 0.25,
    stops_weight: float = 0.12,
    perk_weight: float = 0.08,
) -> pd.DataFrame:
    """Score itineraries [0..100] combining normalized price, duration, stops, and perks."""
    if df.empty:
        return df.copy()

    out = df.copy()
    total_w = max(1e-6, price_weight + duration_weight + stops_weight + perk_weight)
    wp, wd, ws, wk = (
        price_weight / total_w,
        duration_weight / total_w,
        stops_weight / total_w,
        perk_weight / total_w,
    )

    def _min_max_inv(series: pd.Series) -> pd.Series:
        lo, hi = float(series.min()), float(series.max())
        if hi <= lo:
            return pd.Series(1.0, index=series.index)
        return 1.0 - (series - lo) / (hi - lo)

    # Normalize within each route+cabin group so short and long routes are fairly ranked.
    price_norm = out.groupby(["route_code", "cabin_class"])["price_usd"].transform(_min_max_inv)
    dur_norm = out.groupby(["route_code", "cabin_class"])["duration_minutes"].transform(_min_max_inv)
    stops_norm = (1.0 - (out["stops"].clip(0, 2) / 2.0)).astype(float)
    perk_norm = (out["baggage_included"].astype(float) * 0.6 + out["refundable"].astype(float) * 0.4)

    out["value_score"] = ((wp * price_norm + wd * dur_norm + ws * stops_norm + wk * perk_norm) * 100.0).round(1)
    return out.sort_values("value_score", ascending=False)


def build_route_summary(df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate min, median, mean, p90, price-per-km, and nonstop share per route."""
    if df.empty:
        return pd.DataFrame()
    grouped = (
        df.groupby(["route_code", "origin", "destination", "distance_km"], as_index=False)
        .agg(
            offers=("offer_id", "count"),
            airlines=("airline", "nunique"),
            min_price=("price_usd", "min"),
            median_price=("price_usd", "median"),
            avg_price=("price_usd", "mean"),
            max_price=("price_usd", "max"),
            p90_price=("price_usd", lambda s: float(np.percentile(s, 90))),
            avg_price_per_km=("price_per_km", "mean"),
            min_duration_min=("duration_minutes", "min"),
            nonstop_pct=("stops", lambda s: float((s == 0).mean() * 100.0)),
        )
    )
    spread = grouped["max_price"] - grouped["min_price"]
    grouped["savings_spread_usd"] = spread.round(2)
    for col in ("min_price", "median_price", "avg_price", "max_price", "p90_price", "nonstop_pct"):
        grouped[col] = grouped[col].round(2)
    grouped["avg_price_per_km"] = grouped["avg_price_per_km"].round(4)
    return grouped.sort_values("min_price", ascending=True)


def build_airline_comparison(df: pd.DataFrame) -> pd.DataFrame:
    """Compare airlines on price competitiveness, speed, nonstop rate, and included perks."""
    if df.empty:
        return pd.DataFrame()
    summary = (
        df.groupby("airline", as_index=False)
        .agg(
            offers=("offer_id", "count"),
            routes=("route_code", "nunique"),
            min_price=("price_usd", "min"),
            avg_price=("price_usd", "mean"),
            median_price=("price_usd", "median"),
            avg_price_per_km=("price_per_km", "mean"),
            avg_duration_min=("duration_minutes", "mean"),
            nonstop_pct=("stops", lambda s: float((s == 0).mean() * 100.0)),
            baggage_pct=("baggage_included", lambda s: float(s.mean() * 100.0)),
            refundable_pct=("refundable", lambda s: float(s.mean() * 100.0)),
        )
        .sort_values("avg_price_per_km", ascending=True)
    )
    for col in ("min_price", "avg_price", "median_price", "avg_duration_min", "nonstop_pct", "baggage_pct", "refundable_pct"):
        summary[col] = summary[col].round(1)
    summary["avg_price_per_km"] = summary["avg_price_per_km"].round(4)
    return summary


def build_date_price_matrix(df: pd.DataFrame) -> pd.DataFrame:
    """Pivot minimum USD fare by route × departure_date for flexible-date heatmaps."""
    if df.empty:
        return pd.DataFrame()
    return df.pivot_table(
        index="route_code",
        columns="departure_date",
        values="price_usd",
        aggfunc="min",
    ).round(2)


def build_weekday_summary(df: pd.DataFrame) -> pd.DataFrame:
    """Compute average and minimum fare normalized by departure day of week."""
    if df.empty:
        return pd.DataFrame()
    tmp = df.copy()
    dt = pd.to_datetime(tmp["departure_date"], errors="coerce")
    tmp["weekday"] = dt.dt.day_name()
    tmp["index_vs_route_med"] = tmp["price_usd"] / tmp.groupby("route_code")["price_usd"].transform("median")

    out = (
        tmp.groupby("weekday", as_index=False)
        .agg(
            avg_price=("price_usd", "mean"),
            min_price=("price_usd", "min"),
            rel_index=("index_vs_route_med", "mean"),
            offers=("offer_id", "count"),
        )
    )
    out["weekday"] = pd.Categorical(out["weekday"], categories=_WEEKDAY_ORDER, ordered=True)
    out = out.sort_values("weekday")
    out["rel_pct_diff"] = ((out["rel_index"] - 1.0) * 100.0).round(1)
    out["avg_price"] = out["avg_price"].round(2)
    out["min_price"] = out["min_price"].round(2)
    return out


def build_lead_time_curve(df: pd.DataFrame) -> pd.DataFrame:
    """Group offers into booking lead-time buckets to visualize optimal booking windows."""
    if df.empty:
        return pd.DataFrame()
    tmp = df.copy()
    bins = [-1, 3, 7, 14, 21, 30, 365]
    labels = ["0-3d", "4-7d", "8-14d", "15-21d", "22-30d", "30d+"]
    tmp["lead_bucket"] = pd.cut(tmp["days_until_departure"], bins=bins, labels=labels)
    tmp["rel_index"] = tmp["price_usd"] / tmp.groupby("route_code")["price_usd"].transform("median")

    out = (
        tmp.groupby("lead_bucket", observed=True, as_index=False)
        .agg(
            avg_price=("price_usd", "mean"),
            min_price=("price_usd", "min"),
            rel_index=("rel_index", "mean"),
            offers=("offer_id", "count"),
        )
    )
    out["rel_pct_diff"] = ((out["rel_index"] - 1.0) * 100.0).round(1)
    out["avg_price"] = out["avg_price"].round(2)
    out["min_price"] = out["min_price"].round(2)
    return out


def find_top_deals(df: pd.DataFrame, top_n: int = 12) -> pd.DataFrame:
    """Return the strongest below-median flight deals across monitored routes."""
    if df.empty:
        return pd.DataFrame()
    enriched = enrich_with_deal_labels(df)
    return enriched.sort_values("pct_vs_median", ascending=True).head(top_n)
