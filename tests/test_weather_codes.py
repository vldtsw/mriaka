import csv
import re
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from mriaka.sun import is_daylight, sun_summary
from mriaka.weather_codes import CODES, UNKNOWN, icon_name, weather

ROOT = Path(__file__).resolve().parents[1]
KYIV = (50.45, 30.52)


def icon_names_in_template() -> set[str]:
    text = (ROOT / "src/mriaka/templates/_weather_icons.html.j2").read_text()
    return set(re.findall(r'^\s+"([a-z-]+)":', text, flags=re.MULTILINE))


def test_every_code_has_a_drawn_icon_by_day_and_by_night():
    drawn = icon_names_in_template()
    for code in CODES:
        assert icon_name(code, is_day=True) in drawn, code
        assert icon_name(code, is_day=False) in drawn, code


def test_every_met_norway_symbol_maps_to_a_known_code():
    # The seed maps MET Norway symbols to WMO codes; a code missing here would show "Unknown weather".
    with (ROOT / "dbt/seeds/met_norway_symbols.csv").open() as f:
        codes = {int(row["wmo_code"]) for row in csv.DictReader(f)}
    assert codes <= set(CODES)


def test_night_form_only_for_clear_and_partly():
    assert icon_name(0, is_day=False) == "clear-night"
    assert icon_name(2, is_day=False) == "partly-night"
    assert icon_name(71, is_day=False) == "snow"


def test_unknown_code_is_shown_and_reported(capsys):
    assert weather(42) == UNKNOWN
    assert "unknown WMO code 42" in capsys.readouterr().err
    assert weather(None) == UNKNOWN


@pytest.mark.parametrize(("code", "kind"), [(0, None), (3, None), (53, "rain"), (73, "snow"), (66, "freezing rain")])
def test_kind_says_what_falls(code, kind):
    assert weather(code).kind == kind


def test_sun_summary_matches_open_meteo():
    # Open-Meteo daily=sunrise,sunset for Kyiv on 2026-12-04 (curl 2026-12-04): 05:40 and 13:55 UTC.
    sun = sun_summary(date(2026, 12, 4), *KYIV)

    assert f"{sun['sunrise']:%H:%M}" == "05:40"
    assert f"{sun['sunset']:%H:%M}" == "13:55"
    assert sun["next_sunrise"].date() == date(2026, 12, 5)
    assert sun["day_length_min"] == 495
    assert sun["day_length_change_min"] < 0  # December: the days still get shorter until the solstice


def test_is_daylight():
    day = date(2026, 12, 4)
    assert is_daylight(datetime(2026, 12, 4, 12, 0, tzinfo=UTC), *KYIV, day)
    assert not is_daylight(datetime(2026, 12, 4, 14, 0, tzinfo=UTC), *KYIV, day)
    assert not is_daylight(datetime(2026, 12, 4, 5, 0, tzinfo=UTC), *KYIV, day)
