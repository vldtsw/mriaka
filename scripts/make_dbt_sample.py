"""Make the small raw-data sample that CI runs dbt on: tests/fixtures/dbt_raw/.

    uv run python scripts/make_dbt_sample.py [--raw data/raw] [--out tests/fixtures/dbt_raw] [--from-year 2025]

The sample is real data, cut to the newest years, so `dbt build` in CI does not depend on the live `data` branch
(a source outage must not turn a pull request red) and gives the same result on every run. Run it again when the
schema of a raw source changes, then commit the new files.

- Archives with one file per year (source=<name>/year=YYYY/): the files from --from-year on, as they are.
- NOAA GHCN-Daily (one file, 1881+): only the rows from 2000 on. "On this day" needs a station record (high, low
  and rain) on every calendar day: a not-null contract. GHCN-Daily has gaps (rain is sparse since ~2010), so 2000+
  covers all 366 days (2005+: rain on 365 days, 2010+: on 240).
- ClimUAsd (one file, 1856-1880): the last two years.
- Every other source (one small file: the newest forecast, the ЦГО tables): as it is.

CI builds the normals on the sample years: dbt build --vars '{normal_first_year: 2025, normal_last_year: 2025}'.
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

import duckdb

# One-file sources that are too big to copy whole: the rows to keep, as a SQL condition.
ROW_FILTERS = {"noaa_ghcnd": "year(date) >= 2000", "uhmi_climuasd": "year(orig_date) >= 1879"}


def sample_source(source_dir: Path, out_dir: Path, from_year: int) -> list[Path]:
    name = source_dir.name.removeprefix("source=")
    years = sorted(source_dir.glob("year=*"))
    if years:
        kept = [y for y in years if int(y.name.removeprefix("year=")) >= from_year]
        for year_dir in kept:
            shutil.copytree(year_dir, out_dir / year_dir.name)
        return [y / "data.parquet" for y in kept]
    src, dst = source_dir / "data.parquet", out_dir / "data.parquet"
    out_dir.mkdir(parents=True)
    if name in ROW_FILTERS:
        query = f"from read_parquet('{src}') where {ROW_FILTERS[name]}"
        duckdb.sql(f"copy ({query}) to '{dst}' (format parquet, compression zstd)")
    else:
        shutil.copy2(src, dst)
    return [dst]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--raw", type=Path, default=Path("data/raw"))
    parser.add_argument("--out", type=Path, default=Path("tests/fixtures/dbt_raw"))
    parser.add_argument("--from-year", type=int, default=2025)
    args = parser.parse_args(argv)

    if args.out.exists():
        shutil.rmtree(args.out)  # the sample is always made again whole: no file of an old sample stays
    sources = sorted(args.raw.glob("source=*"))
    for i, source_dir in enumerate(sources, 1):
        files = sample_source(source_dir, args.out / source_dir.name, args.from_year)
        size = sum(f.stat().st_size for f in files)
        print(f"[{i}/{len(sources)}] {source_dir.name}: {len(files)} file(s), {size / 1024:.0f} KB", flush=True)
    total = sum(f.stat().st_size for f in args.out.rglob("*.parquet"))
    print(f"sample: {args.out}, {total / 1024:.0f} KB", flush=True)


if __name__ == "__main__":
    main()
