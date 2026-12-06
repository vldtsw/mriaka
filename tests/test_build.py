import json
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from jinja2 import UndefinedError

from mriaka.build import (
    NIGHT_STARS,
    PAGES,
    STATIC,
    TEMPLATES,
    anomaly_step,
    arc_path,
    build_site,
    compared_with_today,
    moon_glow_opacity,
    moon_phase_path,
    moon_state,
    precipitation_badge,
    pressure_text,
    render,
    site_context,
    sky_lines,
    sky_state,
    star_marks,
    sun_state,
    uv_text,
)
from mriaka.charts import base_option
from mriaka.config import load_config
from mriaka.export import temperature_bar
from mriaka.export_common import to_utc_text
from mriaka.sun import moon_events, moon_summary, sky_marks

CONFIG = Path(__file__).resolve().parents[1] / "config.toml"


def daily_hours(day, first_block):
    """The 3-hour blocks of one Kyiv day (00:00 Kyiv = 22:00 UTC the day before), from block `first_block` on."""
    start = datetime(2026, 12, day - 1, 22, tzinfo=UTC)
    return [
        {
            "time": (start + timedelta(hours=3 * b)).isoformat().replace("+00:00", "Z"),
            "temperature_c": -3.0 + b / 2,
            "precipitation_mm": 0.3 if b == 6 else 0.0,
            "weather_code": 71 if b == 6 else 3,
            "is_day": 3 <= b <= 4,
        }
        for b in range(first_block, 8)
    ]


CHANCES = [42, 14, 0, None, 100, 55, 60, 30]  # the chance of rain or snow of the 8 days, %

DAILY = {
    "location": "Kyiv",
    "timezone": "Europe/Kyiv",
    "updated_at": "2026-12-04T09:17:03Z",
    "warnings": [],
    "hour_step": 3,
    "wet_day_mm": 1.0,
    "probability_min_pct": 15,
    "two_digit_temperatures": False,
    "days": [
        {
            "date": f"2026-12-{4 + i:02d}",
            "kind": "forecast",
            "temperature_min_c": -4.6 + i,
            "temperature_min_c_low": -6.4 + i,
            "temperature_min_c_high": -3.2 + i,
            "temperature_max_c": 0.4 + i,
            "temperature_max_c_low": -0.8 + i,
            "temperature_max_c_high": 1.6 + i,
            "temperature_sources": 7,
            # The week −4.6 … 7.4 (the lowest min, the highest max of these 8 days)
            "temperature_bar": temperature_bar(-4.6 + i, 0.4 + i, -4.6, 7.4),
            "precipitation_mm": 0.0 if i == 2 else 1.0,
            "precipitation_sources": 7,
            "wet_sources": 0 if i == 2 else 3,
            # Under the threshold (14), dry (0), no model with a chance (None), and the widest label (100).
            "precipitation_probability_pct": CHANCES[i],
            "probability_sources": None if CHANCES[i] is None else 6,
            "wind_speed_ms": 3.6,
            "weather_code": 73,
            "sources": 7,
            "source_names": ["ecmwf_ifs025", "gfs_seamless"],
            "details": "Models: min −6…−3°, max −1…2° · rain or snow in 3 of 7 models",
            # Today from the block 12:00 (Kyiv) on; the last day has no hours yet.
            "hours": daily_hours(4 + i, 4 if i == 0 else 0) if i < 7 else [],
        }
        for i in range(8)
    ],
}

SUN = {
    "sunrise": "2026-12-04T05:40:36Z",
    "sunset": "2026-12-04T13:55:30Z",
    "next_sunrise": "2026-12-05T05:41:42Z",
    "next_sunset": "2026-12-05T13:54:52Z",
    "day_length_min": 495,
    "next_day_length_min": 493,
    "day_length_change_min": -2,
    "last_night_length_min": 945,
    "night_length_min": 947,
    "sky": [{**m, "time": to_utc_text(m["time"])} for m in sky_marks(date(2026, 12, 4), 50.45, 30.52, "Europe/Kyiv")],
}

# The normal of 4 Dec and the spread of the daily mean around it (mart_normals; the real numbers of 5 Dec).
NORMAL = {
    "temperature_min_c": -4.84,
    "temperature_max_c": 2.58,
    "temperature_mean_c": -1.13,
    "mean_anomaly_p10_c": -7.17,
    "mean_anomaly_p30_c": -1.29,
    "mean_anomaly_p70_c": 2.54,
    "mean_anomaly_p90_c": 4.96,
}

# The moon of 4–5 Dec 2026 in Kyiv (astral, checked against the US Naval Observatory): a waning crescent.
MOON = {
    "events": [
        {"time": "2026-12-04T00:46:00Z", "kind": "rise"},
        {"time": "2026-12-04T11:14:00Z", "kind": "set"},
        {"time": "2026-12-05T02:00:00Z", "kind": "rise"},
        {"time": "2026-12-05T11:31:00Z", "kind": "set"},
    ],
    "lit_pct": 12,
    "waxing": False,
}

NOW = {
    "location": "Kyiv",
    "timezone": "Europe/Kyiv",
    "updated_at": "2026-12-04T09:17:03Z",
    "warnings": [],
    "probability_min_pct": 15,
    "now": {
        "time": "2026-12-04T09:15:00Z",
        "is_day": True,
        "temperature_c": -3.2,
        "apparent_temperature_c": -7.4,
        "relative_humidity_pct": 87.0,
        "uv_index": 0.6,
        "pressure_msl_hpa": 1028.0,
        "pressure_change_3h_hpa": -1.4,
        "cloud_cover_pct": 100.0,
        "wind_speed_ms": 4.0,
        "wind_direction_deg": 319.0,
        "weather_code": 3,
        "sources": 2,
    },
    "today": {
        "date": "2026-12-04",
        "temperature_min_c": -7.0,
        "temperature_max_c": -2.0,
        "precipitation_mm": 0.8,
        "next_wet_hour": {"time": "2026-12-04T16:00:00Z", "now": False, "weather_code": 71},
    },
    "hours": [
        {
            "time": f"2026-12-04T{10 + i:02d}:00:00Z",
            "temperature_c": -3.0 - i / 2,
            "weather_code": 71 if i == 5 else 3,
            "precipitation_probability_pct": {4: 14, 5: 60}.get(i, 0 if i else None),
            "is_day": 10 + i < 14,
        }
        for i in range(6)
    ],
    "sun": SUN,
    "moon": MOON,
    "normal": NORMAL,
    "tomorrow": {
        "date": "2026-12-05",
        "temperature_min_c": -8.0,
        "temperature_max_c": -4.0,
        "precipitation_mm": 3.0,
        "precipitation_probability_pct": 90,
        "wind_speed_ms": 5.2,
        "wind_direction_deg": 90.0,
        "weather_code": 73,
    },
}

