"""One-command runner: seed sample fares -> scrape HTML/JSON-LD fixture -> eval ML -> stats."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from farepulse.cli import main as cli_main


def run() -> None:
    parser = argparse.ArgumentParser(description="Run full FarePulse offline pipeline.")
    parser.add_argument("--db", default=None, help="Optional custom DuckDB path.")
    parser.add_argument("--skip-scrape", action="store_true", help="Skip local HTML fixture scrape step.")
    args = parser.parse_args()

    base = ["--db", args.db] if args.db else []
    cli_main([*base, "seed", "--reset"])
    if not args.skip_scrape:
        cli_main([*base, "scrape"])
    cli_main([*base, "eval"])
    cli_main([*base, "stats"])


if __name__ == "__main__":
    run()
