import re
from pathlib import Path

from mriaka.weather_codes import CODES, icon_name

ROOT = Path(__file__).resolve().parents[1]


def icon_names_in_template() -> set[str]:
    text = (ROOT / "src/mriaka/templates/_weather_icons.html.j2").read_text()
    return set(re.findall(r'^\s+"([a-z-]+)":', text, flags=re.MULTILINE))


def test_every_code_has_a_drawn_icon_by_day_and_by_night():
    drawn = icon_names_in_template()
    for code in CODES:
        assert icon_name(code, is_day=True) in drawn, code
        assert icon_name(code, is_day=False) in drawn, code
