"""ML fare prediction & 'Book Now vs. Monitor' timing advisor with K-fold CV evaluation."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import KFold, cross_val_predict
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from farepulse.models import utcnow_iso

_CAT_COLS = ["route_code", "airline", "cabin_class"]
_NUM_COLS = ["distance_km", "stops", "duration_minutes", "days_until_departure", "weekday", "is_weekend", "baggage_included", "refundable"]


def prepare_ml_features(df: pd.DataFrame) -> tuple[pd.DataFrame, np.ndarray]:
    """Build feature dataframe and target array (log1p USD fare for stability)."""
    tmp = df.copy()
    dep_dt = pd.to_datetime(tmp["departure_date"], errors="coerce")
    tmp["weekday"] = dep_dt.dt.weekday.fillna(2).astype(int)
    tmp["is_weekend"] = tmp["weekday"].isin([4, 5, 6]).astype(int)
    tmp["baggage_included"] = tmp["baggage_included"].astype(int)
    tmp["refundable"] = tmp["refundable"].astype(int)

    X = tmp[_CAT_COLS + _NUM_COLS].copy()
    y = tmp["price_usd"].astype(float).to_numpy()
    return X, y


def _make_pipeline(model_name: str) -> Pipeline:
    pre = ColumnTransformer(
        transformers=[
            ("cat", OneHotEncoder(handle_unknown="ignore"), _CAT_COLS),
            ("num", StandardScaler(), _NUM_COLS),
        ]
    )
    if model_name == "random_forest":
        reg = RandomForestRegressor(n_estimators=120, max_depth=14, min_samples_leaf=2, random_state=42, n_jobs=-1)
    else:
        reg = Ridge(alpha=1.0)
    return Pipeline([("prep", pre), ("model", reg)])


def _mape(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    denom = np.where(y_true == 0, 1.0, y_true)
    return float(np.mean(np.abs((y_true - y_pred) / denom)) * 100.0)


def evaluate_fare_models(df: pd.DataFrame, n_splits: int = 5) -> dict[str, Any]:
    """Benchmark Ridge vs. Random Forest fare predictors via K-fold cross-validation."""
    if len(df) < 25:
        return {
            "evaluated_at": utcnow_iso(),
            "model_name": "none",
            "sample_count": len(df),
            "models": [],
            "message": "Need at least 25 flight offers to run cross-validated fare modeling.",
        }

    X, y = prepare_ml_features(df)
    k = max(2, min(n_splits, len(df) // 5))
    cv = KFold(n_splits=k, shuffle=True, random_state=42)

    results: list[dict[str, Any]] = []
    best_model_name = "ridge"
    best_mae = float("inf")
    best_preds: np.ndarray | None = None

    for name in ("ridge", "random_forest"):
        pipe = _make_pipeline(name)
        preds_log = cross_val_predict(pipe, X, np.log1p(y), cv=cv)
        preds = np.expm1(np.clip(preds_log, 0.0, 12.0))
        mae = float(mean_absolute_error(y, preds))
        rmse = float(np.sqrt(mean_squared_error(y, preds)))
        r2 = float(r2_score(y, preds))
        mape = _mape(y, preds)

        results.append(
            {
                "model": name,
                "mae_usd": round(mae, 2),
                "rmse_usd": round(rmse, 2),
                "r2": round(r2, 4),
                "mape_pct": round(mape, 2),
            }
        )
        if mae < best_mae:
            best_mae = mae
            best_model_name = name
            best_preds = preds

    # Compute sample actual vs predicted table for plotting
    assert best_preds is not None
    residuals = best_preds - y
    sample_idx = np.linspace(0, len(y) - 1, num=min(160, len(y)), dtype=int)
    scatter_rows = [
        {
            "route_code": str(df.iloc[i]["route_code"]),
            "airline": str(df.iloc[i]["airline"]),
            "actual_usd": round(float(y[i]), 2),
            "predicted_usd": round(float(best_preds[i]), 2),
            "error_usd": round(float(residuals[i]), 2),
        }
        for i in sample_idx
    ]

    # Fit best model on full dataset to extract top feature importances (if tree-based)
    top_features: list[dict[str, Any]] = []
    if best_model_name == "random_forest":
        full_pipe = _make_pipeline("random_forest").fit(X, np.log1p(y))
        feat_names = full_pipe.named_steps["prep"].get_feature_names_out()
        imps = full_pipe.named_steps["model"].feature_importances_
        pairs = sorted(zip(feat_names, imps), key=lambda t: t[1], reverse=True)[:12]
        top_features = [{"feature": str(f), "importance": round(float(v), 4)} for f, v in pairs]

    return {
        "evaluated_at": utcnow_iso(),
        "model_name": best_model_name,
        "cv_folds": k,
        "sample_count": len(df),
        "models": results,
        "scatter_sample": scatter_rows,
        "top_features": top_features,
    }


def generate_booking_advice(df: pd.DataFrame) -> pd.DataFrame:
    """Attach predicted fair fare and 'Buy Now' / 'Fair' / 'Monitor' signal to each offer."""
    if len(df) < 25:
        out = df.copy()
        out["predicted_fair_usd"] = out["price_usd"]
        out["fair_diff_pct"] = 0.0
        out["advice"] = "Insufficient Data"
        return out

    X, y = prepare_ml_features(df)
    pipe = _make_pipeline("random_forest").fit(X, np.log1p(y))
    fair = np.expm1(np.clip(pipe.predict(X), 0.0, 12.0))

    out = df.copy()
    out["predicted_fair_usd"] = np.round(fair, 2)
    diff_pct = ((out["price_usd"] - out["predicted_fair_usd"]) / out["predicted_fair_usd"].replace(0, np.nan)) * 100.0
    out["fair_diff_pct"] = diff_pct.fillna(0.0).round(1)

    def _advise(pct: float, days_out: int) -> str:
        if pct <= -8.0:
            return "Buy Now (Underpriced)"
        if days_out <= 7 and pct <= 5.0:
            return "Buy Soon (Price Rising)"
        if pct >= 10.0 and days_out >= 10:
            return "Wait / Monitor"
        return "Fair Price"

    out["advice"] = [_advise(p, int(d)) for p, d in zip(out["fair_diff_pct"], out["days_until_departure"])]
    return out