HISTORY = {
    "location": "Kyiv",
    "timezone": "Europe/Kyiv",
    "updated_at": "2026-12-04T09:17:03Z",
    "warnings": [],
    "today": "2026-12-04",
    "normal": {"first_year": 1991, "last_year": 2020, "window_days": 7},
    "on_this_day": {
        "date": "2026-12-04",
        "title": "4 December",
        "leap_day": False,
        "normal_min_c": -3.8,
        "normal_max_c": 0.6,
        "normal_precipitation_mm": 1.5,
        "record_high": {"value_c": 12.0, "year": 2008},
        "record_low": {"value_c": -18.4, "year": 1998},
        "wettest": {"value_mm": 15.1, "year": 1886},
        "first_year": 1881,
        "last_year": 2023,
        "years": 140,
        "chart": "history-this-day",
        "today_min_c": -1.0,
        "today_max_c": 2.0,
        "scale": {"normal": {"left": 47.9, "width": 14.4}, "today": {"left": 57.2, "width": 9.8}},
        "place": {"warmer_than_pct": 36, "first_year": 1881, "years": 141},
    },
    "anomaly": {
        "chart": "history-anomaly",
        "newest_date": "2026-12-01",
        "newest_title": "1 Dec 2026",
        "chart_days": 365,
        "periods": [{"days": 30, "anomaly_c": 0.5, "text": "+0.5°", "warmer": True}],
    },
    "day_trend": {
        "chart": "history-day-trend",
        "days": 15,
        "window": "27 Nov – 11 Dec",
        "first_year": 1881,
        "last_year": 2025,
        "years": 141,
        "per_decade_c": 0.13,
        "low_c": -0.03,
        "high_c": 0.29,
        "clear": False,
        "summary": "Since 1881: +0.1° every 10 years, but the years differ so much that this can be chance.",
    },
    "stripes": {
        "chart": "history-stripes",
        "first_year": 1881,
        "last_year": 2025,
        "years": 143,
        "summary": "Warmest: 2024 (+2.4°); coldest: 1942 (−3.9°). The 9 warmest years are all since 2007.",
    },
    "cgo": {
        "chart": "history-months",
        "home": "https://cgo-sreznevskyi.kyiv.ua/",
        "summary": "1 warmer than normal, 0 colder. Warmest: Nov 2026 (+1.2°); coldest: Nov 2026 (+1.2°).",
        "months": [
            {
                "month": "2026-11-01",
                "label": "Nov 2026",
                "temperature_mean_c": 3.4,
                "normal_temperature_mean_c": 2.2,
                "temperature_anomaly_c": 1.2,
                "mean_text": "3.4°",
                "normal_text": "2.2°",
                "difference_text": "+1.2°",
                "temperature_class": "text-warm",
            }
        ],
    },
}

MONTHS = {
    "location": "Kyiv",
    "timezone": "Europe/Kyiv",
    "today": "2026-12-04",
    "updated_at": "2026-12-04T12:03:11Z",
    "warnings": [],
    "outlook": {
        "first": "2026-12-04",
        "last": "2027-01-17",
        "days": 45,
        "range": "4 Dec – 17 Jan",
        "summary": "Highs −5° to 2°, lows −8° to −1°. On average near the 1991–2020 normal.",
        "models": [{"model": "EC46", "last": "2027-01-17"}],
    },
    "weeks": [
        {
            "start": "2026-12-04",
            "end": "2026-12-10",
            "label": "4–10 Dec",
            "temperature_min_c": -6.4,
            "temperature_max_c": -0.6,
            "temperature_bar": temperature_bar(-6.4, -0.6, -6.4, -0.6),
            "temperature_anomaly_c": -1.2,
            "temperature_text": "−1.2°",
            "temperature_class": "text-cold",
            "precipitation_mm": 8.2,
            "normal_precipitation_mm": 10.6,
            "precipitation_text": "8 mm",
            "normal_precipitation_text": "11",
            "sources_min": 1,
            "models_text": "1 model",
        }
    ],
    "weeks_two_digit_temperatures": False,
    "seasonal": {
        "issued": "2026-12-01T00:00:00Z",
        "months": [
            {
                "month": "2026-12-01",
                "label": "Dec 2026",
                "temperature_anomaly_c": 1.3,
                "temperature_text": "+1.3°",
                "temperature_class": "text-warm",
                "precipitation_anomaly_mm": 2.1,
                "precipitation_text": "+2 mm",
            }
        ],
    },
}

# One option per chart of the pages above.
CHARTS = {
    name: base_option(["Fri 4", "Sat 5"])
    for name in (
        "7-days",
        "months-outlook",
        "history-anomaly",
        "history-this-day",
        "history-day-trend",
        "history-months",
        "history-stripes",
    )
}

DATA = {"daily": DAILY, "now": NOW, "history": HISTORY, "months": MONTHS, "charts": CHARTS}


@pytest.fixture(scope="module")
def site():
    return site_context(load_config(CONFIG))


def page(name):
    return next(p for p in PAGES if p.file == name)


@pytest.mark.parametrize("name", [p.file for p in PAGES])
def test_every_page_links_the_credits_only_from_the_footer(site, name):
    # The user's decisions: no Open-Meteo link in the page header (2026-12-04), and no list of providers in the footer
    # (2026-12-06): the footer links Licences and sources, where every provider is credited.
    html = render(page(name), site, DATA)
    headers = re.findall(r"<header.*?</header>", html, flags=re.DOTALL)
    footer = html[html.index("<footer") :]

    assert not any("open-meteo.com" in header for header in headers)
    assert '<a href="sources.html">Licences and sources</a>' in footer
    assert "open-meteo.com" not in footer
    assert footer.count("<p>") == 1


@pytest.mark.parametrize("name", [p.file for p in PAGES])
def test_every_page_starts_with_the_doctype(site, name):
    # 2026-12-05: a stray line pasted above `{% extends %}` went live as text at the top of Now.
    assert render(page(name), site, DATA).lstrip().startswith("<!DOCTYPE html>")


def test_a_missing_field_fails_the_build(site):
    broken = {**DAILY, "days": [{k: v for k, v in DAILY["days"][0].items() if k != "wind_speed_ms"}]}
    with pytest.raises(UndefinedError):
        render(page("7-days.html"), site, {"daily": broken, "now": NOW})


def test_build_site_writes_every_page_and_the_static_files(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "daily.json").write_text(json.dumps(DAILY))
    (tmp_path / "data" / "now.json").write_text(json.dumps(NOW))
    (tmp_path / "data" / "history.json").write_text(json.dumps(HISTORY))
    (tmp_path / "data" / "months.json").write_text(json.dumps(MONTHS))
    (tmp_path / "data" / "charts").mkdir()
    for name, option in CHARTS.items():
        (tmp_path / "data" / "charts" / f"{name}.json").write_text(json.dumps(option))
    cfg = load_config(CONFIG) | {"storage": {"site_root": str(tmp_path)}}

    paths = build_site(cfg)

    assert [p.name for p in paths] == [p.file for p in PAGES] + ["sw.js"]
    assert all("<!DOCTYPE html>" in p.read_text() for p in paths if p.suffix == ".html")
    assert (tmp_path / "static" / "fonts" / "space-grotesk-latin.woff2").exists()
    assert (tmp_path / "static" / "now.js").exists()
    assert 'id="chart-history-anomaly"' in (tmp_path / "history.html").read_text()


