"""Deterministic realistic multi-route, multi-date flight fare dataset generator.

Every generated row is tagged ``data_source="seed"`` (or ``"estimated_demo"`` for
on-demand custom queries outside the stored DuckDB window) so live scrapes and API
calls remain strictly distinguishable in DuckDB and the Streamlit dashboard.
"""

from __future__ import annotations

from datetime import date, timedelta
import zlib

import numpy as np

from farepulse.config import DEFAULT_ROUTES_PATH, RouteConfig, load_routes_config
from farepulse.models import FlightOffer, make_offer_id

_AIRLINES_BY_REGION: dict[str, list[tuple[str, str, float, bool]]] = {
    "domestic_in": [
        ("IndiGo", "6E", 0.90, False),
        ("Air India", "AI", 1.02, True),
        ("Akasa Air", "QP", 0.86, False),
        ("Vistara", "UK", 1.09, True),
    ],
    "intl_short": [
        ("Emirates", "EK", 1.16, True),
        ("Air India", "AI", 0.98, True),
        ("IndiGo", "6E", 0.88, False),
        ("flydubai", "FZ", 0.92, False),
    ],
    "intl_mid": [
        ("Singapore Airlines", "SQ", 1.18, True),
        ("Air India", "AI", 0.97, True),
        ("Scoot", "TR", 0.79, False),
        ("IndiGo", "6E", 0.85, False),
    ],
    "intl_long": [
        ("British Airways", "BA", 1.10, True),
        ("Virgin Atlantic", "VS", 1.05, True),
        ("Air India", "AI", 0.93, True),
        ("Emirates", "EK", 1.02, True),
    ],
    "transatlantic": [
        ("British Airways", "BA", 1.08, True),
        ("Virgin Atlantic", "VS", 1.01, True),
        ("Delta", "DL", 1.06, True),
        ("Norse Atlantic", "N0", 0.76, False),
    ],
    "domestic_us": [
        ("Delta", "DL", 1.07, False),
        ("United", "UA", 1.03, False),
        ("JetBlue", "B6", 0.94, False),
        ("Spirit", "NK", 0.74, False),
    ],
    "transpacific": [
        ("ANA", "NH", 1.14, True),
        ("JAL", "JL", 1.11, True),
        ("United", "UA", 0.99, True),
        ("ZIPAIR", "ZG", 0.77, False),
    ],
}


def _lead_time_multiplier(days_out: int) -> float:
    """Realistic airline booking curve: pricey last-minute, sweet spot ~18-28 days."""
    if days_out <= 3:
        return 1.48
    if days_out <= 7:
        return 1.29
    if days_out <= 14:
        return 1.09
    if days_out <= 28:
        return 0.91
    return 0.96


def _dow_multiplier(weekday: int) -> float:
    # Mon=0 .. Sun=6; Fri(4) & Sun(6) peak, Tue(1) & Wed(2) cheapest
    table = {0: 0.98, 1: 0.88, 2: 0.89, 3: 0.97, 4: 1.14, 5: 1.07, 6: 1.16}
    return table.get(weekday, 1.0)


def _format_time(hour: int, minute: int) -> str:
    return f"{hour % 24:02d}:{minute % 60:02d}"


def _expand_bidirectional_routes(routes: list[RouteConfig]) -> list[RouteConfig]:
    """Include return-direction routes so users can book either way."""
    expanded: list[RouteConfig] = []
    seen: set[str] = set()
    for r in routes:
        if not r.enabled:
            continue
        if r.route_code not in seen:
            expanded.append(r)
            seen.add(r.route_code)
        rev_code = f"{r.destination}-{r.origin}"
        if rev_code not in seen:
            expanded.append(
                RouteConfig(
                    origin=r.destination,
                    destination=r.origin,
                    distance_km=r.distance_km,
                    base_economy_usd=r.base_economy_usd,
                    region=r.region,
                    enabled=True,
                )
            )
            seen.add(rev_code)
    return expanded


