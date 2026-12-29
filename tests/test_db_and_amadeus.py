"""Integration tests for DuckDB storage and Amadeus API payload parsing."""

from __future__ import annotations

from farepulse.db import FarePulseDB
from farepulse.scraping.amadeus import parse_amadeus_response
from farepulse.scraping.pipelines import item_to_flight_offer
from farepulse.seed_data import generate_seed_offers


def test_duckdb_upsert_and_latest_dedup() -> None:
    offers = generate_seed_offers(horizon_days=8, snapshot_days=3)
    with FarePulseDB(":memory:") as db:
        run_id = db.start_run("seed", notes="unit test")
        count = db.upsert_offers(offers)
        assert count == len(offers)
        db.finish_run(run_id, count, len({o.route_code for o in offers}))

        all_df = db.load_offers_df(latest_only=False)
        latest_df = db.load_offers_df(latest_only=True)
        assert len(all_df) == len(offers)
        assert len(latest_df) < len(all_df)  # snapshots collapse to latest per flight+date

        stats = db.summary_stats()
        assert stats["routes"] == 24
        assert stats["snapshot_days"] == 3


def test_amadeus_response_parser() -> None:
    payload = {
        "dictionaries": {"carriers": {"AI": "AIR INDIA"}},
        "data": [
            {
                "id": "1",
                "numberOfBookableSeats": 5,
                "price": {"currency": "USD", "grandTotal": "118.40"},
                "itineraries": [
                    {
                        "duration": "PT2H15M",
                        "segments": [
                            {
                                "carrierCode": "AI",
                                "number": "865",
                                "departure": {"iataCode": "DEL", "at": "2027-01-15T07:00:00"},
                                "arrival": {"iataCode": "BOM", "at": "2027-01-15T09:15:00"},
                            }
                        ],
                    }
                ],
                "travelerPricings": [
                    {
                        "fareDetailsBySegment": [
                            {"includedCheckedBags": {"quantity": 1}}
                        ]
                    }
                ],
            }
        ],
    }
    parsed = parse_amadeus_response(payload, "DEL", "BOM", "2027-01-15")
    assert len(parsed) == 1
    offer = item_to_flight_offer(parsed[0])
    assert offer.airline == "Air India"
    assert offer.flight_number == "AI865"
    assert offer.price_usd == 118.40
    assert offer.baggage_included is True
    assert offer.data_source == "amadeus_api"