def test_history_shows_the_records_as_one_scale_and_no_update_time(site):
    html = render(page("history.html"), site, DATA)

    assert "Record low" in html and "Record high" in html
    assert "left: 47.9%; width: 14.4%" in html  # the normal band
    assert "left: 57.2%; width: 9.8%" in html  # today's frame
    assert "today's forecast −1° … 2°" in html  # the scale's aria-label
    assert "updated" not in html.split("</header>")[0]
    assert "Station records, 140 years · normal 1991–2020" in html  # one short line, not the old paragraph


def test_history_says_the_range_of_each_section_and_folds_nothing(site):
    html = render(page("history.html"), site, DATA)

    assert "<details" not in html and "About the numbers" not in html
    assert "1881 – 2023" in html  # on this day: the years of the records
    assert "to 1 Dec 2026" in html  # warmer or colder: the newest observed day
    assert "Nov 2026 – Nov 2026" in html  # the months
    # The stripes: the title says the first year, the chart the rest (user).
    assert "1881 – 2025" not in html[html.index('id="stripes-title"') :]
    assert 'id="chart-history-this-day"' in html
    assert "Today is warmer than 36 % of the years since 1881." in html
    assert "Pinch" not in html  # the anomaly chart has no zoom


@pytest.mark.parametrize(("pct", "text"), [(0, "colder than every year"), (100, "warmer than every year")])
def test_today_at_an_end_of_the_years_says_every_year(site, pct, text):
    day = HISTORY["on_this_day"] | {"place": {"warmer_than_pct": pct, "first_year": 1881, "years": 141}}
    html = render(page("history.html"), site, DATA | {"history": HISTORY | {"on_this_day": day}})

    assert f"Today is {text} since 1881." in html


@pytest.mark.parametrize("name", [p.file for p in PAGES])
def test_the_link_to_the_code_is_only_in_how_it_works(site, name):
    # The user's decision (2026-12-05): not in the footer and not on Licences and sources.
    html = render(page(name), site, DATA)

    assert ("github.com/vldtsw/mriaka" in html) == (name == "how-it-works.html")


@pytest.mark.parametrize(
    ("name", "title"), [("sources.html", "Licences and sources"), ("how-it-works.html", "How it works")]
)
def test_pages_that_do_not_change_have_no_date_in_their_header(site, name, title):
    # The user's decision (2026-12-05): these pages do not change with the data.
    header = render(page(name), site, DATA).split("</header>")[0]

    assert title in header and "Dec" not in header and "updated" not in header


def test_the_dot_chart_explains_itself_on_its_own_lines(site):
    html = render(page("history.html"), site, DATA)
    caption = html[html.index('id="chart-history-this-day"') :].split("</figcaption>")[0]

    assert "Today is warmer than 36 % of the years since 1881." in caption
    # No legend keys (user, 2026-12-05): the dots' colours need none, and the chart labels the today line itself.
    assert "legend" not in caption and "than normal" not in caption and "today</span>" not in caption
    assert '<span class="mt-1 block">Dot: one year, the mean of the day\'s min and max.</span>' in caption


def test_the_trend_of_the_days_around_this_day(site):
    html = render(page("history.html"), site, DATA)
    section = html[html.index('id="trend-title"') :].split("</section>")[0]

    assert "15 days around 4 December" in section and "1881 – 2025" in section
    assert "Station, 141 years · the mean of 27 Nov – 11 Dec in each year" in section
    assert "the years differ so much that this can be chance" in section
    assert 'id="chart-history-day-trend"' in section
    assert "one year</span>" in section and "trend</span>" in section
    # Before "Warmer or colder than normal": it belongs to this calendar day.
    assert html.index('id="trend-title"') < html.index('id="anomaly-title"')


def test_without_a_trend_there_is_no_trend_section(site):
    history = HISTORY | {"day_trend": HISTORY["day_trend"] | {"per_decade_c": None, "years": 0}}
    html = render(page("history.html"), site, DATA | {"history": history})

    assert 'id="trend-title"' not in html


def test_without_a_forecast_the_caption_has_no_today(site):
    day = HISTORY["on_this_day"] | {"place": {"warmer_than_pct": None, "first_year": 1881, "years": 141}}
    html = render(page("history.html"), site, DATA | {"history": HISTORY | {"on_this_day": day}})
    caption = html[html.index('id="chart-history-this-day"') :].split("</figcaption>")[0]

    assert "Today is" not in caption
    # The line about the dots is then the first line: no margin above it.
    assert '<span class="block">Dot: one year' in caption


@pytest.mark.parametrize("name", [p.file for p in PAGES])
def test_every_page_has_the_same_frame(site, name):
    # One layout for every page (design.css .page-frame): the footer at the bottom of the screen or after the content.
    # The pages had three ways to fill the screen, so the footer was in a different place on each (user, 2026-12-05).
    html = render(page(name), site, DATA)

    assert '<div class="page-frame mx-auto max-w-md">' in html and "<main>" in html
    assert "100svh" not in html and "4.25rem" not in html  # the frame and the menu height live only in design.css
    # The same gap above and below the footer (user, 2026-12-05); the menu is exactly --nav-h high (.nav-bar).
    assert '<footer class="mx-gutter my-2 ' in html and '<nav aria-label="Main" class="nav-bar ' in html
    # 8 px above the page title (user, 2026-12-06: 16 px left too much free space at the top).
    assert '<header class="flex items-start justify-between px-title pt-2">' in html


def test_one_block_of_a_page_takes_the_free_height(site):
    # The user's decision (2026-12-05): no empty band under the footer on a tall screen. The block is capped (max-h),
    # so a desktop window gets no huge block.
    hero = re.search(
        r'<section aria-label="The weather now" class="([^"]*)">\s*<div class="([^"]*)">',
        render(page("index.html"), site, DATA),
    )
    assert {"flex-1", "justify-center", "max-h-[26rem]"} <= set(hero[1].split())
    # The icon and the text share the free height as three equal gaps (user, 2026-12-06): the icon is in the middle
    # between the top edge and the temperature, not right on it.
    assert {"flex-1", "justify-evenly"} <= set(hero[2].split())
    chart = re.search(
        r'<figure class="([^"]*)">\s*<div data-chart="7-days" class="([^"]*)"', render(page("7-days.html"), site, DATA)
    )
    assert {"flex-[35]", "max-h-[24rem]"} <= set(chart[1].split()) and {"flex-1", "min-h-40"} <= set(chart[2].split())
    # The list takes the other 65 % (user, 2026-12-07); its lines grow to fill it.
    days = re.search(r'<section aria-labelledby="days-title" class="([^"]*)"', render(page("7-days.html"), site, DATA))
    assert "flex-[65]" in days[1].split()


