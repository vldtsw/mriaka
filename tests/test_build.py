import json
from html.parser import HTMLParser
from pathlib import Path

import pytest
from jinja2 import UndefinedError

from mriaka.build import (
    PAGES,
    build_site,
    day_label,
    local_day,
    local_time,
    render,
    signed,
    since,
    site_context,
    temperature_class,
)
from mriaka.config import load_config

CONFIG = Path(__file__).resolve().parents[1] / "config.toml"

DAILY = {
    "location": "Kyiv",
    "timezone": "Europe/Kyiv",
    "updated_at": "2026-12-04T09:17:03Z",
    "warnings": [],
    "days": [
        {
            "date": f"2026-12-{4 + i:02d}",
            "kind": "forecast",
            "temperature_min_c": -4.6 + i,
            "temperature_max_c": 0.4 + i,
            "precipitation_mm": 1.0,
            "sources": 7,
            "source_names": ["ecmwf_ifs025", "gfs_seamless"],
        }
        for i in range(8)
    ],
}


@pytest.fixture(scope="module")
def site():
    return site_context(load_config(CONFIG))


def page(name):
    return next(p for p in PAGES if p.file == name)


def test_local_time_is_kyiv_time():
    assert local_time("2026-12-04T09:17:03Z", "Europe/Kyiv") == "11:17"  # UTC+2 in winter
    assert local_time("2026-07-04T09:17:03Z", "Europe/Kyiv") == "12:17"  # UTC+3 in summer


def test_local_day_is_the_kyiv_date():
    assert local_day("2026-12-04T09:17:03Z", "Europe/Kyiv") == "Fri 4 Dec"
    assert local_day("2026-12-04T22:30:00Z", "Europe/Kyiv") == "Sat 5 Dec"  # already 00:30 in Kyiv


def test_day_label():
    assert day_label("2026-12-04", "2026-12-04") == "Today"
    assert day_label("2026-12-05", "2026-12-04") == "Tomorrow"
    assert day_label("2026-12-07", "2026-12-04") == "Mon 7 Dec"


def test_signed_uses_a_real_minus_and_no_minus_zero():
    assert signed(-4.6) == "−5"
    assert signed(-0.4) == "0"
    assert signed(3.5) == "4"


def test_temperature_class_follows_the_shown_value():
    assert temperature_class(-0.6) == "text-cold"
    assert temperature_class(-0.4) == "text-text"  # shown as "0": no frost colour on a zero
    assert temperature_class(24.9) == "text-text"
    assert temperature_class(25.0) == "text-warm"


def test_since_shows_the_date_only_for_an_earlier_day():
    assert since("2026-12-04T09:17:03Z", "Europe/Kyiv", "2026-12-04") == "11:17"
    assert since("2026-12-03T06:17:00Z", "Europe/Kyiv", "2026-12-04") == "3 Dec 08:17"
    assert since("2026-12-03T22:30:00Z", "Europe/Kyiv", "2026-12-04") == "00:30"  # already 4 Dec in Kyiv


def test_7_days_has_one_row_per_day_and_the_update_time(site):
    html = render(page("7-days.html"), site, DAILY)

    assert html.count('<th scope="row"') == 8
    assert "Fri 4 Dec · updated 11:17" in html
    assert ">Today<" in html and ">Tomorrow<" in html
    assert "−5" in html  # the first minimum, with a real minus


class OpenMeteoBlocks(HTMLParser):
    """Collect the links inside every element with data-source="open-meteo" (nested elements included)."""

    VOID = frozenset({"meta", "link", "br", "img", "input", "path", "circle", "rect", "line"})

    def __init__(self):
        super().__init__()
        self.stack: list[str] = []
        self.open_blocks: list[tuple[int, list[str]]] = []  # (depth, hrefs)
        self.blocks: list[list[str]] = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in self.VOID:
            return
        self.stack.append(tag)
        if attrs.get("data-source") == "open-meteo":
            self.open_blocks.append((len(self.stack), []))
        if tag == "a":
            for _, hrefs in self.open_blocks:
                hrefs.append(attrs.get("href", ""))

    def handle_endtag(self, tag):
        if tag in self.VOID:
            return
        if self.open_blocks and self.open_blocks[-1][0] == len(self.stack):
            self.blocks.append(self.open_blocks.pop()[1])
        self.stack.pop()


@pytest.mark.parametrize("name", [p.file for p in PAGES])
def test_every_open_meteo_block_links_open_meteo(site, name):
    # The Open-Meteo licence wants a link next to every place its data is shown, not only in the footer.
    parser = OpenMeteoBlocks()
    parser.feed(render(page(name), site, DAILY))

    assert all("https://open-meteo.com/" in hrefs for hrefs in parser.blocks), parser.blocks


def test_pages_with_weather_data_mark_their_blocks(site):
    for name in ("index.html", "7-days.html"):
        parser = OpenMeteoBlocks()
        parser.feed(render(page(name), site, DAILY))
        assert parser.blocks, f"{name}: no block is marked data-source=open-meteo"


def test_footer_credits_every_provider_on_the_site(site):
    html = render(page("index.html"), site, DAILY)
    footer = html[html.index("<footer") :]

    for provider in site["attribution"]:
        assert f'<a href="{provider["home"]}">{provider["short"]}</a>' in footer
    assert 'href="sources.html"' in footer


def test_sources_page_names_each_licence(site):
    html = render(page("sources.html"), site, DAILY)

    assert html.count("<article") == len(site["attribution"]) == 5
    assert "creativecommons.org/licenses/by/4.0" in html
    assert "Public domain" in html  # NOAA


def test_the_menu_marks_only_the_open_tab(site):
    for p in PAGES:
        html = render(p, site, DAILY)
        assert html.count('aria-current="page"') == (1 if p.tab else 0), p.file


def test_a_missing_field_fails_the_build(site):
    broken = {**DAILY, "days": [{k: v for k, v in DAILY["days"][0].items() if k != "sources"}]}
    with pytest.raises(UndefinedError):
        render(page("7-days.html"), site, broken)


def test_build_site_writes_every_page_and_the_static_files(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "daily.json").write_text(json.dumps(DAILY))
    cfg = load_config(CONFIG) | {"storage": {"site_root": str(tmp_path)}}

    paths = build_site(cfg)

    assert [p.name for p in paths] == [p.file for p in PAGES]
    assert all("<!DOCTYPE html>" in p.read_text() for p in paths)
    assert (tmp_path / "static" / "fonts" / "space-grotesk-latin.woff2").exists()


def test_page_shows_a_warning_per_stale_source(site):
    daily = DAILY | {
        "warnings": [
            {"source": "Open-Meteo Archive (ERA5)", "since": "2026-12-03T06:17:00Z"},
            {"source": "MET Norway", "since": None},
        ]
    }
    html = render(page("7-days.html"), site, daily)

    assert "Open-Meteo Archive (ERA5): no new data since 3 Dec 08:17" in html
    assert "MET Norway: could not be read" in html
    assert 'role="status"' not in render(page("7-days.html"), site, DAILY)  # no warnings, no block
