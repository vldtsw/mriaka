import re
from pathlib import Path

from mriaka.weather_codes import CODES, ICON_SAYS_ALL, icon_name, weather, word_beyond_icon

ROOT = Path(__file__).resolve().parents[1]


def icon_names_in_template() -> set[str]:
    text = (ROOT / "src/mriaka/templates/_weather_icons.html.j2").read_text()
    return set(re.findall(r'^\s+"([a-z-]+)":', text, flags=re.MULTILINE))


def test_every_code_has_a_drawn_icon_by_day_and_by_night():
    drawn = icon_names_in_template()
    for code in CODES:
        assert icon_name(code, is_day=True) in drawn, code
        assert icon_name(code, is_day=False) in drawn, code


def test_a_word_is_left_out_only_when_one_icon_has_one_plain_meaning():
    # Each left-out code is the plain word of its icon: no Light, Heavy, Freezing, Showers, hail, rime or grains.
    assert ICON_SAYS_ALL <= CODES.keys()
    assert {weather(code).label for code in ICON_SAYS_ALL} == {
        "Clear",
        "Mostly clear",
        "Partly cloudy",
        "Cloudy",
        "Fog",
        "Drizzle",
        "Rain",
        "Snow",
        "Thunderstorm",
    }
    assert word_beyond_icon(73) == "" and word_beyond_icon(71) == "Light snow"
    assert word_beyond_icon(56) == "Freezing drizzle" and word_beyond_icon(99) == "Thunderstorm with hail"
    assert word_beyond_icon(None) == "Unknown weather" and word_beyond_icon(5) == "Unknown weather"