@pytest.mark.parametrize("name", [p.file for p in PAGES])
def test_a_big_screen_shows_the_phone_layout_zoomed(site, name):
    # The user's decision (2026-12-05): the laptop and a tall phone look like the Pixel 7a, without an empty band above
    # the footer. The zoom is set in <head>, before the CSS, from the same phone height as in scripts/screens.py.
    html = render(page(name), site, DATA)
    head = html[: html.index("</head>")]
    script = re.search(r"const PHONE_WIDTH = (\d+), PHONE_HEIGHT = (\d+);", head)
    screens = (CONFIG.parent / "scripts" / "screens.py").read_text()

    assert script and head.index("--zoom") < head.index('href="static/app.css"')
    assert f"PHONE_HEIGHT = {script[2]}  #" in screens
    assert script[1] == "412"  # the Pixel 7a: the main phone keeps zoom 1


def test_the_hours_of_now_show_no_wind_and_no_amount(site):
    html = render(page("index.html"), site, DATA)
    cells = html.split('id="hours-title"')[1].split("</section>")[0]

    assert cells.count('class="hour-cell') == 6
    assert "m/s" not in cells and " mm" not in cells


def test_the_hours_of_now_show_a_chance_of_rain_or_snow_from_15_percent(site):
    # User, 2026-12-05: as on 7 days, only from 15 % (14 % and 0 % are not shown). Since 2026-12-06 a badge on the
    # icon's corner, and no cell keeps an empty line for it.
    html = render(page("index.html"), site, DATA)
    cells = html.split('id="hours-title"')[1].split("</section>")[0]

    assert re.findall(r"chance of rain or snow </span>(\d+)%", cells) == ["60"]
    assert cells.count('class="chance-badge') == 1
    assert "mb-3" not in cells


def test_tomorrow_is_one_line_of_badges_without_the_wind(site):
    html = render(page("index.html"), site, DATA)
    card = html.split('aria-label="Tomorrow"')[1].split("</section>")[0]

    # One line (design canvas AO4, user 2026-12-07): the 28 px icon, "Tomorrow" (14 px, not bold), the range and the
    # badges; on a narrow phone the badges wrap under the range, in their own flex box.
    assert 'class="card surface-third page-block flex items-center gap-2 py-2"' in card
    assert '<span class="whitespace-nowrap text-sm">Tomorrow</span>' in card
    assert 'class="flex flex-wrap items-center gap-x-2 gap-y-1"' in card
    assert 'width="28"' in card
    assert "−8° … −4°" in card
    assert "wind" not in card  # user, 2026-12-06
    # Badges, not words (design canvas AK3, AM3 and AO4): 2° colder = a blue badge with an arrow turned down; 3 mm of
    # snow with a 90 % chance = a blue badge with a snowflake, "3 mm · 90%". The words stay for a screen reader.
    colder = card.split('class="pill pill-cold num text-xs')[1].split("</span></span>")[0]
    assert "text-cold" in colder and "rotate(180deg)" in colder
    assert '2°<span class="sr-only"> colder than today' in colder
    snow = card.split('class="pill pill-cold num whitespace-nowrap')[1].split("</span>\n")[0]
    assert 'aria-label="snow"' in snow
    text = re.sub(r"<[^>]+>", "", snow.split("</svg>")[1]).strip()
    assert text == "3 mm· chance 90%"  # on the page "3 mm · 90%": the " chance " is sr-only


def test_tomorrow_badges_when_the_same_and_dry(site):
    # Tomorrow's max as today's (−2°), no rain or snow and a chance under 15 %: two grey badges, "= today" and "dry".
    tomorrow = {**DATA["now"]["tomorrow"], "temperature_max_c": -2.0, "precipitation_mm": 0.0}
    tomorrow["precipitation_probability_pct"] = 10
    html = render(page("index.html"), site, {**DATA, "now": {**DATA["now"], "tomorrow": tomorrow}})
    card = html.split('aria-label="Tomorrow"')[1].split("</section>")[0]
    assert '<span class="pill pill-plain text-xs font-semibold text-sec">= today</span>' in card
    assert '<span class="pill pill-plain text-xs font-semibold text-sec">dry</span>' in card
    assert "pill-warm" not in card and "pill-cold" not in card


@pytest.mark.parametrize(
    ("tomorrow", "today", "text"),
    [
        (-4.3, 0.4, -4),  # as shown: −4° and 0°, not 4.7°
        (3.0, 1.2, 2),
        (-0.4, 0.3, 0),  # both are shown as 0°
        (None, 1.0, None),
    ],
)
def test_compared_with_today(tomorrow, today, text):
    assert compared_with_today(tomorrow, today) == text


@pytest.mark.parametrize(
    ("code", "mm", "chance", "badge"),
    [
        (73, 3.0, 94, {"icon": "flake", "kind": "snow", "amount": "3 mm", "chance": "94%"}),
        (61, 0.42, 10, {"icon": "drop", "kind": "rain", "amount": "0.4 mm", "chance": ""}),  # under 15 %: no chance
        # A code without a kind of precipitation (cloudy) and some mm.
        (3, 0.8, None, {"icon": "drop", "kind": "rain or snow", "amount": "0.8 mm", "chance": ""}),
        # No amount, but some models are wet: the drop and the chance; "dry" would contradict "20%".
        (3, 0.0, 20, {"icon": "drop", "kind": "rain or snow", "amount": "", "chance": "20%"}),
        (73, 0.0, 14, None),
        (None, None, None, None),
    ],
)
def test_precipitation_badge(code, mm, chance, badge):
    assert precipitation_badge(code, mm, chance, 15) == badge


@pytest.mark.parametrize(
    ("uv_index", "text"),
    [
        (0.0, "0 · Low"),  # at night
        (0.45, "0 · Low"),  # rounded once (0.45 -> 0.5 -> 1 would be twice)
        (2.4, "2 · Low"),
        (2.5, "3 · Moderate"),  # a half goes up, not to the even number
        (6.0, "6 · High"),
        (10.4, "10 · Very high"),
        (11.0, "11 · Extreme"),
        (None, "–"),
    ],
)
def test_uv_text_uses_the_who_levels(uv_index, text):
    assert uv_text(uv_index) == text


def test_the_details_of_now_show_the_uv_index_instead_of_the_dew_point(site):
    html = render(page("index.html"), site, DATA)

    assert re.search(r"UV index</dt>\s*<dd[^>]*>1 · Low</dd>", html)
    assert "Dew point" not in html


def test_the_pressure_is_shown_in_millimetres_of_mercury(site):
    # User, 2026-12-06: mm Hg, not hPa; the data stays in hPa. 1013.25 hPa is the standard atmosphere, 760 mm Hg.
    assert pressure_text(1013.25) == "760 mm Hg"
    assert pressure_text(None) == "–"
    html = render(page("index.html"), site, DATA)
    assert re.search(r"Pressure</dt>\s*<dd[^>]*>771 mm Hg</dd>", html)  # 1028 hPa
    assert "hPa" not in html


