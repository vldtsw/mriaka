"""CLI: uv run python -m mriaka.ingest <command>."""

from __future__ import annotations

import argparse
import sys
from datetime import date

from mriaka.config import load_config
from mriaka.ingest import runner


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m mriaka.ingest", description="Ingest raw weather data.")
    sub = parser.add_subparsers(dest="command", required=True)
    rn = sub.add_parser("run", help="The scheduled run: every source that is due by its schedule in config.toml.")
    rn.add_argument("--now", default=None, help="the clock for the due rule, ISO time, UTC (default: now)")
    rn.add_argument("--only", default=None, metavar="NAME", help="run only this source, due or not")
    rn.add_argument("--dry-run", action="store_true", help="only print which sources are due; download nothing")
    bf = sub.add_parser("backfill", help="The full history of one archive source, one request (or file) per year.")
    bf.add_argument("name", help="the source: open_meteo_archive, nasa_power or noaa_ghcnh")
    bf.add_argument("--from-year", type=int, default=None, help="default: the source's start_date in config.toml")
    bf.add_argument("--to-year", type=int, default=date.today().year)
    args = parser.parse_args()

    cfg = load_config()
    if args.command == "run":
        sys.exit(runner.run_sources(cfg, runner.parse_now(args.now), only=args.only, dry_run=args.dry_run))
    elif args.command == "backfill":
        if args.name not in cfg["sources"]:
            parser.error(f"unknown source {args.name!r}; config.toml has {sorted(cfg['sources'])}")
        module = runner.load_source(args.name)
        if module is None or not hasattr(module, "backfill"):
            parser.error(f"source {args.name!r} has no backfill (only archives have one)")
        first_year = args.from_year or date.fromisoformat(cfg["sources"][args.name]["start_date"]).year
        module.backfill(cfg, first_year, args.to_year)


if __name__ == "__main__":
    main()