def _estimate_route_config(
    origin: str,
    destination: str,
    known_routes: list[RouteConfig],
    airports: dict[str, object],
) -> RouteConfig:
    """Resolve known route metadata (either direction) or estimate a fallback config."""
    o_up, d_up = origin.upper(), destination.upper()
    for r in known_routes:
        if r.origin == o_up and r.destination == d_up:
            return r
        if r.origin == d_up and r.destination == o_up:
            return RouteConfig(
                origin=o_up,
                destination=d_up,
                distance_km=r.distance_km,
                base_economy_usd=r.base_economy_usd,
                region=r.region,
                enabled=True,
            )

    o_country = getattr(airports.get(o_up), "country", "")
    d_country = getattr(airports.get(d_up), "country", "")
    seed_val = zlib.crc32(f"{o_up}-{d_up}".encode("utf-8"))
    if o_country == "IN" and d_country == "IN":
        dist = 750 + (seed_val % 1150)
        base = 55.0 + dist * 0.032
        region = "domestic_in"
    elif o_country == "US" and d_country == "US":
        dist = 1200 + (seed_val % 3200)
        base = 95.0 + dist * 0.042
        region = "domestic_us"
    elif o_country == d_country and o_country:
        dist = 900 + (seed_val % 1400)
        base = 80.0 + dist * 0.04
        region = "intl_short"
    else:
        dist = 2400 + (seed_val % 6500)
        base = 160.0 + dist * 0.062
        region = "intl_mid" if dist < 4800 else "intl_long"
    return RouteConfig(
        origin=o_up,
        destination=d_up,
        distance_km=dist,
        base_economy_usd=round(base, 2),
        region=region,
        enabled=True,
    )