def test_the_update_time_is_on_the_right_of_the_date(site):
    # User, 2026-12-06: "Fri 4 Dec" on the left, "updated 11:17" on the right, no " · " between them.
    header = render(page("index.html"), site, DATA).split("</header>")[0]
    assert re.search(r'<p class="self-end text-sm text-muted">updated \d\d:\d\d</p>', header)
    assert "· updated" not in header


def test_months_has_the_legend_in_the_chart_card_and_models_on_every_week(site):
    html = render(page("months.html"), site, DATA)
    figure = html.split('data-chart="months-outlook"')[1].split("</figure>")[0]
    weeks = html.split('id="weeks-title"')[1].split("</section>")[0]

    assert "All model runs" in figure  # the legend is inside the chart card (user, 2026-12-05)
    assert '<span class="note block">1 model</span>' in weeks
    # No line of which model ends when under the chart (user, 2026-12-05): only the legend.
    assert "until" not in figure and "alone" not in figure


def test_a_week_has_a_temperature_bar_instead_of_the_difference_from_normal(site):
    # User, 2026-12-05: the week's mean low and high on a bar, the same macro as a 7 days line.
    weeks = render(page("months.html"), site, DATA).split('id="weeks-title"')[1].split("</section>")[0]

    assert "Low … high" in weeks and "vs normal" not in weeks and "−1.2°" not in weeks
    assert '<span class="sr-only">lowest </span><span class="text-cold">−6°</span>' in weeks
    assert "var(--color-bar-cold)" in weeks and "grid-cols-[1.75rem_1fr_1.75rem]" in weeks


def test_every_section_title_comes_from_one_macro():
    # One look for every section title (`section_head` in _macros.html.j2): the pages had five different paddings.
    users = {t.name for t in TEMPLATES.glob("*.html.j2") if 'class="section-title' in t.read_text()}
    assert users == {"_macros.html.j2"}


@pytest.mark.parametrize("name", ["months.html", "history.html", "how-it-works.html"])
def test_the_sections_of_a_long_page_have_one_gap(site, name):
    # design.css .section: one gap between the sections of a long page (they had mt-4, mt-5 and mt-6).
    sections = re.findall(r'<section aria-labelledby="[^"]+" class="([^"]*)"', render(page(name), site, DATA))
    assert sections and all(c.split()[0] == "section" and " mt-" not in f" {c}" for c in sections), sections


def test_sources_is_one_card_and_fills_the_screen(site):
    html = render(page("sources.html"), site, DATA)

    card = html.split('aria-label="Data sources"')[1].split("</section>")[0]

    assert html.count('class="card ') == 1 and card.count("<article") == len(site["attribution"])
    assert "flex-1" in card.split(">")[0]  # it takes the free height of the page frame
    assert "The site shows the mean of these sources" in card


def test_the_chance_of_rain_is_under_the_icon_from_the_threshold_on(site):
    html = render(page("7-days.html"), site, DATA)
    days = html.split('aria-labelledby="days-title"')[1].split("</section>")[0]
    shown = re.findall(r"chance of rain or snow </span>(\d+)%", days)

    assert shown == [str(c) for c in CHANCES if c is not None and c >= DAILY["probability_min_pct"]]
    # Out of the flow: the line keeps its height; only an icon with a label is moved up, the others stay centred.
    assert days.count("absolute top-full") == len(shown)
    assert days.count("relative flex -translate-y-1.5 justify-center") == len(shown)
    assert days.count("relative flex justify-center") == len(CHANCES) - len(shown)


def test_a_seven_days_line_has_a_temperature_bar_instead_of_dots(site):
    html = render(page("7-days.html"), site, DATA)
    days = html.split('aria-labelledby="days-title"')[1].split("</section>")[0]

    assert "…</span>" not in days
    bars = re.findall(r'style="left: ([\d.]+)%; width: ([\d.]+)%; background: linear-gradient\(([^"]*)\)"', days)
    assert len(bars) == len(DAILY["days"])
    assert bars[0][:2] == ("0.0", "41.7")  # today −4.6 … 0.4 on the week −4.6 … 7.4
    assert "var(--color-bar-cold) -23.0%, var(--color-bar-cold-near) 77.0%" in bars[0][2]
    # The numbers keep one place on every line: 28 px columns, as no value of the week has two digits.
    assert days.count("grid-cols-[1.75rem_1fr_1.75rem]") == len(DAILY["days"])
    wide = render(page("7-days.html"), site, {**DATA, "daily": {**DAILY, "two_digit_temperatures": True}})
    assert "grid-cols-[2.25rem_1fr_2.25rem]" in wide


def test_seven_days_has_the_day_list_above_the_chart(site):
    # The day lines are the main information (user, 2026-12-07); the hourly chart under them, with a short legend.
    html = render(page("7-days.html"), site, DATA)
    assert html.index('aria-labelledby="days-title"') < html.index('data-chart="7-days"')
    legend = html.split('data-chart="7-days"')[1].split("</figure>")[0]
    assert "°C" in legend and "Precip. mm" in legend
    assert not any(word in legend for word in ("Range of models", "Night", "Max °C", "Min °C"))


def test_seven_days_list_is_lavender_with_dark_hour_cells(site):
    html = render(page("7-days.html"), site, DATA)
    days = html.split('aria-labelledby="days-title"')[1].split("</section>")[0]

    # Today is not the main information of the page (user, 2026-12-05): only a bolder label, no colour block.
    assert 'class="card surface-second' in html and "surface-main" not in html
    assert len(re.findall(r'<time [^>]*class="whitespace-nowrap text-base font-semibold"', days)) == 1
    assert re.search(r'class="hour-cell bg-(day|night) surface-dark"', days)


@pytest.mark.parametrize(
    ("name", "chart", "text"),
    [
        ("7-days.html", "7-days", "Precip. mm"),  # the legend: HTML under the chart, not ECharts' own at the top
        ("months.html", "months-outlook", "All model runs"),
        ("history.html", "history-months", "Central Geophysical Observatory"),  # the source of the data
    ],
)
def test_what_explains_a_chart_is_inside_its_card(site, name, chart, text):
    # One style for every chart card (user, 2026-12-05): the chart, then its summary, legend and source in the
    # figcaption, which starts where the y-axis labels start (chart-caption).
    html = render(page(name), site, DATA)
    figure = html.split(f'data-chart="{chart}"')[1].split("</figure>")[0]
    assert '<figcaption class="chart-caption note">' in figure and text in figure


def test_the_record_scale_of_history_uses_the_scale_colours(site):
    html = render(page("history.html"), site, DATA)

    for cls in ("from-scale-cold", "to-scale-warm", "bg-scale-normal", "border-scale-today"):
        assert cls in html


