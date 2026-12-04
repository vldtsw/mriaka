"""One module per data source. See mriaka.ingest for the list and the rules.

The contract a source module keeps, checked by tests/test_sources_contract.py:
- NAME = its config section [sources.<NAME>] = its partition source=<NAME> = the module name;
- run(cfg): the scheduled run; downloads, writes the raw files, and raises on any failure (the runner logs it and
  goes on with the other sources);
- archives only: backfill(cfg, first_year, last_year), the full history, one request (or file) per year.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class Source(Protocol):
    NAME: str

    def run(self, cfg: dict[str, Any]) -> object: ...


@runtime_checkable
class ArchiveSource(Source, Protocol):
    def backfill(self, cfg: dict[str, Any], first_year: int, last_year: int) -> object: ...
