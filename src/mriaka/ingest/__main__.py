"""CLI: uv run python -m mriaka.ingest <command>."""

from __future__ import annotations

import argparse
import sys
from datetime import date

from mriaka.config import load_config
from mriaka.ingest import runner
from mriaka.ingest.sources import open_meteo_archive


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m mriaka.ingest", description="Ingest raw weather data.")
    sub = parser.add_subparsers(dest="command", required=True)
    rn = sub.add_parser("run", help="The scheduled run: every source that is due by its schedule in config.toml.")
    rn.add_argument("--now", default=None, help="the clock for the due rule, ISO time, UTC (default: now)")
    rn.add_argument("--only", default=None, metavar="NAME", help="run only this source, due or not")
    rn.add_argument("--dry-run", action="store_true", help="only print which sources are due; download nothing")
    bf = sub.add_parser("backfill", help="Open-Meteo Archive (ERA5) backfill, one request per year.")
    bf.add_argument("--from-year", type=int, default=1940)
    bf.add_argument("--to-year", type=int, default=date.today().year)
    rf = sub.add_parser("refresh", help="Open-Meteo Archive (ERA5): download the last 30 days again (daily run).")
    rf.add_argument("--today", type=date.fromisoformat, default=None, help="UTC date, for tests (default: today)")
    args = parser.parse_args()

    cfg = load_config()
    if args.command == "run":
        sys.exit(runner.run_sources(cfg, runner.parse_now(args.now), only=args.only, dry_run=args.dry_run))
    elif args.command == "backfill":
        open_meteo_archive.backfill(cfg, args.from_year, args.to_year)
    elif args.command == "refresh":
        open_meteo_archive.refresh(cfg, args.today)


if __name__ == "__main__":
    main()