def test_stale_data_is_an_icon_in_the_weather_block_of_now_only(site):
    stale = [{"source": "MET Norway", "since": "2026-12-03T10:00:00Z"}]
    data = DATA | {key: DATA[key] | {"warnings": stale} for key in ("now", "daily", "history", "months")}
    html = render(page("index.html"), site, data)
    block = html.split('aria-label="The weather now"')[1].split("</section>")[0]

    # The icon is in the corner of the weather card (no block that makes the page taller). The list opens over the
    # page; it is outside the card, so it keeps the dark page colours and not the card's (design.css .surface-main).
    after = html.split('aria-label="The weather now"')[1].split("</section>", 1)[1]
    assert 'popovertarget="stale-data"' in block and 'id="stale-data" popover' not in block
    assert after.lstrip().startswith('<div id="stale-data" popover')
    assert "MET Norway: no new data since" in after
    assert "stale-data" not in render(page("index.html"), site, DATA)  # no warning: no icon
    # Only Now shows it (user, 2026-12-05): the other pages stay as they are.
    for other in ("7-days.html", "months.html", "history.html"):
        assert "stale-data" not in render(page(other), site, data)


def test_the_moon_matches_the_naval_observatory():
    # aa.usno.navy.mil/api/rstt/oneday?date=2026-12-05&coords=50.45,30.52: rise 02:00, set 11:31 UTC, 12 % lit.
    moon = moon_summary(datetime(2026, 12, 5, 12, tzinfo=UTC), 50.45, 30.52)
    times = [(t.strftime("%d %H:%M"), kind) for t, kind in moon["events"]]
    assert ("05 02:00", "rise") in times and ("05 11:31", "set") in times
    assert 8 <= moon["lit_pct"] <= 12 and not moon["waxing"]


def test_a_moon_event_that_astral_returns_as_none_is_skipped(monkeypatch):
    # astral's moonrise returns None when its second try lands on the next date; sorted() must not see it.
    monkeypatch.setattr("mriaka.sun.moon.moonrise", lambda *args, **kwargs: None)
    events = moon_events(date(2026, 12, 5), 3, 50.45, 30.52)
    assert events and {kind for _, kind in events} == {"set"}
    assert events == sorted(events)


def test_the_moon_on_the_arc_at_night():
    # Night of 4–5 Dec: below the horizon until 04:00 Kyiv, then on the arc; halfway between rise and set at the top.
    down = moon_state(MOON, "2026-12-04T20:00:00Z", "Europe/Kyiv")
    assert (down["up"], down["x"], down["event"]) == (False, 6.0, "Moonrise at 04:00")
    # The pass the arc stands for: the next one while the moon is down, the current one while it is up.
    rise, moonset = datetime.fromisoformat("2026-12-05T02:00:00Z"), datetime.fromisoformat("2026-12-05T11:31:00Z")
    assert (down["rise"], down["set"]) == (rise, moonset)
    up = moon_state(MOON, "2026-12-05T06:45:30Z", "Europe/Kyiv")
    assert up["up"] and (up["x"], up["y"]) == (48.0, 4.0) and (up["rise"], up["set"]) == (rise, moonset)
    # More than 3 hours ahead: the clock time (13:31 Kyiv); 3 hours or less: a countdown (user, 2026-12-06).
    assert up["event"] == "Moonset at 13:31"
    assert moon_state(MOON, "2026-12-05T08:31:00Z", "Europe/Kyiv")["event"] == "Moonset in 3 h 0 min"
    assert moon_state(MOON, "2026-12-05T08:30:00Z", "Europe/Kyiv")["event"] == "Moonset at 13:31"
    # After the moon's last event of the data there is no rise to name, and no pass.
    gone = moon_state(MOON, "2026-12-09T12:00:00Z", "Europe/Kyiv")
    assert (gone["event"], gone["rise"], gone["set"]) == ("", None, None)


def test_the_big_line_of_the_sun_card_is_the_state_of_the_sky():
    # User, 2026-12-06: at 16:11 the big line "07:43 – 15:54" was a day that had ended. Now it says what is in the sky;
    # under it the day's and the night's length, day and night alike (design canvas AH4), and under the arc the
    # times of its two ends: the sun's, or the moon's when the arc is the moon's (AJ1).
    def lines(at: str, sun: dict = SUN, moon: dict = MOON) -> dict:
        return sky_lines(sun, sun_state(sun, at), moon_state(moon, at, "Europe/Kyiv"), "Europe/Kyiv")

    # By day: the sunset as a countdown; today's day and the coming night (sunset 15:55 → sunrise 07:41).
    assert lines("2026-12-04T09:15:00+00:00") == {
        "head": "Sunset in 4 h 40 min",
        "day_min": 495,
        "night_min": 947,
        "arc": ("07:40", "15:55"),
        "arc_of": "sun",
    }
    # At night, the moon rises (04:00 Kyiv) before the sun (07:41): the moon's event, and its pass under the arc;
    # the day is the coming one, the night the current one.
    assert lines("2026-12-04T20:00:00+00:00") == {
        "head": "Moonrise at 04:00",
        "day_min": 493,
        "night_min": 947,
        "arc": ("04:00", "13:31"),
        "arc_of": "moon",
    }
    # At night with the moon up (until 13:31 Kyiv): its set; the sun has not risen yet.
    assert lines("2026-12-05T03:00:00+00:00")["head"] == "Moonset at 13:31"
    # At night with no moon before the sunrise: the sunrise as a countdown, the coming day under the arc.
    late = {**MOON, "events": [e for e in MOON["events"] if e["time"] < "2026-12-05"]}
    assert lines("2026-12-04T20:00:00+00:00", moon=late) == {
        "head": "Sunrise in 9 h 41 min",
        "day_min": 493,
        "night_min": 947,
        "arc": ("07:41", "15:54"),
        "arc_of": "sun",
    }
    # Before the sunrise of the same date the coming day is today, and the night is the one since yesterday's sunset.
    early = lines("2026-12-04T03:00:00+00:00", moon={**MOON, "events": []})
    assert early == {
        "head": "Sunrise in 2 h 40 min",
        "day_min": 495,
        "night_min": 945,
        "arc": ("07:40", "15:55"),
        "arc_of": "sun",
    }
    # The moon up before the sunrise (02:46–13:14 Kyiv): its pass, though it sets by day.
    assert lines("2026-12-04T03:00:00+00:00")["arc"] == ("02:46", "13:14")


