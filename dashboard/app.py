"""Interactive Streamlit dashboard for FarePulse Flight Booking & Price Comparison."""

from __future__ import annotations

import argparse
import html
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from farepulse.analytics import (
    build_airline_comparison,
    build_date_price_matrix,
    build_lead_time_curve,
    build_route_summary,
    build_weekday_summary,
    compute_best_value_scores,
    enrich_with_deal_labels,
    find_top_deals,
)
from farepulse.booking import (
    format_duration_hhmm,
    generate_demo_pnr,
    get_nearby_date_fares,
    search_flights_for_day,
)
from farepulse.config import (
    DEFAULT_DB_PATH,
    DEFAULT_ROUTES_PATH,
    DEFAULT_SAMPLE_HTML,
    format_price,
    load_routes_config,
)
from farepulse.db import FarePulseDB
from farepulse.forecaster import evaluate_fare_models, generate_booking_advice
from farepulse.scraping.parsers import parse_public_flight_page
from farepulse.scraping.pipelines import item_to_flight_offer
from farepulse.seed_data import generate_seed_offers

st.set_page_config(
    page_title="FarePulse — Flight Search, Booking & Price Comparison",
    page_icon="✈️",
    layout="wide",
    initial_sidebar_state="expanded",
)

SOURCE_BADGES = {
    "seed": ("DEMO SEED", "#fef3c7", "#92400e"),
    "estimated_demo": ("ESTIMATED DEMO", "#ffedd5", "#9a3412"),
    "html_scrape": ("HTML / JSON-LD SCRAPE", "#dbeafe", "#1e40af"),
    "amadeus_api": ("LIVE AMADEUS API", "#dcfce7", "#166534"),
}

DEAL_BADGES = {
    "Steal": ("STEAL DEAL", "#dcfce7", "#166534"),
    "Good Deal": ("GOOD DEAL", "#d1fae5", "#065f46"),
}

# Extra add-on prices in USD
ADDON_EXTRA_BAG_USD = 22.0
ADDON_MEAL_USD = 12.0
ADDON_SEAT_USD = 9.0


def _parse_db_arg() -> Path:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH))
    known, _ = parser.parse_known_args(sys.argv[1:])
    return Path(known.db)


