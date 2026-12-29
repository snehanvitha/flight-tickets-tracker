"""Unit tests for route comparison, date matrices, best-value ranking, and ML forecasting."""

from __future__ import annotations

import pandas as pd

from farepulse.analytics import (
    build_airline_comparison,
    build_date_price_matrix,
    build_lead_time_curve,
    build_route_summary,
    build_weekday_summary,
    compute_best_value_scores,
    enrich_with_deal_labels,
)
from farepulse.forecaster import evaluate_fare_models, generate_booking_advice
from farepulse.seed_data import generate_seed_offers


def _seed_df() -> pd.DataFrame:
    offers = generate_seed_offers(horizon_days=20, snapshot_days=4)
    return pd.DataFrame([o.to_dict() for o in offers])


def test_route_airline_and_date_analytics() -> None:
    df = _seed_df()
    routes = build_route_summary(df)
    assert len(routes) == 24
    assert (routes["min_price"] <= routes["median_price"]).all()

    airlines = build_airline_comparison(df)
    assert len(airlines) >= 8

    matrix = build_date_price_matrix(df)
    assert matrix.shape[0] == 24
    assert matrix.shape[1] >= 15

    dow = build_weekday_summary(df)
    assert not dow.empty

    lead = build_lead_time_curve(df)
    assert not lead.empty


def test_deal_labels_and_best_value_scoring() -> None:
    df = enrich_with_deal_labels(_seed_df())
    assert set(df["deal_tier"].unique()).issubset({"Steal", "Good Deal", "Fair", "High"})

    ranked = compute_best_value_scores(df)
    assert ranked["value_score"].between(0.0, 100.0).all()
    assert ranked.iloc[0]["value_score"] >= ranked.iloc[-1]["value_score"]


def test_fare_model_cv_and_booking_advice() -> None:
    df = _seed_df()
    report = evaluate_fare_models(df, n_splits=3)
    assert report["model_name"] in {"ridge", "random_forest"}
    assert len(report["models"]) == 2
    best = min(report["models"], key=lambda m: m["mae_usd"])
    assert best["r2"] > 0.70

    advised = generate_booking_advice(df.head(80))
    assert "predicted_fair_usd" in advised.columns
    assert "advice" in advised.columns