def test_the_sun_card_shows_the_lengths_and_the_arc_times(site):
    # Design canvas AH4 + AJ1 (user, 2026-12-06): the big line, then "☀ 8 h 15 min ☾ 15 h 47 min"; the times under
    # the arc's two ends.
    html = render(page("index.html"), site, DATA)
    card = html.split('id="sun"')[1].split("</section>")[0]
    lines = card[card.index('class="sky-lines') : card.index("</div>", card.index('class="sky-lines'))]
    text = [re.sub(r"<[^>]+>", "", line).strip() for line in re.findall(r"<p .*</p>", lines)]
    assert text == ["Sunset in 4 h 40 min", "Sunrise 07:40, sunset 15:55", "Day 8 h 15 min, night 15 h 47 min"]
    assert lines.count('viewBox="0 0 14 14"') == 2 and 'class="sr-only">Day <' in lines
    assert re.search(r'id="arc-start"[^>]*>07:40<', card) and re.search(r'id="arc-end"[^>]*>15:55<', card)
    # The arc is 52 px high with the times: 40 for the arc, 12 for the times under it.
    assert 'width="96" height="52" viewBox="0 0 96 52"' in card
    # static/now.js reads the lengths and the times from the card; the countdown limit is in one place
    # (build.MOON_COUNTDOWN_MAX_MIN).
    assert 'data-moon-countdown="180"' in card and 'data-next-day="8 h 13 min"' in card
    assert 'data-night="15 h 47 min"' in card and 'data-last-night="15 h 45 min"' in card
    assert 'data-next-sunset="2026-12-05T13:54:52Z"' in card
    # A half moon: the terminator is a straight line (radius 0); a waning moon is lit on the left (sweep 0).
    assert moon_phase_path(50, False) == "M0 -7A7 7 0 0 0 0 7A0 7 0 0 0 0 -7Z"


def test_the_sky_under_the_sun_follows_the_hour():
    # `noon` mixes the colour of the sky (design.css .sky-arc): 0 = pink-orange at sunrise and sunset, 1 = gold.
    rise, sset = (datetime.fromisoformat(SUN[k]) for k in ("sunrise", "sunset"))
    midday = (rise + (sset - rise) / 2).isoformat()
    assert sun_state(SUN, midday)["noon"] == 1.0
    assert sun_state(SUN, (rise + timedelta(minutes=1)).isoformat())["noon"] < 0.01
    assert sun_state(SUN, "2026-12-04T20:00:00+00:00")["noon"] is None  # night


def test_a_fuller_moon_glows_more():
    assert (moon_glow_opacity(0), moon_glow_opacity(50), moon_glow_opacity(100)) == (0.15, 0.45, 0.75)


def test_the_sun_card_draws_the_sun_and_the_moon(site):
    html = render(page("index.html"), site, DATA)
    card = html.split('id="sun"', 1)[1].split("</section>")[0]

    # By day (09:15 UTC): the sun with its rays and the sky under the arc; --noon is set for the colours.
    assert re.search(r'style="--noon: 0\.\d+"', card)
    assert 'id="sun-sky" d="M6 36 A' in card and 'class="sun-rays"' in card
    assert re.search(r'<g id="sun-mark" transform="translate\([\d.]+ [\d.]+\)" class="">', card)
    # The moon is drawn (hidden by day) in its phase, with the seas clipped to the lit part and a glow for 12 % lit.
    assert 'clip-path="url(#moon-lit-part)"' in card and card.count('class="moon-sea"') == 5
    assert 'class="moon-glow" stop-opacity="0.22"' in card


def test_the_sun_arc_numbers_are_only_in_build_py(site):
    # The arc's centre and radii were in build.py, in static/now.js and in the template; now.js now reads `data-arc`.
    html = render(page("index.html"), site, DATA)
    assert 'data-arc="48 36 42 32"' in html
    assert arc_path(90, 36) == "M6 36 A 42 32 0 0 1 90 36"  # now.js arcTo() builds the same string
    for text in ((STATIC / "now.js").read_text(), (TEMPLATES / "index.html.j2").read_text()):
        assert "M6 36" not in text and "42 32" not in text


def test_the_sun_card_opens_in_the_state_of_the_moment_without_a_fade(site):
    # User, 2026-12-05: a page built by day and opened at night faded from day to night for 2 s. The card starts
    # without transitions (sky-instant) and now.js runs right after it, not deferred; it removes the class later.
    html = render(page("index.html"), site, DATA)
    card, after = html.split('id="sun"')[1].split("</section>", 1)
    assert "sky-instant" in card.split(">")[0]
    assert after.lstrip().startswith('<script src="static/now.js"></script>')
    assert html.count("static/now.js") == 1
    assert 'classList.remove("sky-instant")' in (STATIC / "now.js").read_text()
    assert (
        ".sky-instant::before, .sky-instant, .sky-instant * { transition: none; }"
        in (STATIC.parent / "styles" / "design.css").read_text()
    )


def test_every_id_on_the_now_page_is_unique(site):
    # static/now.js finds the card and the parts of the arc by id; a repeated id makes it move the wrong element
    # (the card and the sun group were both "sun": the sun stayed while the sky under it moved on).
    ids = re.findall(r'\sid="([^"]+)"', render(page("index.html"), site, DATA))
    assert len(ids) == len(set(ids)), sorted(i for i in set(ids) if ids.count(i) > 1)


def test_dark_stars_cover_the_sun_card_at_night_only(site):
    # T3 (user, 2026-12-05): 12 dots and 3 sparkles, 2 of them twinkle, in three layers: in the arc, around the text,
    # and beside the text (build.NIGHT_STARS).
    day = render(page("index.html"), site, DATA)
    card = day.split('id="sun"')[1].split("</section>")[0]
    assert len(re.findall(r'class="night-stars[^"]* hidden"', card)) == 3
    night_data = json.loads(json.dumps(DATA))
    night_data["now"]["now"]["time"] = "2026-12-04T20:00:00Z"
    card = render(page("index.html"), site, night_data).split('id="sun"')[1].split("</section>")[0]
    classes = re.findall(r'class="(night-stars[^"]*)"', card)
    assert len(classes) == 3 and not any("hidden" in c.split() for c in classes)
    marks = [m for layer in ("arc", "text", "beside") for m in star_marks(layer)]
    assert sum("r" in m for m in marks) == 12 and sum("d" in m for m in marks) == 3
    assert sum(m.get("delay") is not None for m in marks) == 2
    # A place counted from the right edge or from the text's bottom sits in an inner <svg> moved there.
    assert '<svg x="100%" overflow="visible"><circle cx="-11" cy="93%"' in card
    assert '<svg y="100%" overflow="visible"><circle cx="24" cy="7"' in card


def test_no_star_stands_behind_a_text():
    # User, 2026-12-06: a star sat on the sunrise time under the arc. Each layer keeps clear of its own part, with 2
    # units to spare: the arc's times (bottom 12 of the arc's 52 units, about 30 wide at each end) and the gap to the
    # text (16 px after the arc); the text (y < 0 above it, y > 0 under it). "beside" is cut by the layout.
    for x, y, size, _ in NIGHT_STARS["arc"]["dots"] + NIGHT_STARS["arc"]["sparkles"]:
        box = (x - size, y - size, x + size, y + size)
        for left, right in ((-2, 32), (64, 98)):
            assert not (box[2] > left and box[0] < right and box[3] > 40 - 2 and box[1] < 52 + 2), (x, y)
        assert box[2] < 96 + 16 - 2, (x, y)
    for x, y, size, _ in NIGHT_STARS["text"]["dots"] + NIGHT_STARS["text"]["sparkles"]:
        assert (y + size < -2 if y < 0 else y - size > 2) and x - size >= 0, (x, y)
    assert all(x < 0 for x, *_ in NIGHT_STARS["beside"]["dots"] + NIGHT_STARS["beside"]["sparkles"])


