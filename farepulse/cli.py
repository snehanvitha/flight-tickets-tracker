"""Command-line interface for FarePulse."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from farepulse.config import DEFAULT_DB_PATH, DEFAULT_ROUTES_PATH, load_routes_config
from farepulse.db import FarePulseDB
from farepulse.forecaster import evaluate_fare_models
from farepulse.scraping.amadeus import AmadeusClient
from farepulse.scraping.pipelines import item_to_flight_offer
from farepulse.seed_data import generate_seed_offers


def cmd_seed(args: argparse.Namespace) -> None:
    with FarePulseDB(args.db) as db:
        if args.reset:
            db.clear_source("seed")
        run_id = db.start_run(source="seed", notes="Deterministic multi-route demo seed")
        offers = generate_seed_offers(
            horizon_days=args.horizon_days,
            snapshot_days=args.snapshot_days,
            routes_path=str(args.routes),
        )
        count = db.upsert_offers(offers)
        routes_cov = len({o.route_code for o in offers})
        db.finish_run(run_id, offers_ingested=count, routes_covered=routes_cov)
        print(f"[seed] Loaded {count} flight offers across {routes_cov} routes into {args.db}")


def cmd_scrape(args: argparse.Namespace) -> None:
    from scrapy.crawler import CrawlerProcess
    from scrapy.utils.project import get_project_settings

    from farepulse.scraping.spiders.public_fares import PublicFaresSpider

    with FarePulseDB(args.db) as db:
        run_id = db.start_run(source="html_scrape", notes=f"url={args.url or args.routes}")

    settings = get_project_settings()
    settings.setmodule("farepulse.scraping.settings", priority="project")
    settings.set("FAREPULSE_DB_PATH", str(args.db), priority="cmdline")

    process = CrawlerProcess(settings)
    process.crawl(PublicFaresSpider, routes_path=str(args.routes), url=args.url)
    process.start()

    with FarePulseDB(args.db) as db:
        stats = db.summary_stats()
        db.finish_run(
            run_id,
            offers_ingested=stats["total_offers"],
            routes_covered=stats["routes"],
        )
        print(
            f"[scrape] Finished. Warehouse now has {stats['total_offers']} offers "
            f"across {stats['routes']} routes."
        )


def cmd_fetch_amadeus(args: argparse.Namespace) -> None:
    client = AmadeusClient(env=args.env)
    if not client.is_configured:
        print(
            "[amadeus] Missing AMADEUS_CLIENT_ID / AMADEUS_CLIENT_SECRET environment variables.\n"
            "Set them to pull live official fares, or run `farepulse seed` / `farepulse scrape`.",
            file=sys.stderr,
        )
        sys.exit(1)

    routes, _, _, _ = load_routes_config(args.routes)
    dist_map = {r.route_code: r.distance_km for r in routes}

    with FarePulseDB(args.db) as db:
        run_id = db.start_run(
            source="amadeus_api",
            notes=f"{args.origin}-{args.destination} @ {args.date}",
        )
        raw_offers = client.search_flights(
            origin=args.origin,
            destination=args.destination,
            departure_date=args.date,
            cabin_class=args.cabin,
            max_results=args.max_results,
        )
        offers = [item_to_flight_offer(row, distance_map=dist_map) for row in raw_offers]
        count = db.upsert_offers(offers)
        db.finish_run(run_id, offers_ingested=count, routes_covered=1 if count else 0)
        print(f"[amadeus] Saved {count} live offer(s) for {args.origin}-{args.destination} on {args.date}")


def cmd_eval(args: argparse.Namespace) -> None:
    with FarePulseDB(args.db) as db:
        df = db.load_offers_df(latest_only=False)
        report = evaluate_fare_models(df)
        eval_id = db.save_eval_run(report)

    print(f"[eval] Saved fare model evaluation `{eval_id}` ({report['model_name']})")
    print(json.dumps(report.get("models", []), indent=2))
    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"[eval] Wrote JSON report to {out_path}")


def cmd_stats(args: argparse.Namespace) -> None:
    with FarePulseDB(args.db) as db:
        print(json.dumps(db.summary_stats(), indent=2))


def cmd_dashboard(args: argparse.Namespace) -> None:
    app_path = Path(__file__).resolve().parent.parent / "dashboard" / "app.py"
    cmd = [sys.executable, "-m", "streamlit", "run", str(app_path), "--", "--db", str(args.db)]
    subprocess.run(cmd, check=False)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="farepulse",
        description="Public flight price comparison engine across routes, dates, and airlines.",
    )
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH), help="Path to DuckDB database file.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_seed = sub.add_parser("seed", help="Load deterministic offline multi-route sample fares.")
    p_seed.add_argument("--routes", default=str(DEFAULT_ROUTES_PATH))
    p_seed.add_argument("--horizon-days", type=int, default=24)
    p_seed.add_argument("--snapshot-days", type=int, default=6)
    p_seed.add_argument("--reset", action="store_true")
    p_seed.set_defaults(func=cmd_seed)

    p_scrape = sub.add_parser("scrape", help="Run Scrapy spider on public HTML/JSON-LD flight pages.")
    p_scrape.add_argument("--routes", default=str(DEFAULT_ROUTES_PATH))
    p_scrape.add_argument("--url", default=None, help="Optional single public page or file:// URL.")
    p_scrape.set_defaults(func=cmd_scrape)

    p_am = sub.add_parser("fetch-amadeus", help="Fetch live fares from official Amadeus test/prod API.")
    p_am.add_argument("--routes", default=str(DEFAULT_ROUTES_PATH))
    p_am.add_argument("--origin", required=True)
    p_am.add_argument("--destination", required=True)
    p_am.add_argument("--date", required=True, help="Departure date YYYY-MM-DD")
    p_am.add_argument("--cabin", default="ECONOMY")
    p_am.add_argument("--max-results", type=int, default=15)
    p_am.add_argument("--env", choices=["test", "prod"], default="test")
    p_am.set_defaults(func=cmd_fetch_amadeus)

    p_eval = sub.add_parser("eval", help="Train and cross-validate Ridge vs. Random Forest fare models.")
    p_eval.add_argument("--output", default=None)
    p_eval.set_defaults(func=cmd_eval)

    p_stats = sub.add_parser("stats", help="Print DuckDB summary statistics.")
    p_stats.set_defaults(func=cmd_stats)

    p_dash = sub.add_parser("dashboard", help="Launch the interactive Streamlit comparison dashboard.")
    p_dash.set_defaults(func=cmd_dashboard)
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