def _inject_styles() -> None:
    st.markdown(
        """
        <style>
        .hero {
            padding: 1.05rem 1.35rem;
            border-radius: 14px;
            background: linear-gradient(125deg, #0c4a6e 0%, #0f172a 58%, #1e3a8a 100%);
            color: #f8fafc;
            border: 1px solid #334155;
            margin-bottom: 1rem;
        }
        .hero h1 { margin: 0 0 0.25rem 0; font-size: 1.7rem; letter-spacing: -0.02em; }
        .hero p { margin: 0; color: #cbd5e1; font-size: 0.92rem; }
        .badge {
            display: inline-block;
            padding: 0.14rem 0.5rem;
            border-radius: 999px;
            font-size: 0.69rem;
            font-weight: 700;
            letter-spacing: 0.04em;
            margin-right: 0.35rem;
            vertical-align: middle;
        }
        .search-shell {
            background: #f8fafc;
            border: 1px solid #cbd5e1;
            border-radius: 14px;
            padding: 1rem 1.1rem 0.65rem 1.1rem;
            margin-bottom: 1rem;
        }
        .flight-card {
            background: #ffffff;
            border: 1px solid #e2e8f0;
            border-radius: 14px;
            padding: 1rem 1.25rem;
            margin-bottom: 0.35rem;
            box-shadow: 0 2px 6px rgba(15, 23, 42, 0.04);
            color: #0f172a;
        }
        .flight-row {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 1rem;
            flex-wrap: wrap;
        }
        .airline-col { min-width: 170px; flex: 1.2; }
        .airline-name { font-size: 1.02rem; font-weight: 700; color: #0f172a; }
        .flight-no { font-size: 0.8rem; color: #64748b; margin-top: 0.1rem; }
        .times-col {
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 1rem;
            flex: 2.2;
            min-width: 260px;
        }
        .time-big { font-size: 1.35rem; font-weight: 800; color: #0f172a; line-height: 1.1; }
        .iata-sub { font-size: 0.78rem; color: #64748b; font-weight: 600; }
        .dur-box { text-align: center; min-width: 110px; }
        .dur-txt { font-size: 0.78rem; color: #475569; font-weight: 600; }
        .dur-line { border-top: 2px dashed #94a3b8; margin: 0.25rem 0; }
        .stop-txt { font-size: 0.74rem; font-weight: 700; }
        .stop-direct { color: #16a34a; }
        .stop-conn { color: #d97706; }
        .price-col { text-align: right; min-width: 140px; flex: 1; }
        .price-big { font-size: 1.48rem; font-weight: 800; color: #0c4a6e; line-height: 1.1; }
        .price-sub { font-size: 0.76rem; color: #64748b; margin-top: 0.15rem; }
        .perk-row { margin-top: 0.55rem; padding-top: 0.5rem; border-top: 1px solid #f1f5f9; }
        .perk-pill {
            display: inline-block;
            font-size: 0.73rem;
            font-weight: 600;
            padding: 0.15rem 0.5rem;
            border-radius: 6px;
            background: #f1f5f9;
            color: #334155;
            margin-right: 0.4rem;
            margin-top: 0.15rem;
        }
        .seat-warn { background: #fee2e2; color: #991b1b; }
        .ticket-box {
            background: linear-gradient(135deg, #ecfdf5 0%, #eff6ff 100%);
            border: 2px dashed #16a34a;
            border-radius: 14px;
            padding: 1.1rem 1.35rem;
            color: #0f172a;
            margin: 0.75rem 0;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _load_demo_and_fixture(db_path: Path) -> None:
    with FarePulseDB(db_path) as db:
        db.clear_source("seed")
        run_id = db.start_run(source="seed", notes="Two-way 30-day schedule loaded via UI")
        offers = generate_seed_offers(base_date=date.today(), horizon_days=30, snapshot_days=3, bidirectional=True)
        db.upsert_offers(offers)
        db.finish_run(run_id, len(offers), len({o.route_code for o in offers}))

        if DEFAULT_SAMPLE_HTML.exists():
            html_text = DEFAULT_SAMPLE_HTML.read_text(encoding="utf-8")
            parsed = parse_public_flight_page(html_text, source_url=DEFAULT_SAMPLE_HTML.as_uri())
            scraped = [item_to_flight_offer(row) for row in parsed]
            s_run = db.start_run(source="html_scrape", notes="Parsed local JSON-LD + HTML table fixture")
            db.upsert_offers(scraped)
            db.finish_run(s_run, len(scraped), len({o.route_code for o in scraped}))

        df = db.load_offers_df(latest_only=False)
        report = evaluate_fare_models(df)
        db.save_eval_run(report)


def _load_data(db_path: Path) -> dict[str, Any]:
    with FarePulseDB(db_path) as db:
        return {
            "stats": db.summary_stats(),
            "all_df": db.load_offers_df(latest_only=False),
            "latest_df": db.load_offers_df(latest_only=True),
            "runs_df": db.load_runs_df(),
            "eval_report": db.load_latest_eval_report(),
        }


def _render_flight_card_html(row: pd.Series, currency: str, passengers: int) -> str:
    src = str(row.get("data_source", "seed"))
    src_label, src_bg, src_fg = SOURCE_BADGES.get(src, (src.upper(), "#e2e8f0", "#334155"))
    stops = int(row["stops"])
    stop_cities = str(row.get("stop_cities") or "")
    stop_text = "Nonstop" if stops == 0 else (f"{stops} stop · {stop_cities}" if stop_cities else f"{stops} stop")
    stop_cls = "stop-direct" if stops == 0 else "stop-conn"
    dur_str = format_duration_hhmm(int(row["duration_minutes"]))

    per_pax = float(row["price_usd"])
    total_usd = per_pax * passengers
    price_big = format_price(total_usd, currency)
    price_sub = (
        f"{format_price(per_pax, currency)} / adult × {passengers}"
        if passengers > 1
        else f"{row['cabin_class']} · per adult"
    )

    deal_tier = str(row.get("deal_tier", "Fair"))
    deal_html = ""
    if deal_tier in DEAL_BADGES:
        dl, dbg, dfg = DEAL_BADGES[deal_tier]
        deal_html = f"<span class='badge' style='background:{dbg};color:{dfg};'>{dl}</span>"

    bag_txt = "✓ Checked bag included" if bool(row["baggage_included"]) else "Cabin bag only"
    ref_txt = "✓ Refundable" if bool(row["refundable"]) else "Non-refundable"
    seats = row.get("seats_remaining")
    seat_html = ""
    if pd.notna(seats) and int(seats) <= 5:
        seat_html = f"<span class='perk-pill seat-warn'>Only {int(seats)} seat(s) left!</span>"

    return (
        f"<div class='flight-card'>"
        f"  <div class='flight-row'>"
        f"    <div class='airline-col'>"
        f"      <div class='airline-name'>{html.escape(str(row['airline']))}</div>"
        f"      <div class='flight-no'>{html.escape(str(row['flight_number']))} · {html.escape(str(row['cabin_class']))}</div>"
        f"    </div>"
        f"    <div class='times-col'>"
        f"      <div style='text-align:center;'><div class='time-big'>{html.escape(str(row['departure_time']))}</div><div class='iata-sub'>{html.escape(str(row['origin']))}</div></div>"
        f"      <div class='dur-box'><div class='dur-txt'>{dur_str}</div><div class='dur-line'></div><div class='stop-txt {stop_cls}'>{html.escape(stop_text)}</div></div>"
        f"      <div style='text-align:center;'><div class='time-big'>{html.escape(str(row['arrival_time']))}</div><div class='iata-sub'>{html.escape(str(row['destination']))}</div></div>"
        f"    </div>"
        f"    <div class='price-col'>"
        f"      <div class='price-big'>{price_big}</div>"
        f"      <div class='price-sub'>{price_sub}</div>"
        f"    </div>"
        f"  </div>"
        f"  <div class='perk-row'>"
        f"    <span class='badge' style='background:{src_bg};color:{src_fg};'>{src_label}</span>"
        f"    {deal_html}"
        f"    <span class='perk-pill'>{bag_txt}</span>"
        f"    <span class='perk-pill'>{ref_txt}</span>"
        f"    {seat_html}"
        f"  </div>"
        f"</div>"
    )


def _render_booking_checkout(
    selected_out: dict[str, Any],
    selected_ret: dict[str, Any] | None,
    passengers: int,
    currency: str,
) -> None:
    st.markdown("---")
    st.markdown("### 🧾 Booking Summary & Checkout *(Demo Simulator — No Real Payment)*")

    out_usd = float(selected_out["price_usd"]) * passengers
    ret_usd = float(selected_ret["price_usd"]) * passengers if selected_ret else 0.0
    base_usd = out_usd + ret_usd

    c1, c2 = st.columns([1.2, 1.0])
    with c1:
        st.info(
            f"**Outbound:** {selected_out['airline']} ({selected_out['flight_number']}) · "
            f"{selected_out['origin']} → {selected_out['destination']} on **{selected_out['departure_date']}** "
            f"({selected_out['departure_time']} – {selected_out['arrival_time']}) · "
            f"**{format_price(out_usd, currency)}**"
        )
        if selected_ret:
            st.info(
                f"**Return:** {selected_ret['airline']} ({selected_ret['flight_number']}) · "
                f"{selected_ret['origin']} → {selected_ret['destination']} on **{selected_ret['departure_date']}** "
                f"({selected_ret['departure_time']} – {selected_ret['arrival_time']}) · "
                f"**{format_price(ret_usd, currency)}**"
            )

        pax_name = st.text_input("Primary Passenger Full Name", placeholder="e.g., Aarav Sharma", key="bk_name")
        pax_email = st.text_input("Confirmation Email", placeholder="e.g., aarav@example.com", key="bk_email")

    with c2:
        st.markdown("**Optional Add-ons (per passenger)**")
        add_bag = st.checkbox(f"Extra Checked Bag (+{format_price(ADDON_EXTRA_BAG_USD, currency)}/pax)", key="bk_bag")
        add_meal = st.checkbox(f"In-flight Meal (+{format_price(ADDON_MEAL_USD, currency)}/pax)", key="bk_meal")
        add_seat = st.checkbox(f"Preferred Window/Aisle Seat (+{format_price(ADDON_SEAT_USD, currency)}/pax)", key="bk_seat")

        legs = 2 if selected_ret else 1
        addons_usd = (
            (ADDON_EXTRA_BAG_USD if add_bag else 0.0)
            + (ADDON_MEAL_USD if add_meal else 0.0)
            + (ADDON_SEAT_USD if add_seat else 0.0)
        ) * passengers * legs
        grand_usd = base_usd + addons_usd

        st.markdown(f"**Base Fare ({passengers} pax):** {format_price(base_usd, currency)}")
        st.markdown(f"**Add-ons:** {format_price(addons_usd, currency)}")
        st.markdown(f"#### Total Payable: {format_price(grand_usd, currency)}")

    b1, b2 = st.columns([1, 3])
    confirm = b1.button("✅ Confirm Demo Booking", type="primary", use_container_width=True)
    if b2.button("Clear Selection"):
        st.session_state["selected_outbound"] = None
        st.session_state["selected_return"] = None
        st.session_state["confirmed_pnr"] = None
        st.rerun()

    if confirm:
        if not pax_name.strip():
            st.warning("Please enter the primary passenger name to generate your demo ticket.")
        else:
            pnr = generate_demo_pnr(
                str(selected_out["offer_id"]),
                pax_name,
                str(selected_out["departure_date"]),
            )
            st.session_state["confirmed_pnr"] = {
                "pnr": pnr,
                "name": pax_name.strip(),
                "email": pax_email.strip() or "not-provided",
                "total": format_price(grand_usd, currency),
                "outbound": selected_out,
                "return": selected_ret,
                "passengers": passengers,
            }

    confirmed = st.session_state.get("confirmed_pnr")
    if confirmed:
        ret_line = ""
        if confirmed["return"]:
            r = confirmed["return"]
            ret_line = (
                f"<br><b>Return:</b> {html.escape(r['origin'])} → {html.escape(r['destination'])} | "
                f"{html.escape(r['departure_date'])} {html.escape(r['departure_time'])} | "
                f"{html.escape(r['airline'])} {html.escape(r['flight_number'])}"
            )
        o = confirmed["outbound"]
        st.markdown(
            f"<div class='ticket-box'>"
            f"<h3 style='margin:0 0 0.4rem 0;'>🎟️ Demo E-Ticket Confirmed — PNR: <code>{confirmed['pnr']}</code></h3>"
            f"<b>Passenger:</b> {html.escape(confirmed['name'])} ({confirmed['passengers']} traveler(s)) · "
            f"<b>Email:</b> {html.escape(confirmed['email'])}<br>"
            f"<b>Outbound:</b> {html.escape(o['origin'])} → {html.escape(o['destination'])} | "
            f"{html.escape(o['departure_date'])} {html.escape(o['departure_time'])} | "
            f"{html.escape(o['airline'])} {html.escape(o['flight_number'])}"
            f"{ret_line}<br>"
            f"<b>Total (Simulated):</b> {html.escape(confirmed['total'])} · "
            f"<span style='color:#64748b;font-size:0.82rem;'>Demo reservation only — no real ticket was issued or charged.</span>"
            f"</div>",
            unsafe_allow_html=True,
        )


def _render_booking_search(latest_df: pd.DataFrame) -> None:
    _, airports, _, _ = load_routes_config(DEFAULT_ROUTES_PATH)
    airport_codes = sorted(airports.keys())
    code_labels = {code: f"{code} — {airports[code].city} ({airports[code].country})" for code in airport_codes}

    # Initialize session defaults
    st.session_state.setdefault("srch_origin", "DEL" if "DEL" in airport_codes else airport_codes[0])
    st.session_state.setdefault("srch_dest", "BOM" if "BOM" in airport_codes else airport_codes[1])
    st.session_state.setdefault("srch_date", date.today() + timedelta(days=5))
    st.session_state.setdefault("srch_ret_date", date.today() + timedelta(days=9))
    st.session_state.setdefault("selected_outbound", None)
    st.session_state.setdefault("selected_return", None)
    st.session_state.setdefault("confirmed_pnr", None)

    st.markdown("<div class='search-shell'>", unsafe_allow_html=True)
    top1, top2, top3, top4 = st.columns([1.2, 0.9, 1.1, 0.8])
    trip_type = top1.radio("Trip Type", ["One-way", "Round-trip"], horizontal=True, key="bk_trip_type")
    passengers = top2.number_input("Passengers", min_value=1, max_value=9, value=1, step=1, key="bk_pax")
    cabin = top3.selectbox("Cabin Class", ["All", "Economy", "Business"], index=0, key="bk_cabin")
    currency = top4.selectbox("Currency", ["INR", "USD", "EUR", "GBP"], index=0, key="bk_currency")

    c_from, c_swap, c_to, c_dep, c_ret = st.columns([2.2, 0.45, 2.2, 1.35, 1.35])
    origin_val = c_from.selectbox(
        "From (Departure)",
        airport_codes,
        index=airport_codes.index(st.session_state["srch_origin"]) if st.session_state["srch_origin"] in airport_codes else 0,
        format_func=lambda c: code_labels[c],
    )
    c_swap.markdown("<div style='height:1.75rem;'></div>", unsafe_allow_html=True)
    if c_swap.button("⇄", help="Swap departure and destination", use_container_width=True):
        st.session_state["srch_origin"], st.session_state["srch_dest"] = (
            st.session_state["srch_dest"],
            st.session_state["srch_origin"],
        )
        st.session_state["selected_outbound"] = None
        st.session_state["selected_return"] = None
        st.rerun()

    dest_val = c_to.selectbox(
        "To (Destination)",
        airport_codes,
        index=airport_codes.index(st.session_state["srch_dest"]) if st.session_state["srch_dest"] in airport_codes else 1,
        format_func=lambda c: code_labels[c],
    )
    dep_date = c_dep.date_input("Departure Date", value=st.session_state["srch_date"])
    if trip_type == "Round-trip":
        ret_min = dep_date + timedelta(days=1)
        default_ret = max(st.session_state["srch_ret_date"], ret_min)
        ret_date = c_ret.date_input("Return Date", value=default_ret, min_value=ret_min)
    else:
        ret_date = None
        c_ret.markdown("<div style='padding-top:1.9rem;color:#94a3b8;font-size:0.85rem;'>One-way selected</div>", unsafe_allow_html=True)

    # Persist current form state
    st.session_state["srch_origin"] = origin_val
    st.session_state["srch_dest"] = dest_val
    st.session_state["srch_date"] = dep_date
    if ret_date:
        st.session_state["srch_ret_date"] = ret_date

    s_col1, s_col2, s_col3, s_col4 = st.columns([1.4, 1.3, 1.2, 1.2])
    sort_by = s_col1.selectbox("Sort Flights By", ["Cheapest", "Fastest", "Best Value", "Earliest Departure"])
    stops_choice = s_col2.selectbox("Stops", ["Any stops", "Nonstop only", "Up to 1 stop"])
    bag_only = s_col3.checkbox("Checked baggage included", value=False)
    s_col4.markdown("<div style='height:1.5rem;'></div>", unsafe_allow_html=True)
    if s_col4.button("🔍 Search Flights", type="primary", use_container_width=True):
        st.session_state["selected_outbound"] = None
        st.session_state["selected_return"] = None
        st.session_state["confirmed_pnr"] = None
    st.markdown("</div>", unsafe_allow_html=True)

    if origin_val == dest_val:
        st.warning("Departure and Destination airports must be different.")
        return

    max_stops = 0 if stops_choice == "Nonstop only" else (1 if stops_choice == "Up to 1 stop" else 2)

    # Nearby ±3 day fare strip
    nearby_df = get_nearby_date_fares(
        latest_df=latest_df,
        origin=origin_val,
        destination=dest_val,
        center_date=dep_date,
        window_days=3,
        cabin_class=cabin,
    )
    if not nearby_df.empty:
        st.caption(f"**Nearby Dates — Cheapest {origin_val} → {dest_val} Fare** (click any day to switch):")
        day_cols = st.columns(len(nearby_df))
        cheapest_near = float(nearby_df["min_price_usd"].min())
        for idx, nr in nearby_df.iterrows():
            star = "★ " if float(nr["min_price_usd"]) <= cheapest_near + 0.01 else ""
            btn_type = "primary" if bool(nr["is_selected"]) else "secondary"
            label = f"{nr['label']}\n{star}{format_price(float(nr['min_price_usd']) * passengers, currency)}"
            if day_cols[idx].button(label, key=f"near_{nr['date']}", type=btn_type, use_container_width=True):
                st.session_state["srch_date"] = date.fromisoformat(str(nr["date"]))
                st.session_state["selected_outbound"] = None
                st.session_state["confirmed_pnr"] = None
                st.rerun()

    # Outbound search
    results_df, used_est = search_flights_for_day(
        latest_df=latest_df,
        origin=origin_val,
        destination=dest_val,
        travel_date=dep_date,
        cabin_class=cabin,
        max_stops=max_stops,
        sort_by=sort_by,
        baggage_only=bag_only,
        allow_estimated_fallback=True,
    )

    st.markdown(
        f"### Outbound Flights: **{origin_val} ({airports[origin_val].city}) → "
        f"{dest_val} ({airports[dest_val].city})** · `{dep_date.strftime('%a, %d %b %Y')}`"
    )
    if used_est:
        st.info(
            "No live/stored rows matched this exact route & date in DuckDB, so FarePulse generated "
            "a realistic **ESTIMATED DEMO** schedule for preview. Set Amadeus API credentials or scrape "
            "a live HTML/JSON-LD page to compare live fares."
        )

    if results_df.empty:
        st.warning("No flights match your stops / baggage / cabin filters for this day. Try relaxing a filter.")
    else:
        st.caption(
            f"Showing **{len(results_df)}** flight option(s) · "
            f"Cheapest: **{format_price(float(results_df['price_usd'].min()) * passengers, currency)}** · "
            f"Fastest: **{format_duration_hhmm(int(results_df['duration_minutes'].min()))}**"
        )
        for idx, row in results_df.iterrows():
            st.markdown(_render_flight_card_html(row, currency, passengers), unsafe_allow_html=True)
            col_sp, col_btn = st.columns([4.4, 1.0])
            is_sel = (
                st.session_state.get("selected_outbound") is not None
                and st.session_state["selected_outbound"]["offer_id"] == row["offer_id"]
            )
            btn_lbl = "✓ Selected Outbound" if is_sel else f"Select · {format_price(float(row['price_usd']) * passengers, currency)}"
            if col_btn.button(btn_lbl, key=f"sel_out_{row['offer_id']}_{idx}", type="primary" if is_sel else "secondary", use_container_width=True):
                st.session_state["selected_outbound"] = row.to_dict()
                st.session_state["confirmed_pnr"] = None
                st.rerun()

    # Optional return leg for Round-trip
    if trip_type == "Round-trip" and ret_date is not None:
        st.markdown("---")
        ret_df, ret_est = search_flights_for_day(
            latest_df=latest_df,
            origin=dest_val,
            destination=origin_val,
            travel_date=ret_date,
            cabin_class=cabin,
            max_stops=max_stops,
            sort_by=sort_by,
            baggage_only=bag_only,
            allow_estimated_fallback=True,
        )
        st.markdown(
            f"### Return Flights: **{dest_val} ({airports[dest_val].city}) → "
            f"{origin_val} ({airports[origin_val].city})** · `{ret_date.strftime('%a, %d %b %Y')}`"
        )
        if ret_est:
            st.caption("Showing estimated demo return schedule (no stored rows for this exact return date).")

        for idx, row in ret_df.iterrows():
            st.markdown(_render_flight_card_html(row, currency, passengers), unsafe_allow_html=True)
            col_sp, col_btn = st.columns([4.4, 1.0])
            is_sel = (
                st.session_state.get("selected_return") is not None
                and st.session_state["selected_return"]["offer_id"] == row["offer_id"]
            )
            btn_lbl = "✓ Selected Return" if is_sel else f"Select · {format_price(float(row['price_usd']) * passengers, currency)}"
            if col_btn.button(btn_lbl, key=f"sel_ret_{row['offer_id']}_{idx}", type="primary" if is_sel else "secondary", use_container_width=True):
                st.session_state["selected_return"] = row.to_dict()
                st.session_state["confirmed_pnr"] = None
                st.rerun()

    sel_out = st.session_state.get("selected_outbound")
    sel_ret = st.session_state.get("selected_return") if trip_type == "Round-trip" else None
    if sel_out is not None and (trip_type == "One-way" or sel_ret is not None):
        _render_booking_checkout(sel_out, sel_ret, passengers, currency)
    elif sel_out is not None and trip_type == "Round-trip" and sel_ret is None:
        st.info("Outbound selected! Now choose a **Return Flight** above to complete your booking summary.")


def _render_overview(latest_df: pd.DataFrame) -> None:
    route_df = build_route_summary(latest_df)
    enriched = enrich_with_deal_labels(latest_df)

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Active Offers", f"{len(latest_df):,}")
    c2.metric("Routes", f"{latest_df['route_code'].nunique()}")
    c3.metric("Airlines", f"{latest_df['airline'].nunique()}")
    c4.metric("Cheapest Fare", f"${latest_df['price_usd'].min():,.2f}")
    c5.metric("Median Fare", f"${latest_df['price_usd'].median():,.2f}")

    left, right = st.columns(2)
    with left:
        fig_r = px.bar(
            route_df,
            x="route_code",
            y=["min_price", "median_price", "p90_price"],
            barmode="group",
            title="Route Price Bands (USD): Min vs. Median vs. P90",
            labels={"value": "USD Fare", "route_code": "Route", "variable": "Metric"},
        )
        fig_r.update_layout(height=360, margin=dict(t=45, b=30, l=15, r=15))
        st.plotly_chart(fig_r, use_container_width=True)

    with right:
        fig_km = px.bar(
            route_df.sort_values("avg_price_per_km"),
            x="avg_price_per_km",
            y="route_code",
            orientation="h",
            color="nonstop_pct",
            color_continuous_scale="Tealgrn",
            title="Cost Efficiency: Average USD per km (colored by Nonstop %)",
            labels={"avg_price_per_km": "USD / km", "route_code": "", "nonstop_pct": "Nonstop %"},
        )
        fig_km.update_layout(height=360, margin=dict(t=45, b=20, l=15, r=15))
        st.plotly_chart(fig_km, use_container_width=True)

    st.markdown("#### Top Below-Median Flight Deals")
    deals = find_top_deals(enriched, top_n=10)
    if not deals.empty:
        cols = [
            "route_code", "departure_date", "airline", "flight_number", "cabin_class",
            "stops", "duration_minutes", "price_usd", "route_median_usd",
            "pct_vs_median", "deal_tier", "baggage_included", "data_source",
        ]
        st.dataframe(deals[cols], use_container_width=True, hide_index=True)


def _render_route_and_airline(latest_df: pd.DataFrame) -> None:
    st.subheader("Side-by-Side Route & Airline Comparison")
    st.dataframe(build_route_summary(latest_df), use_container_width=True, hide_index=True)

    left, right = st.columns(2)
    with left:
        st.markdown("#### Airline Competitiveness")
        st.dataframe(build_airline_comparison(latest_df), use_container_width=True, hide_index=True)
    with right:
        fig_box = px.box(
            latest_df,
            x="airline",
            y="price_per_km",
            color="cabin_class",
            title="Fare per km Spread by Airline & Cabin",
            labels={"price_per_km": "USD / km", "airline": ""},
        )
        fig_box.update_layout(height=360, margin=dict(t=45, b=40, l=15, r=15), xaxis_tickangle=-25)
        st.plotly_chart(fig_box, use_container_width=True)


def _render_date_calendar(latest_df: pd.DataFrame) -> None:
    st.subheader("Flexible Travel Dates & Optimal Booking Window")
    matrix = build_date_price_matrix(latest_df)
    if not matrix.empty:
        fig_hm = go.Figure(
            data=go.Heatmap(
                z=matrix.values,
                x=matrix.columns.tolist(),
                y=matrix.index.tolist(),
                colorscale="RdYlGn_r",
                texttemplate="$%{z:.0f}",
                hovertemplate="Route: %{y}<br>Date: %{x}<br>Cheapest: $%{z:.2f}<extra></extra>",
            )
        )
        fig_hm.update_layout(
            title="Cheapest Fare Calendar Heatmap (Route × Departure Date, USD)",
            height=max(320, 38 * len(matrix.index)),
            margin=dict(t=45, b=30, l=15, r=15),
        )
        st.plotly_chart(fig_hm, use_container_width=True)

    left, right = st.columns(2)
    with left:
        dow_df = build_weekday_summary(latest_df)
        if not dow_df.empty:
            fig_dow = px.bar(
                dow_df,
                x="weekday",
                y="rel_pct_diff",
                color="rel_pct_diff",
                color_continuous_scale="RdYlGn_r",
                title="Day-of-Week Fare Index (% vs. Route Median)",
                labels={"rel_pct_diff": "% vs. Median", "weekday": ""},
            )
            fig_dow.update_layout(height=320, margin=dict(t=45, b=20, l=15, r=15), coloraxis_showscale=False)
            st.plotly_chart(fig_dow, use_container_width=True)

    with right:
        lead_df = build_lead_time_curve(latest_df)
        if not lead_df.empty:
            fig_lead = px.line(
                lead_df,
                x="lead_bucket",
                y="rel_pct_diff",
                markers=True,
                title="Booking Lead-Time Curve (% vs. Route Median)",
                labels={"lead_bucket": "Days Before Departure", "rel_pct_diff": "% vs. Median"},
            )
            fig_lead.update_layout(height=320, margin=dict(t=45, b=20, l=15, r=15))
            st.plotly_chart(fig_lead, use_container_width=True)


def _render_best_value(latest_df: pd.DataFrame) -> None:
    st.subheader("Best-Value Itinerary Ranker")
    w1, w2, w3, w4 = st.columns(4)
    wp = w1.slider("Price Weight", 0.0, 1.0, 0.55, 0.05)
    wd = w2.slider("Duration Weight", 0.0, 1.0, 0.25, 0.05)
    ws = w3.slider("Nonstop Weight", 0.0, 1.0, 0.12, 0.02)
    wk = w4.slider("Baggage/Refund Weight", 0.0, 1.0, 0.08, 0.02)

    ranked = compute_best_value_scores(
        enrich_with_deal_labels(latest_df),
        price_weight=wp,
        duration_weight=wd,
        stops_weight=ws,
        perk_weight=wk,
    )
    cols = [
        "value_score", "route_code", "departure_date", "departure_time", "arrival_time",
        "airline", "flight_number", "cabin_class", "stops", "duration_minutes",
        "price_usd", "pct_vs_median", "deal_tier", "baggage_included", "refundable", "data_source",
    ]
    st.dataframe(ranked[cols].head(50), use_container_width=True, height=440, hide_index=True)


def _render_trends_and_ml(all_df: pd.DataFrame, latest_df: pd.DataFrame, report: dict[str, Any] | None, db_path: Path) -> None:
    st.subheader("Price Trend Tracker & ML Fare Timing Estimator")
    routes_list = sorted(all_df["route_code"].unique().tolist())
    sel_route = st.selectbox("Track historical fare observations for route:", routes_list)
    sub = all_df[all_df["route_code"] == sel_route]
    trend_df = (
        sub.groupby(["observed_date", "airline"], as_index=False)["price_usd"]
        .min()
        .sort_values("observed_date")
    )
    if len(trend_df["observed_date"].unique()) >= 2:
        fig_tr = px.line(
            trend_df,
            x="observed_date",
            y="price_usd",
            color="airline",
            markers=True,
            title=f"Minimum Observed Fare Over Time — {sel_route} (USD)",
        )
        fig_tr.update_layout(height=320, margin=dict(t=45, b=20, l=15, r=15))
        st.plotly_chart(fig_tr, use_container_width=True)

    c_left, c_right = st.columns([3, 1])
    c_left.markdown("#### Cross-Validated Fare Prediction Models (`Ridge` vs. `Random Forest`)")
    if c_right.button("Re-run ML Evaluation", use_container_width=True):
        with FarePulseDB(db_path) as db:
            db.save_eval_run(evaluate_fare_models(all_df))
        st.rerun()

    if report and report.get("models"):
        st.dataframe(pd.DataFrame(report["models"]), use_container_width=True, hide_index=True)

    advised = generate_booking_advice(latest_df)
    st.markdown("#### Book Now vs. Wait Recommendations")
    st.dataframe(
        advised[
            [
                "route_code", "departure_date", "days_until_departure", "airline",
                "cabin_class", "stops", "price_usd", "predicted_fair_usd",
                "fair_diff_pct", "advice", "data_source",
            ]
        ].sort_values("fair_diff_pct").head(35),
        use_container_width=True,
        hide_index=True,
    )


def _render_warehouse(runs_df: pd.DataFrame, latest_df: pd.DataFrame, db_path: Path) -> None:
    st.subheader("DuckDB Warehouse, Provenance & Export")
    st.code(f"Database path: {db_path}", language="text")
    if not runs_df.empty:
        st.dataframe(runs_df, use_container_width=True, hide_index=True)
    if not latest_df.empty:
        st.download_button(
            label="Download flight offers (CSV)",
            data=latest_df.to_csv(index=False).encode("utf-8"),
            file_name="farepulse_flight_offers.csv",
            mime="text/csv",
        )


def main() -> None:
    _inject_styles()
    db_path = _parse_db_arg()

    with st.sidebar:
        st.title("✈️ FarePulse")
        st.caption("Flight Booking & Price Comparison")
        if st.button("Rebuild 30-Day Two-Way Demo Data", use_container_width=True):
            with st.spinner("Generating daily two-way schedule & training fare ML..."):
                _load_demo_and_fixture(db_path)
            st.success("30-day two-way schedule loaded!")
            st.rerun()
        st.markdown("---")
        st.markdown(
            "**Live API / Scraping CLI**\n"
            "```bash\n"
            "farepulse scrape\n"
            "farepulse fetch-amadeus --origin DEL --destination BOM --date 2027-01-15\n"
            "```"
        )

    data = _load_data(db_path)
    all_df: pd.DataFrame = data["all_df"]
    latest_df: pd.DataFrame = data["latest_df"]

    sources = sorted(all_df["data_source"].unique().tolist()) if not all_df.empty else []
    badges_html = ""
    for src in sources:
        label, bg, fg = SOURCE_BADGES.get(src, (src.upper(), "#e2e8f0", "#334155"))
        badges_html += f"<span class='badge' style='background:{bg};color:{fg};'>{label}</span>"

    st.markdown(
        f"<div class='hero'>"
        f"<h1>✈️ FarePulse — Flight Booking & Price Comparison {badges_html}</h1>"
        f"<p>Pick your departure, destination, and travel date to compare every flight on that day, "
        f"spot cheaper nearby dates, or explore route analytics & ML fare timing.</p>"
        f"</div>",
        unsafe_allow_html=True,
    )

    tabs = st.tabs(
        [
            "🎫 Search & Book Flights",
            "📊 Overview & Deals",
            "🛫 Routes & Airlines",
            "📅 Travel Date Calendar",
            "⭐ Best-Value Ranker",
            "📈 Price Trends & ML",
            "🗄️ Warehouse & Export",
        ]
    )

    with tabs[0]:
        _render_booking_search(latest_df)

    if latest_df.empty:
        for tab in tabs[1:]:
            with tab:
                st.info("Click **Rebuild 30-Day Two-Way Demo Data** in the sidebar to populate analytics.")
        return

    with tabs[1]:
        _render_overview(latest_df)
    with tabs[2]:
        _render_route_and_airline(latest_df)
    with tabs[3]:
        _render_date_calendar(latest_df)
    with tabs[4]:
        _render_best_value(latest_df)
    with tabs[5]:
        _render_trends_and_ml(all_df, latest_df, data["eval_report"], db_path)
    with tabs[6]:
        _render_warehouse(data["runs_df"], latest_df, db_path)


if __name__ == "__main__":
    main()