# A simple normal for the steps: mean 0°, cuts at −4, −2, 2 and 4°.
SIMPLE_NORMAL = {
    "temperature_mean_c": 0.0,
    **{f"mean_anomaly_p{p}_c": c for p, c in ((10, -4), (30, -2), (70, 2), (90, 4))},
}


@pytest.mark.parametrize(
    ("mean", "cls", "text"),
    [
        (-5.0, "step-much-colder", "5° colder than usual"),
        (-4.0, "step-much-colder", "4° colder than usual"),  # on a cut: the step below
        (-3.0, "step-colder", "3° colder than usual"),
        (0.4, "step-usual", "As usual"),  # the rounded difference is 0
        (2.0, "step-usual", "2° warmer than usual"),
        (3.0, "step-warmer", "3° warmer than usual"),
        (6.0, "step-much-warmer", "6° warmer than usual"),
    ],
)
def test_the_step_of_today_against_the_normal(mean, cls, text):
    today = {"date": "2026-12-04", "temperature_min_c": mean - 3, "temperature_max_c": mean + 3}
    assert anomaly_step(today, SIMPLE_NORMAL) == {"class": cls, "text": text}


def test_no_step_without_a_normal_or_a_temperature():
    today = {"date": "2026-12-04", "temperature_min_c": None, "temperature_max_c": 1.0}
    assert anomaly_step(today, SIMPLE_NORMAL) is None
    assert anomaly_step({**today, "temperature_min_c": 0.0}, None) is None


def test_the_weather_block_takes_the_colour_of_its_step(site):
    # Today −7 … −2 (mean −4.5) against the normal −1.13: 3.4° colder, between the 10 % and the 30 % point.
    hero = render(page("index.html"), site, DATA).split('aria-label="The weather now"', 1)[1].split("</section>")[0]
    assert 'class="surface-main step-colder ' in hero
    assert "3° colder than usual<" in hero  # no date after it (user, 2026-12-06)
    assert "step-dot" not in hero  # no dots of the five steps (user, 2026-12-06)
    no_normal = json.loads(json.dumps(DATA))
    no_normal["now"]["normal"] = None
    hero = (
        render(page("index.html"), site, no_normal).split('aria-label="The weather now"', 1)[1].split("</section>")[0]
    )
    assert 'class="surface-main  ' in hero and "step-pill" not in hero


@pytest.mark.parametrize(
    ("code", "line"),
    [
        (3, ">feels like −7°<"),  # "Cloudy" only repeats the icon: no word; all in small letters
        (66, ">freezing rain · feels like −7°<"),  # the icon cannot draw the ice
        (None, ">unknown weather · feels like −7°<"),
    ],
)
def test_the_weather_block_says_in_words_only_what_its_icon_cannot(site, code, line):
    data = json.loads(json.dumps(DATA))
    data["now"]["now"]["weather_code"] = code
    hero = render(page("index.html"), site, data).split('aria-label="The weather now"', 1)[1].split("</section>")[0]
    assert line in hero
    data["now"]["now"]["apparent_temperature_c"] = None
    hero = render(page("index.html"), site, data).split('aria-label="The weather now"', 1)[1].split("</section>")[0]
    assert ("mt-2 text-sm text-muted" in hero) == (code != 3)  # no empty line under the temperature


def kyiv(day: int, hm: str) -> str:
    """A Kyiv time of Dec 2026 as UTC ISO text (Kyiv is UTC+2 in winter)."""
    h, m = map(int, hm.split(":"))
    return (datetime(2026, 12, day, h, m, tzinfo=UTC) - timedelta(hours=2)).isoformat()


@pytest.mark.parametrize(
    ("at", "night"),
    [
        # The card turns in the middle of the blue hour (T3; user, 2026-12-05): 4 Dec 16:54:45 and 5 Dec 06:42:13.
        (kyiv(4, "16:54"), False),
        (kyiv(4, "16:55"), True),
        (kyiv(5, "06:42"), True),
        (kyiv(5, "06:43"), False),
        (kyiv(4, "12:00"), False),
        (kyiv(4, "23:00"), True),
    ],
)
def test_the_sun_card_turns_to_night_and_back_in_the_blue_hour(at, night):
    assert sky_state(SUN["sky"], at)["night"] is night


def test_the_sky_strips_move_with_the_hour():
    marks = SUN["sky"]
    noon = sky_state(marks, "2026-12-04T09:47:55+00:00")  # the sun's highest point: the middle of the day strip
    assert abs(noon["day_pos"] - 0.5) < 0.001
    midnight = sky_state(marks, "2026-12-04T21:48:30+00:00")  # the darkest middle of the night strip, no glow
    assert abs(midnight["night_pos"] - 0.5) < 0.001 and midnight["glow"] < 0.001
    halfway = sky_state(marks, kyiv(4, "20:00"))
    assert 0.0 < halfway["night_pos"] < 0.5 and 0.0 < halfway["glow"] < 0.3
    # Before the first mark and after the last one the end marks hold; no marks (an old now.json): no state.
    assert sky_state(marks, "2026-12-01T00:00:00+00:00")["night"] is True
    assert sky_state(marks, "2026-12-09T00:00:00+00:00") == {
        k: marks[-1][k] for k in ("night", "day_pos", "night_pos", "glow")
    }
    assert sky_state([], kyiv(4, "12:00")) is None


def test_the_sky_marks_run_from_the_night_before_to_the_next_sunrise():
    marks = sky_marks(date(2026, 6, 21), 50.45, 30.52, "Europe/Kyiv")  # the shortest night, too
    times = [m["time"] for m in marks]
    assert times == sorted(times) and len(set(times)) == len(times)
    assert [m["night"] for m in marks] == [True, True] + [False] * 8 + [True, True] + [False] * 3
    assert all(0 <= m[k] <= 1 for m in marks for k in ("day_pos", "night_pos"))


def test_the_sun_card_background_follows_the_hour(site):
    day = render(page("index.html"), site, DATA).split('aria-label="Sunrise and sunset"', 1)[1].split(">", 1)[0]
    assert "surface-second sky-card sky-day sky-instant page-block relative" in day and "data-sky='[{" in day
    assert re.search(r'style="--day-pos: 0\.\d+; --night-pos: [\d.]+; --glow: [\d.]+"', day)
    night_data = json.loads(json.dumps(DATA))
    night_data["now"]["now"]["time"] = kyiv(4, "20:00")
    night = render(page("index.html"), site, night_data).split('aria-label="Sunrise and sunset"', 1)[1].split(">", 1)[0]
    assert "sky-card sky-night" in night