def _generate_for_route_and_day(
    route: RouteConfig,
    dep_date: date,
    obs_date: date,
    rng: np.random.Generator,
    include_business: bool,
    data_source: str,
    obs_idx: int = 0,
    extra_morning_wave: bool = False,
) -> list[FlightOffer]:
    carriers = _AIRLINES_BY_REGION.get(route.region, _AIRLINES_BY_REGION["domestic_us"])
    direct_minutes = max(70, int(round((route.distance_km / 760.0) * 60 + 35)))
    route_hash = zlib.crc32(route.route_code.encode("utf-8"))
    dow_mult = _dow_multiplier(dep_date.weekday())
    days_out = max(0, (dep_date - obs_date).days)
    lead_mult = _lead_time_multiplier(days_out)
    obs_iso = f"{obs_date.isoformat()}T09:00:00+00:00"

    offers: list[FlightOffer] = []
    # 4 primary carriers (+ 2 extra departures on primary carriers for richer day schedules)
    slots: list[tuple[int, str, str, float, bool, int, int]] = []
    for idx, (airline, code, carrier_mult, has_bag_default) in enumerate(carriers):
        dep_hour = (6 + idx * 4 + (route_hash % 4)) % 24
        dep_min = int((idx * 15) % 60)
        slots.append((idx, airline, code, carrier_mult, has_bag_default, dep_hour, dep_min))
    if extra_morning_wave and len(carriers) >= 2:
        for extra_i in (0, 1):
            airline, code, carrier_mult, has_bag_default = carriers[extra_i]
            dep_hour = (13 + extra_i * 5 + (route_hash % 3)) % 24
            dep_min = 30 if extra_i == 0 else 45
            slots.append((extra_i + 10, airline, code, carrier_mult * 1.04, has_bag_default, dep_hour, dep_min))

    for slot_idx, airline, code, carrier_mult, has_bag_default, dep_hour, dep_min in slots:
        flight_no = f"{code}-{100 + (route_hash % 700) + slot_idx * 7}"
        is_nonstop = (slot_idx % 4 in (0, 1, 2)) or route.distance_km < 2200
        stops = 0 if is_nonstop else 1
        if route.distance_km > 5000 and slot_idx % 4 == 3:
            stops = 1
            is_nonstop = False

        stop_cities = "" if stops == 0 else ("DXB" if route.region.startswith("intl") else "ORD")
        duration_min = direct_minutes + (0 if stops == 0 else int(rng.integers(105, 225)))
        arr_total_min = dep_hour * 60 + dep_min + duration_min
        dep_time = _format_time(dep_hour, dep_min)
        arr_time = _format_time(arr_total_min // 60, arr_total_min % 60)

        stop_mult = 1.0 if stops == 0 else 0.87
        drift = 1.0 + 0.015 * np.sin((dep_date.toordinal() + obs_idx) / 3.0)
        noise = float(rng.normal(1.0, 0.045))

        cabins = [("Economy", 1.0)]
        if include_business and slot_idx in (0, 1):
            cabins.append(("Business", 2.85))

        for cabin, cabin_mult in cabins:
            raw_price = (
                route.base_economy_usd
                * carrier_mult
                * dow_mult
                * lead_mult
                * stop_mult
                * cabin_mult
                * drift
                * noise
            )
            price_usd = round(max(29.0, float(raw_price)), 2)
            seats = int(rng.integers(2, 16)) if days_out <= 14 else int(rng.integers(5, 28))
            bag_inc = has_bag_default or cabin == "Business"
            refundable = cabin == "Business" or (slot_idx % 4 == 1 and rng.random() > 0.55)

            offers.append(
                FlightOffer(
                    offer_id=make_offer_id(
                        route.origin,
                        route.destination,
                        dep_date.isoformat(),
                        airline,
                        flight_no,
                        cabin,
                        obs_date.isoformat(),
                        data_source,
                    ),
                    origin=route.origin,
                    destination=route.destination,
                    route_code=route.route_code,
                    departure_date=dep_date.isoformat(),
                    departure_time=dep_time,
                    arrival_time=arr_time,
                    airline=airline,
                    flight_number=flight_no,
                    cabin_class=cabin,
                    stops=stops,
                    stop_cities=stop_cities,
                    duration_minutes=duration_min,
                    price_original=price_usd,
                    currency_original="USD",
                    price_usd=price_usd,
                    distance_km=route.distance_km,
                    price_per_km=round(price_usd / max(1, route.distance_km), 4),
                    baggage_included=bag_inc,
                    refundable=refundable,
                    seats_remaining=seats,
                    booking_url=f"https://example.com/book/{route.route_code}/{flight_no}/{dep_date.isoformat()}",
                    observed_at=obs_iso,
                    observed_date=obs_date.isoformat(),
                    days_until_departure=days_out,
                    data_source=data_source,
                    metadata={"region": route.region, "seeded": True},
                )
            )
    return offers


def generate_seed_offers(
    base_date: date | None = None,
    horizon_days: int = 30,
    snapshot_days: int = 3,
    routes_path: str = str(DEFAULT_ROUTES_PATH),
    seed: int = 2026,
    bidirectional: bool = True,
) -> list[FlightOffer]:
    """Generate daily, two-way multi-route, multi-snapshot flight offers."""
    rng = np.random.default_rng(seed)
    routes, _, _, _ = load_routes_config(routes_path)
    target_routes = _expand_bidirectional_routes(routes) if bidirectional else [r for r in routes if r.enabled]

    today = base_date or date(2026, 12, 29)
    obs_dates = [today - timedelta(days=d) for d in range(snapshot_days - 1, -1, -1)]
    dep_dates = [today + timedelta(days=d) for d in range(1, horizon_days + 1)]

    offers: list[FlightOffer] = []
    for route in target_routes:
        for dep_date in dep_dates:
            for obs_idx, obs_date in enumerate(obs_dates):
                is_latest = obs_idx == len(obs_dates) - 1
                offers.extend(
                    _generate_for_route_and_day(
                        route=route,
                        dep_date=dep_date,
                        obs_date=obs_date,
                        rng=rng,
                        include_business=is_latest,
                        data_source="seed",
                        obs_idx=obs_idx,
                        extra_morning_wave=is_latest,
                    )
                )
    return offers


def generate_route_date_offers(
    origin: str,
    destination: str,
    departure_date: date,
    routes_path: str = str(DEFAULT_ROUTES_PATH),
    include_business: bool = True,
) -> list[FlightOffer]:
    """Deterministically generate flights for any user-selected origin/destination/date.

    Tagged ``data_source="estimated_demo"`` so the UI always labels synthetic fallback
    schedules honestly when no live/stored offers exist for that exact date or route.
    """
    routes, airports, _, _ = load_routes_config(routes_path)
    route = _estimate_route_config(origin, destination, routes, airports)
    seed_val = zlib.crc32(f"{route.route_code}:{departure_date.isoformat()}".encode("utf-8"))
    rng = np.random.default_rng(seed_val)
    return _generate_for_route_and_day(
        route=route,
        dep_date=departure_date,
        obs_date=date.today(),
        rng=rng,
        include_business=include_business,
        data_source="estimated_demo",
        obs_idx=0,
        extra_morning_wave=True,
    )
