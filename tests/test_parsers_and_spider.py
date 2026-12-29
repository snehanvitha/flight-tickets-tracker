"""Offline unit tests for JSON-LD and HTML fare-table parsers."""

from __future__ import annotations

from farepulse.config import DEFAULT_SAMPLE_HTML
from farepulse.scraping.parsers import (
    parse_duration_minutes,
    parse_html_fare_table,
    parse_json_ld_flights,
    parse_price,
    parse_public_flight_page,
    parse_stops,
)
from farepulse.scraping.pipelines import item_to_flight_offer


def test_parse_duration_price_and_stops() -> None:
    assert parse_duration_minutes("PT2H15M") == 135
    assert parse_duration_minutes("11h 55m") == 715
    assert parse_duration_minutes("90") == 90

    assert parse_price("₹5,420") == (5420.0, "INR")
    assert parse_price("$468.50") == (468.5, "USD")
    assert parse_price("£405") == (405.0, "GBP")

    assert parse_stops("Nonstop") == 0
    assert parse_stops("1 stop") == 1
    assert parse_stops("2 stops") == 2


def test_parse_sample_public_html_fixture() -> None:
    html_text = DEFAULT_SAMPLE_HTML.read_text(encoding="utf-8")
    ld_rows = parse_json_ld_flights(html_text, source_url="file:///sample.html")
    tbl_rows = parse_html_fare_table(html_text, source_url="file:///sample.html")
    all_rows = parse_public_flight_page(html_text, source_url="file:///sample.html")

    assert len(ld_rows) == 2
    assert len(tbl_rows) == 4
    assert len(all_rows) == 6

    ai = next(r for r in ld_rows if r["flight_number"] == "AI-865")
    offer = item_to_flight_offer(ai)
    assert offer.route_code == "DEL-BOM"
    assert offer.currency_original == "INR"
    assert 40.0 <= offer.price_usd <= 120.0
    assert offer.duration_minutes == 135
    assert offer.data_source == "html_scrape"
