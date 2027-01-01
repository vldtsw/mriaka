import json
import re
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from jinja2 import UndefinedError

from mriaka.build import (
    FALL_HALF,
    HOW_IT_WORKS,
    PAGES,
    YEAR_AXIS,
    YEAR_BOTTOM,
    YEAR_TOP,
    YEAR_W,
    air_text,
    build_site,
    compared_with_today,
    day_change,
    detail_lines,
    fill_measures,
    hours_scene,
    measure_site,
    moon_state,
    precipitation_badge,
    pressure_text,
    render,
    site_context,
    sky_details,
    sky_lines,
    sky_state,
    sun_state,
    temp_gradient,
    uv_text,
    week_change,
    year_curve,
)
from mriaka.charts import base_option
from mriaka.config import load_config
from mriaka.export import column_stops, temperature_bar
from mriaka.export_common import to_utc_text
from mriaka.sun import moon_events, moon_summary, season_marks, sky_marks, year_of_days

CONFIG = Path(__file__).resolve().parents[1] / "config.toml"


CHANCES = [42, 29, 0, None, 100, 55, 60, 30]  # the chance of rain or snow of the 8 days, %

DAILY = {
    "location": "Kyiv",
    "timezone": "Europe/Kyiv",
    "updated_at": "2026-12-04T09:17:03Z",
    "warnings": [],
    "wet_day_mm": 1.0,
    "probability_min_pct": 30,
    "zero_pct": 38.3,  # 0 °C on the week −4.6 … 7.4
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
            "temperature_column": temperature_bar(-4.6 + i, 0.4 + i, -4.6, 7.4, column_stops(-4.6, 7.4)),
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
    "day_length_change_s": -118,
    "week_change_s": -580,
    "last_night_length_min": 945,
    "night_length_min": 947,
    "sky": [{**m, "time": to_utc_text(m["time"])} for m in sky_marks(date(2026, 12, 4), 50.45, 30.52, "Europe/Kyiv")],
    "year": year_of_days(date(2026, 12, 4), 50.45, 30.52),
    "year_marks": [{**m, "time": to_utc_text(m["time"])} for m in season_marks(date(2026, 6, 4), date(2027, 6, 5))],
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
    "phase": "Waning crescent",
    "next_full": "2026-12-24T01:28:00Z",
    "next_new": "2026-12-09T00:52:00Z",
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
        "european_aqi": 49.0,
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
            "time": f"2026-12-{4 + (9 + i) // 24:02d}T{(9 + i) % 24:02d}:00:00Z",
            "temperature_c": -3.0 - i / 2,
            "weather_code": 71 if i == 6 else 3,
            "precipitation_probability_pct": {5: 14, 6: 60}.get(i, 0 if i else None),
            "falls": "snow" if i == 6 else None,
        }
        for i in range(25)
    ],
    "sun": SUN,
    "moon": MOON,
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
        "first_year": 1881,
        "last_year": 2023,
        "years": 140,
        "chart": "history-this-day",
        "today_min_c": -1.0,
        "today_max_c": 2.0,
        "scale": {"normal": {"left": 47.9, "width": 14.4}, "today": {"left": 57.2, "width": 9.8}},
        "glow": {"class": "glow-warmer", "x": 62.1},
        "place": {"warmer_than_pct": 36, "first_year": 1881, "years": 141},
    },
    "rain": {
        "chart": "history-rain-this-day",
        "first_year": 1881,
        "last_year": 2025,
        "years": 143,
        "dry_years": 102,
        "wet_mm": 1.0,
        "record": {"value_mm": 28.0, "year": 2008},
        "today_mm": 3.3,
        "usual": {"low_mm": 2, "high_mm": 6},
        "scale": {"usual": {"left": 6.4, "width": 15.0}, "today": {"left": 11.8, "width": 0.0}},
        "glow": {"class": "glow-usual", "x": 11.8},
        "wet_years": 41,
        "lead": "Today's 3.3 mm is more than on this day in 88 % of the years since 1881",
    },
    "rain_stripes": {
        "chart": "history-rain-stripes",
        "years": 143,
        "first_year": 1881,
        "last_year": 2025,
        "normal_mm": 583,
    },
    "seasons": {
        "periods": ["1882–1911", "1997–2026"],
        "period_years": 30,
        "frost_last_year": 2022,
        "lead": "Every season of 1997–2026 is 1.9–2.8° warmer than in 1882–1911",
        "seasons": [
            {
                "name": "Winter",
                "change_text": "+2.8°",
                "change_class": "text-warm",
                "range_text": "−4.9° → −2.1°",
                "days": {"label": "days below 0°", "text": "51 → 36"},
            },
            {
                "name": "Spring",
                "change_text": "+2.7°",
                "change_class": "text-warm",
                "range_text": "+7.0° → +9.7°",
                "days": None,
            },
        ],
    },
    "air": {
        "first_year": 2013,
        "last_year": 2026,
        "cleanest": {"month": "Jul", "hour": 17, "time": "17:00", "ugm3": 7},
        "dustiest": {"month": "Feb", "hour": 21, "time": "21:00", "ugm3": 20},
        "lead": "The dustiest air is on winter evenings, the cleanest on summer afternoons",
        "months": [{"name": "Jan", "hours": [50] * 24}],
    },
    "trend": {
        "chart": "history-trend",
        "first_year": 1881,
        "last_year": 2025,
        "years": 143,
        "lead": "+0.2° every 10 years since 1881, +0.7° since 1976",
    },
    "stripes": {
        "chart": "history-stripes",
        "first_year": 1881,
        "last_year": 2025,
        "years": 143,
        "normal_c": 9.0,
        "summary": "The 9 warmest years are all since 2007",
    },
    "cgo": {
        "chart": "history-months",
        "summary": "1 of 1 months warmer than the 1991–2020 normal",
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
        "summary": "Highs −5° to 2°, lows −8° to −1°. 2° colder than today.",
        "verdict": "Near normal",
        "step": "step-usual",
        "models": [{"model": "EC46", "last": "2027-01-17"}],
    },
    "weeks": [
        {
            "start": "2026-12-04",
            "end": "2026-12-10",
            "label": "4–10 Dec",
            "temperature_min_c": -6.4,
            "temperature_max_c": -0.6,
            "temperature_bar": temperature_bar(-6.4, -0.6, -6.4, 0.6),
            "normal_temperature_min_c": -5.2,
            "normal_temperature_max_c": 0.6,
            "normal_bar": temperature_bar(-5.2, 0.6, -6.4, 0.6),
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
        "months-outlook",
        "history-this-day",
        "history-rain-this-day",
        "history-rain-stripes",
        "history-trend",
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


def test_every_page_links_the_credits_only_from_the_footer(site):
    # No Open-Meteo link in the page header and no list of providers in the footer: the footer links Licences and
    # sources, where every provider is credited.
    for p in PAGES:
        html = render(p, site, DATA)
        headers = re.findall(r"<header.*?</header>", html, flags=re.DOTALL)
        footer = html[html.index("<footer") :]

        assert not any("open-meteo.com" in header for header in headers), p.file
        # The Sources page does not link itself.
        link = '<span aria-current="page">' if p.file == "sources.html" else '<a href="sources.html">'
        assert link + "Licences and sources" in footer, p.file
        assert "open-meteo.com" not in footer, p.file


def test_a_missing_field_fails_the_build(site):
    broken = {**DAILY, "days": [{k: v for k, v in DAILY["days"][0].items() if k != "weather_code"}]}
    with pytest.raises(UndefinedError):
        render(page("index.html"), site, {"daily": broken, "now": NOW})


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
    # 2026-12-05: a stray line pasted above `{% extends %}` went live as text at the top of Now.
    assert all(p.read_text().lstrip().startswith("<!DOCTYPE html>") for p in paths if p.suffix == ".html")
    assert (tmp_path / "static" / "fonts" / "space-grotesk-latin.woff2").exists()
    assert (tmp_path / "static" / "now.js").exists()
    assert 'id="chart-history-this-day"' in (tmp_path / "history.html").read_text()


def test_every_measured_number_of_how_it_works_is_filled(site, tmp_path, monkeypatch):
    # A data-measure key that build.py does not fill would show "…" on the live page, unseen.
    (tmp_path / "static").mkdir()
    (tmp_path / "static" / "app.css").write_text("a{color:red}" * 1000)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "index.html").write_bytes(b"x" * 5_000_000)  # the dbt docs do not count in the site size
    html = render(page(HOW_IT_WORKS), site, DATA)
    (tmp_path / HOW_IT_WORKS).write_text(fill_measures(html, {"build": "0.2"}))
    monkeypatch.setenv("RUN_STARTED_AT", str(time.time() - 65))

    measure_site(tmp_path)

    filled = dict(re.findall(r'data-measure="(\w+)">([^<]*)<', (tmp_path / HOW_IT_WORKS).read_text()))
    assert filled == {"run": "~1", "build": "0.2", "css": "0", "size": "0.0"}


@pytest.mark.parametrize(
    ("pct", "text"), [(0, "colder than this day in every year"), (100, "warmer than this day in every year")]
)
def test_today_at_an_end_of_the_years_says_every_year(site, pct, text):
    day = HISTORY["on_this_day"] | {"place": {"warmer_than_pct": pct, "first_year": 1881, "years": 141}}
    html = render(page("history.html"), site, DATA | {"history": HISTORY | {"on_this_day": day}})

    assert f"Today is {text} since 1881<" in html


def test_history_without_a_forecast(site):
    day = HISTORY["on_this_day"] | {"place": {"warmer_than_pct": None, "first_year": 1881, "years": 141}}
    rain = HISTORY["rain"] | {"today_mm": None, "lead": "", "scale": {"usual": None, "today": None}, "glow": None}
    html = render(page("history.html"), site, DATA | {"history": HISTORY | {"on_this_day": day, "rain": rain}})
    caption = html[html.index('id="chart-history-this-day"') :].split("</figcaption>")[0]

    assert "Today is" not in caption
    assert "today <span" not in html.split('id="rain-title"')[1].split("</section>")[0]


def test_a_bars_gradient_stays_inside_the_bar():
    # Stops outside 0 … 100 % were one flat colour on a real screen, but not in Chromium, so no shot shows it.
    def shares(stops):
        return re.findall(r"--color-temp-(\w+)\) (\d+)%, var\(--temp-\w+-near\)\) ([\d.-]+)%", temp_gradient(stops))

    # A day of 3 … 6 °C in a week of 0 … 6 °C, then one across 0 °C, then a week of one temperature.
    assert shares([-200.0, -100.0, -100.0, 100.0]) == [("warm", "50", "0"), ("warm", "100", "100")]
    assert shares([-50.0, 50.0, 50.0, 150.0]) == [
        ("cold", "50", "0"), ("cold", "0", "50"), ("warm", "0", "50"), ("warm", "50", "100"),
    ]  # fmt: skip
    assert shares([0.0, 0.0, 0.0, 0.0]) == [("warm", "100", "0"), ("warm", "100", "100")]


def test_the_days_show_a_chance_of_rain_or_snow_only_from_30_percent(site):
    # The days of Now's Tomorrow card: a smaller chance is not shown.
    pattern = r"chance of rain or snow </span>(\d+)%"
    now = render(page("index.html"), site, DATA)
    days = now.split('aria-label="Tomorrow and the next days"')[1].split("</section>")[0]
    assert DAILY["probability_min_pct"] == 30
    assert re.findall(pattern, days) == [str(c) for c in CHANCES if c is not None and c >= 30]


@pytest.mark.parametrize(
    ("tomorrow", "today", "text"),
    [
        (-4.3, 0.4, -4),  # as shown: −4° and 0°, not 4.7°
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
        # No amount, but some models are wet: the drop and the chance; "dry" would contradict "20%".
        (3, 0.0, 20, {"icon": "drop", "kind": "rain or snow", "amount": "", "chance": "20%"}),
        (73, 0.0, 14, None),
    ],
)
def test_precipitation_badge(code, mm, chance, badge):
    assert precipitation_badge(code, mm, chance, 15) == badge


@pytest.mark.parametrize(
    ("uv_index", "text"),
    [
        (0.45, "0 · Low"),  # rounded once (0.45 -> 0.5 -> 1 would be twice)
        (2.4, "2 · Low"),
        (2.5, "3 · Moderate"),  # a half goes up, not to the even number
        (11.0, "11 · Extreme"),
        (None, "–"),
    ],
)
def test_uv_text_uses_the_who_levels(uv_index, text):
    assert uv_text(uv_index) == text


@pytest.mark.parametrize(
    ("european_aqi", "text"),
    [
        (20.0, "20 · Good"),  # a bound belongs to the lower level
        (21.0, "21 · Fair"),
        (100.0, "100 · Very poor"),
        (101.0, "101 · Extreme"),
        (None, "–"),
    ],
)
def test_air_text_uses_the_european_levels(european_aqi, text):
    assert air_text(european_aqi) == text


@pytest.mark.parametrize(
    ("changes", "lines"),
    [
        (  # frost; the levels are those of the whole numbers in the rows
            {"temperature_c": 0.3, "apparent_temperature_c": -3.0, "relative_humidity_pct": 95.0, "uv_index": 2.5},
            {
                "wind": "It is 0°, but feels like −3°.",
                "humidity": "Indoors, at 21°, this air is only about 24 % humid.",
                "pressure": "1 mm lower than 3 hours ago.",
                "uv": "Moderate: hat and sunscreen, shade at midday.",
            },
        ),
        (  # heat, no change of pressure
            {"temperature_c": 29.8, "apparent_temperature_c": 30.2, "pressure_change_3h_hpa": 0.3},
            {
                "wind": "It is 30° and feels like 30°.",
                "humidity": None,
                "pressure": "Steady for the last 3 hours.",
            },
        ),
        (  # a source is down
            {"apparent_temperature_c": None, "pressure_change_3h_hpa": None, "european_aqi": None, "uv_index": None},
            {"wind": None, "pressure": None, "air": None, "uv": None},
        ),
    ],
)
def test_the_lines_about_now_on_the_detail_cards(changes, lines):
    now = NOW["now"] | {"pressure_change_3h_hpa": -1.4} | changes
    assert detail_lines(now, NOW["today"]).items() >= lines.items()


def test_the_pressure_is_shown_in_millimetres_of_mercury(site):
    # User, 2026-12-06: mm Hg, not hPa; the data stays in hPa. 1013.25 hPa is the standard atmosphere, 760 mm Hg.
    assert pressure_text(1013.25) == "760 mm Hg"
    assert pressure_text(None) == "–"
    html = render(page("index.html"), site, DATA)
    assert re.search(r"Pressure</button></dt>\s*<dd[^>]*>771 mm Hg</dd>", html)  # 1028 hPa
    assert "hPa" not in html


def test_stale_data_is_an_icon_in_the_weather_block_of_now_only(site):
    stale = [{"source": "MET Norway", "since": "2026-12-03T10:00:00Z"}]
    data = DATA | {key: DATA[key] | {"warnings": stale} for key in ("now", "daily", "history", "months")}
    html = render(page("index.html"), site, data)
    block = html.split('aria-label="The weather now"')[1].split("</section>")[0]

    assert 'popovertarget="stale-data"' in block
    assert "MET Norway: no new data since" in html
    assert "stale-data" not in render(page("index.html"), site, DATA)  # no warning: no icon
    # Only Now shows it: the other pages stay as they are.
    for other in ("months.html", "history.html"):
        assert "stale-data" not in render(page(other), site, data)


def test_the_moon_matches_the_naval_observatory():
    # aa.usno.navy.mil/api/rstt/oneday?date=2026-12-05&coords=50.45,30.52: rise 02:00, set 11:31 UTC, 12 % lit.
    moon = moon_summary(datetime(2026, 12, 5, 12, tzinfo=UTC), 50.45, 30.52)
    times = [(t.strftime("%d %H:%M"), kind) for t, kind in moon["events"]]
    assert ("05 02:00", "rise") in times and ("05 11:31", "set") in times
    assert 8 <= moon["lit_pct"] <= 12 and not moon["waxing"] and moon["phase"] == "Waning crescent"
    # aa.usno.navy.mil/api/moon/phases/date: new moon 9 Dec 00:52, full moon 24 Dec 01:28 UTC (Meeus, not astral's
    # age: that was 8 and 12 hours off, a day off in Kyiv).
    for key, usno in (("next_new", "2026-12-09T00:52Z"), ("next_full", "2026-12-24T01:28Z")):
        assert abs(moon[key] - datetime.fromisoformat(usno)) < timedelta(minutes=3)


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
    assert up["up"] and (up["x"], up["y"]) == (48.0, 6.0) and (up["rise"], up["set"]) == (rise, moonset)
    # More than 3 hours ahead: the clock time (13:31 Kyiv); 3 hours or less: a countdown (user, 2026-12-06).
    assert up["event"] == "Moonset at 13:31"
    assert moon_state(MOON, "2026-12-05T08:31:00Z", "Europe/Kyiv")["event"] == "Moonset in 3 h 0 min"
    assert moon_state(MOON, "2026-12-05T08:30:00Z", "Europe/Kyiv")["event"] == "Moonset at 13:31"
    # After the moon's last event of the data there is no rise to name, and no pass.
    gone = moon_state(MOON, "2026-12-09T12:00:00Z", "Europe/Kyiv")
    assert (gone["event"], gone["rise"], gone["set"]) == ("", None, None)


def test_the_big_line_of_the_sun_card_is_the_state_of_the_sky():
    # User, 2026-12-06: at 16:11 the big line "07:43 – 15:54" was a day that had ended. Now it says what is in the sky;
    # under it by day the day's length (sheet CW1; at night nothing, "too much text"), and under the arc the times of
    # its two ends: the sun's, or the moon's when the arc is the moon's (AJ1).
    def lines(at: str, sun: dict = SUN, moon: dict = MOON) -> dict:
        return sky_lines(sun, sun_state(sun, at), moon_state(moon, at, "Europe/Kyiv"), "Europe/Kyiv")

    # By day: the sunset as a countdown and today's day.
    assert lines("2026-12-04T09:15:00+00:00") == {
        "head": "Sunset in 4 h 40 min",
        "next": "",
        "length": "Day 8 h 15 min",
        "arc": ("07:40", "15:55"),
        "arc_of": "sun",
    }
    # At night, the moon rises (04:00 Kyiv) before the sun (07:41): the moon's event, and its pass under the arc;
    # the sunrise as a line of its own, under the moon's.
    assert lines("2026-12-04T20:00:00+00:00") == {
        "head": "Moonrise at 04:00",
        "next": "Sunrise in 9 h 41 min",
        "length": "",
        "arc": ("04:00", "13:31"),
        "arc_of": "moon",
    }
    # At night the big line is the event that comes first: the moon is up until 13:31 Kyiv, the sun rises at 07:41,
    # so the sunrise; the arc stays the moon's (before, "Moonset at 13:31" hid the sunrise).
    assert lines("2026-12-05T03:00:00+00:00")["head"] == "Sunrise in 2 h 41 min"
    # A moon that rises less than an hour before the sun (07:41:42 Kyiv) does not count (8 Dec 2026: moonrise 07:37,
    # sunrise 07:46, "Moonrise at 07:37" all night); an hour before it does.
    for rise, arc_of in (("2026-12-05T04:42:00Z", "sun"), ("2026-12-05T04:41:42Z", "moon")):
        dawn = {**MOON, "events": [{"time": rise, "kind": "rise"}, {"time": "2026-12-05T13:00:00Z", "kind": "set"}]}
        assert lines("2026-12-04T20:00:00+00:00", moon=dawn)["arc_of"] == arc_of
    # At night with no moon before the sunrise: the sunrise as a countdown, the coming day under the arc.
    late = {**MOON, "events": [e for e in MOON["events"] if e["time"] < "2026-12-05"]}
    assert lines("2026-12-04T20:00:00+00:00", moon=late) == {
        "head": "Sunrise in 9 h 41 min",
        "next": "",
        "length": "",
        "arc": ("07:41", "15:54"),
        "arc_of": "sun",
    }
    early = lines("2026-12-04T03:00:00+00:00", moon={**MOON, "events": []})
    assert early == {
        "head": "Sunrise in 2 h 40 min",
        "next": "",
        "length": "",
        "arc": ("07:40", "15:55"),
        "arc_of": "sun",
    }
    # The moon up before the sunrise (02:46–13:14 Kyiv): its pass, though it sets by day.
    assert lines("2026-12-04T03:00:00+00:00")["arc"] == ("02:46", "13:14")


@pytest.mark.parametrize(
    ("change_s", "said"), [(-38, ("38 s", "shorter day")), (89, ("1 min", "longer day")), (0, None)]
)
def test_the_day_says_its_change_since_yesterday(change_s: int, said: tuple[str, str] | None) -> None:
    # Near the solstices the change is under a minute: whole minutes would say 0.
    assert day_change({**SUN, "day_length_change_s": change_s}) == said


@pytest.mark.parametrize(
    ("change_s", "said"),
    [
        (428, "The day gets 7 min longer over the next 7 days"),
        (-128, "The day gets 2 min shorter over the next 7 days"),
        (-13, "The day stays about the same over the next 7 days"),  # a week over the June solstice
    ],
)
def test_the_day_length_says_its_change_over_the_next_7_days(change_s: int, said: str) -> None:
    assert week_change({**SUN, "week_change_s": change_s}) == said


def test_the_opened_sun_card_shows_what_comes_next():
    # Round SB2 (user, 2026-12-17): per body the next set and rise in time order, with the day beside a time that is
    # not today (no countdown); after the sunset no "tomorrow" beside the sun's two times (round ME4).
    # static/now.js mirrors it.
    def details(at: str, arc_ends: tuple = ()) -> dict:
        return sky_details(SUN, MOON, at, "Europe/Kyiv", tuple(datetime.fromisoformat(t) for t in arc_ends))

    noon = details("2026-12-04T10:00:00Z")  # 12:00 Kyiv; sunset 15:55, the moon set at 13:14 and rises at 04:00
    assert [(e["verb"], e["time"], e["when"]) for e in noon["sun"]] == [
        ("Sets", "15:55", ""),
        ("Rises", "07:41", "tomorrow"),
    ]
    assert [(e["verb"], e["time"], e["when"]) for e in noon["moon"]] == [
        ("Sets", "13:14", ""),
        ("Rises", "04:00", "tomorrow"),
    ]
    # The next full moon by its Kyiv date (01:28 UTC is 03:28 Kyiv).
    assert noon["full_moon"] == "24 Dec"
    # After the sunset: both sun events tomorrow, said by neither.
    evening = details("2026-12-04T18:00:00Z")
    assert [(e["verb"], e["when"]) for e in evening["sun"]] == [("Rises", ""), ("Sets", "")]
    # After midnight the coming day is today's: no "tomorrow".
    night = details("2026-12-04T23:00:00Z")
    assert night["sun"][0] == {"verb": "Rises", "kind": "rise", "time": "07:41", "when": ""}
    # Round SC1 (user, 2026-12-17): a time under the arc is not repeated: by day the sunset goes, at night with the
    # moon's arc its set.
    by_day = details("2026-12-04T10:00:00Z", (SUN["sunrise"], SUN["sunset"]))
    assert [e["verb"] for e in by_day["sun"]] == ["Rises"] and len(by_day["moon"]) == 2
    moon_arc = details("2026-12-04T10:00:00Z", ("2026-12-04T00:46:00Z", "2026-12-04T11:14:00Z"))
    assert [e["verb"] for e in moon_arc["moon"]] == ["Rises"]
    # The dial: the day 07:41–15:54 as an arc over the top (00 at the bottom), the hand at 01:00 near the bottom.
    assert night["dial"]["day"].startswith("M") and " 0 0 1 " in night["dial"]["day"]
    assert night["dial"]["hand"][3] > 75


def test_the_year_curve_spans_the_shortest_to_the_longest_day():
    # Round DA9 (user, 2026-12-17): half a year each side of today (4 Dec, the middle point), the longest day at the
    # top of the curve and the shortest at its bottom; a screen reader gets both, with their dates.
    curve = year_curve(SUN["year"], SUN["year_marks"], "Europe/Kyiv")
    ys = [float(xy.split(" ")[1]) for xy in curve["path"][1:].split("L")]
    assert (min(ys), max(ys)) == (YEAR_TOP, YEAR_BOTTOM) and curve["today"][0] == (YEAR_AXIS + YEAR_W) / 2
    assert "shortest 7 h 5" in curve["said"] and " Dec, longest 16 h " in curve["said"] and " Jun." in curve["said"]


def test_the_weather_over_the_city_stands_at_its_hours():
    # The one hour of snow (60 %) falls only under its own cloud, not in the clear sky beside it.
    scene = hours_scene(NOW["hours"], SUN, 15, "Europe/Kyiv")
    xs = [float(x) for x in re.findall(r"M([\d.]+) ", "".join(scene["snow"]))]
    cloud = next(sign["x"] for sign in scene["signs"] if sign["kind"] == "wet")
    assert len(xs) == 12 and all(abs(x - cloud) <= FALL_HALF + 0.1 for x in xs)
    assert not any(scene["rain"]) and "up to 60% at 17:00" in scene["said"]
    assert [sign["kind"] for sign in scene["signs"]] == [*["cloudy"] * 3, "wet", *["cloudy"] * 2]
    # Rain in every hour: still nothing between the clouds.
    rain = hours_scene([h | {"falls": "rain"} for h in NOW["hours"]], SUN, 15, "Europe/Kyiv")
    for x in re.findall(r"M([\d.]+) ", "".join(rain["rain"])):
        assert min(abs(float(x) - sign["x"]) for sign in rain["signs"]) <= FALL_HALF + 0.1
    # Clear hours: one sun and one moon by our sunset, then the moon and the next sun by the next sunrise.
    clear = [h | {"weather_code": 0, "falls": None} for h in NOW["hours"]]
    for hours, kinds in ((clear, ["clear", "clear-night"]), (clear[12:], ["clear-night", "clear"])):
        signs = hours_scene(hours, SUN, 15, "Europe/Kyiv")["signs"]
        assert [sign["kind"] for sign in signs] == kinds
        # Over a time, not in the gap between two: the bell tower there hid the sun.
        assert all(round((sign["x"] - 16) / 380 * 12, 1) % 2 == 1 for sign in signs)


def test_the_marks_of_the_year_come_at_the_published_times():
    # The solstices and equinoxes from astral, the perihelion and aphelion from Meeus (astral's distance missed the
    # aphelion of 2026 by 32 h). Published (checked 2026-12-17): December solstice 2026 20:50 UTC (NZ Nautical
    # Almanac), aphelion 2026 6 Jul 17:30, perihelion 2027 3 Jan 02:33 (EarthSky).
    marks = {m["kind"]: m["time"] for m in season_marks(date(2026, 6, 16), date(2027, 6, 17))}
    published = {
        "december_solstice": (datetime(2026, 12, 21, 20, 50, tzinfo=UTC), 10),
        "aphelion": (datetime(2026, 7, 6, 17, 30, tzinfo=UTC), 240),
        "perihelion": (datetime(2027, 1, 3, 2, 33, tzinfo=UTC), 240),
    }
    for kind, (moment, minutes) in published.items():
        assert abs(marks[kind] - moment) <= timedelta(minutes=minutes), kind
    assert len(marks) == 6


def test_every_id_is_unique_and_every_popover_button_opens_a_card(site):
    # static/now.js finds the card and the parts of the arc by id; a repeated id makes it move the wrong element
    # (the card and the sun group were both "sun": the sun stayed while the sky under it moved on). A button whose
    # popovertarget names no popover (a chart's ⓘ, the stale data icon) does nothing, with no error anywhere.
    for p in PAGES:
        html = render(p, site, DATA)
        ids = re.findall(r'\sid="([^"]+)"', html)
        assert len(ids) == len(set(ids)), (p.file, sorted(i for i in set(ids) if ids.count(i) > 1))
        cards = set(re.findall(r'\sid="([^"]+)" popover', html))
        assert set(re.findall(r'popovertarget="([^"]+)"', html)) <= cards, p.file


def kyiv(day: int, hm: str) -> str:
    """A Kyiv time of Dec 2026 as UTC ISO text (Kyiv is UTC+2 in winter)."""
    h, m = map(int, hm.split(":"))
    return (datetime(2026, 12, day, h, m, tzinfo=UTC) - timedelta(hours=2)).isoformat()


@pytest.mark.parametrize(
    ("at", "night"),
    [
        # The card turns at the sunset and the sunrise, as the weather block and the hours (user, 2026-12-18):
        # 4 Dec 15:55:16 and 5 Dec 07:41:50.
        (kyiv(4, "15:55"), False),
        (kyiv(4, "15:56"), True),
        (kyiv(5, "07:41"), True),
        (kyiv(5, "07:42"), False),
    ],
)
def test_the_sun_card_turns_to_night_and_back_at_the_sunset_and_the_sunrise(at, night):
    assert sky_state(SUN["sky"], at)["night"] is night


def test_the_sky_marks_run_from_the_night_before_to_the_next_sunrise():
    marks = sky_marks(date(2026, 6, 21), 50.45, 30.52, "Europe/Kyiv")  # the shortest night, too
    times = [m["time"] for m in marks]
    assert times == sorted(times) and len(set(times)) == len(times)
    assert [m["night"] for m in marks] == [True] * 6 + [False] * 4 + [True] * 6 + [False] * 2
    assert all(0 <= m[k] <= 1 for m in marks for k in ("day_pos", "night_pos"))
