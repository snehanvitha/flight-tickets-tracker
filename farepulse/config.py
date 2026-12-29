"""Configuration loader and shared paths for FarePulse."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = PROJECT_ROOT / "config"
DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_DB_PATH = DATA_DIR / "farepulse.duckdb"
DEFAULT_ROUTES_PATH = CONFIG_DIR / "routes.yaml"
DEFAULT_SAMPLE_HTML = DATA_DIR / "public_fares_sample.html"

# Static reference FX rates (to USD) for normalizing multi-currency public scrapes.
FX_TO_USD: dict[str, float] = {
    "USD": 1.0,
    "$": 1.0,
    "EUR": 1.08,
    "€": 1.08,
    "GBP": 1.27,
    "£": 1.27,
    "INR": 0.0119,
    "₹": 0.0119,
    "AED": 0.272,
    "SGD": 0.745,
    "JPY": 0.0066,
    "¥": 0.0066,
}

CURRENCY_SYMBOLS: dict[str, str] = {
    "USD": "$",
    "INR": "₹",
    "EUR": "€",
    "GBP": "£",
    "AED": "AED ",
    "SGD": "S$",
    "JPY": "¥",
}


@dataclass(frozen=True)
class AirportInfo:
    code: str
    name: str
    city: str
    country: str


@dataclass(frozen=True)
class RouteConfig:
    origin: str
    destination: str
    distance_km: int
    base_economy_usd: float
    region: str = "general"
    enabled: bool = True

    @property
    def route_code(self) -> str:
        return f"{self.origin}-{self.destination}"


@dataclass(frozen=True)
class ScrapeTargetConfig:
    name: str
    url: str
    enabled: bool = True


def load_routes_config(
    path: Path | str = DEFAULT_ROUTES_PATH,
) -> tuple[list[RouteConfig], dict[str, AirportInfo], list[ScrapeTargetConfig], dict[str, Any]]:
    """Load routes, airports, public scrape targets, and defaults from YAML."""
    file_path = Path(path)
    with file_path.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}

    defaults = raw.get("defaults", {}) or {}
    airports: dict[str, AirportInfo] = {}
    for code, meta in (raw.get("airports", {}) or {}).items():
        airports[str(code).upper()] = AirportInfo(
            code=str(code).upper(),
            name=str(meta.get("name", code)),
            city=str(meta.get("city", code)),
            country=str(meta.get("country", "")),
        )

    routes: list[RouteConfig] = []
    for entry in raw.get("routes", []) or []:
        routes.append(
            RouteConfig(
                origin=str(entry["origin"]).upper(),
                destination=str(entry["destination"]).upper(),
                distance_km=int(entry["distance_km"]),
                base_economy_usd=float(entry["base_economy_usd"]),
                region=str(entry.get("region", "general")),
                enabled=bool(entry.get("enabled", True)),
            )
        )

    targets: list[ScrapeTargetConfig] = []
    for entry in raw.get("public_scrape_targets", []) or []:
        raw_url = str(entry["url"]).replace("{PROJECT_ROOT}", PROJECT_ROOT.as_posix())
        targets.append(
            ScrapeTargetConfig(
                name=str(entry["name"]),
                url=raw_url,
                enabled=bool(entry.get("enabled", True)),
            )
        )

    return routes, airports, targets, defaults


def normalize_to_usd(amount: float, currency: str) -> float:
    """Convert a fare amount into USD using static reference rates."""
    rate = FX_TO_USD.get(str(currency or "USD").strip().upper(), FX_TO_USD.get(str(currency).strip(), 1.0))
    return round(float(amount) * rate, 2)


def convert_from_usd(amount_usd: float, target_currency: str = "USD") -> float:
    """Convert a USD fare into the requested display currency."""
    code = str(target_currency or "USD").strip().upper()
    rate = FX_TO_USD.get(code, 1.0)
    if rate <= 0:
        return round(float(amount_usd), 2)
    return round(float(amount_usd) / rate, 2)


def format_price(amount_usd: float, currency: str = "USD") -> str:
    """Format a USD fare in the chosen display currency (e.g. '₹6,050' or '$72')."""
    code = str(currency or "USD").strip().upper()
    val = convert_from_usd(amount_usd, code)
    sym = CURRENCY_SYMBOLS.get(code, f"{code} ")
    if code in ("INR", "JPY"):
        return f"{sym}{val:,.0f}"
    return f"{sym}{val:,.2f}"


def ensure_data_dir(db_path: Path | str = DEFAULT_DB_PATH) -> Path:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path
