import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from jinja2 import UndefinedError

from mriaka.build import (
    PAGES,
    build_site,
    compass,
    day_label,
    duration,
    local_day,
    local_time,
    precipitation_text,
    pressure_trend,
    read_data,
    render,
    signed,
    since,
    site_context,
    sun_state,
    temperature_class,
    wet_hour_text,
)
from mriaka.charts import base_option
from mriaka.config import load_config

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


DAILY = {
    "location": "Kyiv",
    "timezone": "Europe/Kyiv",
    "updated_at": "2026-12-04T09:17:03Z",
    "warnings": [],
    "hour_step": 3,
    "wet_day_mm": 1.0,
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
            "precipitation_mm": 0.0 if i == 2 else 1.0,
            "precipitation_sources": 7,
            "wet_sources": 0 if i == 2 else 3,
            "wind_speed_ms": 3.6,
            "weather_code": 73,
            "sources": 7,
            "source_names": ["ecmwf_ifs025", "gfs_seamless"],
            # Today from the block 12:00 (Kyiv) on; the last day has no hours yet.
            "hours": daily_hours(4 + i, 4 if i == 0 else 0) if i < 7 else [],
        }
        for i in range(8)
    ],
    "extremes": {
        "warmest": {"date": "2026-12-11", "value": 7.4},
        "coldest": {"date": "2026-12-04", "value": -4.6},
        "wettest": {"date": "2026-12-05", "value": 1.0},
    },
}

SUN = {
    "sunrise": "2026-12-04T05:40:36Z",
    "sunset": "2026-12-04T13:55:30Z",
    "next_sunrise": "2026-12-05T05:41:42Z",
    "day_length_min": 495,
    "day_length_change_min": -2,
}

NOW = {
    "location": "Kyiv",
    "timezone": "Europe/Kyiv",
    "updated_at": "2026-12-04T09:17:03Z",
    "warnings": [],
    "now": {
        "time": "2026-12-04T09:15:00Z",
        "is_day": True,
        "temperature_c": -3.2,
        "apparent_temperature_c": -7.4,
        "relative_humidity_pct": 87.0,
        "dew_point_c": -5.1,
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
            "precipitation_mm": 0.4 if i == 5 else 0.0,
            "weather_code": 71 if i == 5 else 3,
            "is_day": 10 + i < 14,
        }
        for i in range(6)
    ],
    "sun": SUN,
    "tomorrow": {
        "date": "2026-12-05",
        "temperature_min_c": -8.0,
        "temperature_max_c": -4.0,
        "precipitation_mm": 3.0,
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
        "years": 140,
    },
    "anomaly": {
        "chart": "history-anomaly",
        "newest_date": "2026-12-01",
        "newest_title": "Tue 1 Dec",
        "chart_days": 365,
        "shown_days": 90,
        "summary": "The last 30 days were 0.5° warmer than normal.",
        "periods": [{"days": 30, "anomaly_c": 0.5, "text": "+0.5°", "warmer": True}],
        "sources_per_day": [{"sources": 3, "days": 365}],
        "newest_has_fewer_sources": False,
    },
    "sources": [{"name": "ERA5", "since": 1940}],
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
        "models_text": "EC46 only.",
    },
    "weeks": [],
    "seasonal": {"issued": None, "months": []},
    "cgo": {"home": "https://cgo-sreznevskyi.kyiv.ua/", "summary": "", "months": []},
}

# One option per chart of the pages above (the Months fixture has no seasonal and no ЦГО months, so no such charts).
CHARTS = {name: base_option(["Fri 4", "Sat 5"]) for name in ("7-days", "months-outlook", "history-anomaly")}

DATA = {"daily": DAILY, "now": NOW, "history": HISTORY, "months": MONTHS, "charts": CHARTS}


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
    html = render(page("7-days.html"), site, DATA)

    assert len(re.findall(r'<time datetime="2026-12-\d\d"', html)) == 8  # days; the hours have a full time
    assert "Fri 4 Dec · updated 11:17" in html
    assert ">Today<" in html and ">Tomorrow<" in html and ">Sat 5 Dec<" not in html and ">Sun 6 Dec<" in html
    assert "−5°" in html  # the first minimum, with a real minus
    assert "−6…−3" in html and "−1…2" in html  # the range of the models under the minimum and the maximum
    assert "1.0 mm" in html and "in 3 of 7" in html and "4 m/s" in html
    assert ">dry<" in html and "in 0 of 7" not in html  # a dry day: no "in 0 of 7"
    assert "observed" not in html


def test_7_days_opens_the_hours_of_a_day_without_javascript(site):
    html = render(page("7-days.html"), site, DATA)

    assert html.count("<details") == 7  # the last day has no hours: a plain block, nothing to open
    assert html.count("<summary") == 7
    assert re.findall(r"<script[^>]*>", html[: html.index("<footer")]) == [
        '<script type="application/json" id="chart-7-days">'  # the chart option: data, not a script that runs
    ]
    today = html[html.index("<details") : html.index("</details>")]
    assert today.count('<time datetime="2026-12-04T') == 4  # 12:00, 15:00, 18:00, 21:00 Kyiv
    assert ">12:00<" in today and ">21:00<" in today and ">09:00<" not in today
    assert today.count("bg-day") == 1 and today.count("bg-night") == 3
    assert ">0.3<" in today  # the rain of the 18:00 block


def test_7_days_shows_the_chart_with_a_text_summary(site):
    html = render(page("7-days.html"), site, DATA)

    assert 'data-chart="7-days"' in html
    script = html[html.index('<script type="application/json" id="chart-7-days">') :]
    option = script[script.index(">") + 1 : script.index("</script>")]
    assert json.loads(option) == CHARTS["7-days"]  # in the page: no request for it on a visit
    assert "Warmest: Fri 11 Dec, 7°. Coldest: Today, −5°. Most rain or snow: Tomorrow, 1.0 mm." in html


@pytest.mark.parametrize(
    ("file", "preloads"),
    [("7-days.html", True), ("months.html", True), ("index.html", False), ("history.html", False)],
)
def test_only_pages_with_a_chart_on_the_first_screen_preload_echarts(site, file, preloads):
    html = render(page(file), site, DATA)

    assert ('<link rel="preload" href="static/vendor/echarts.min.js" as="script">' in html) is preloads


def test_7_days_marks_observed_days_and_skips_a_single_source_range(site):
    observed = DAILY["days"][0] | {"kind": "observed", "temperature_sources": 1}
    html = render(page("7-days.html"), site, DATA | {"daily": DAILY | {"days": [observed]}})

    assert ">observed<" in html
    assert "−6…−3" not in html  # one source: no range of the models


@pytest.mark.parametrize("name", [p.file for p in PAGES])
def test_open_meteo_is_credited_only_in_the_footer(site, name):
    # The user's decision (2026-12-04): no Open-Meteo link in the page header, the footer credit is enough.
    html = render(page(name), site, DATA)
    headers = re.findall(r"<header.*?</header>", html, flags=re.DOTALL)

    assert not any("open-meteo.com" in header for header in headers)
    assert '<a href="https://open-meteo.com/">' in html[html.index("<footer") :]


def test_footer_credits_every_provider_on_the_site(site):
    html = render(page("index.html"), site, DATA)
    footer = html[html.index("<footer") :]

    for provider in site["attribution"]:
        assert f'<a href="{provider["home"]}">{provider["short"]}</a>' in footer
    assert 'href="sources.html"' in footer
    assert 'href="how-it-works.html"' in footer


def test_how_it_works_lists_every_enabled_source_with_its_schedule(site):
    html = render(page("how-it-works.html"), site, DATA)
    body = html[: html.index("<footer")]

    assert "11 sources" in body
    assert body.count('<td class="py-2 text-sec">') == len(site["sources"]) == 11
    assert '<td class="py-2 text-sec">Open-Meteo Forecast</td>' in body
    assert "every hour" in body and "every day" in body and "every month" in body
    assert "Ogimet" not in body  # enabled = false


def test_how_it_works_shows_the_pipeline_in_order_and_links_the_dbt_docs(site):
    html = render(page("how-it-works.html"), site, DATA)
    steps = ["Download", "Store the raw data", "Transform and test", "Export and build the pages", "Publish"]

    positions = [html.index(f">{title}</h3>") for title in steps]
    assert positions == sorted(positions)
    assert '<a href="docs/">' in html
    assert "/blob/main/.github/workflows/ci.yml" in html


def test_sources_page_names_each_licence(site):
    html = render(page("sources.html"), site, DATA)

    assert html.count("<article") == len(site["attribution"]) == 5
    assert "creativecommons.org/licenses/by/4.0" in html
    assert "Public domain" in html  # NOAA


def test_the_menu_marks_only_the_open_tab(site):
    for p in PAGES:
        html = render(p, site, DATA)
        assert html.count('aria-current="page"') == (1 if p.tab else 0), p.file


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


def test_read_data_gives_the_page_data_and_the_chart_options(tmp_path):
    (tmp_path / "data" / "charts").mkdir(parents=True)
    (tmp_path / "data" / "now.json").write_text(json.dumps(NOW))
    (tmp_path / "data" / "charts" / "7-days.json").write_text(json.dumps(CHARTS["7-days"]))

    assert read_data(tmp_path) == {"now": NOW, "charts": {"7-days": CHARTS["7-days"]}}


def test_a_chart_option_cannot_end_its_script_block(site):
    # A text in an option with "</script>" would end the JSON block and start HTML: tojson writes "<" as \u003c.
    option = base_option(["</script><b>x"])
    html = render(page("7-days.html"), site, DATA | {"charts": CHARTS | {"7-days": option}})

    assert "</script><b>x" not in html
    script = html[html.index('id="chart-7-days">') :]
    assert json.loads(script[script.index(">") + 1 : script.index("</script>")]) == option


def test_a_missing_chart_option_fails_the_build(site):
    # StrictUndefined reaches json.dumps inside `tojson`, which refuses it.
    with pytest.raises(TypeError, match="StrictUndefined"):
        render(page("7-days.html"), site, DATA | {"charts": {}})


def test_page_shows_a_warning_per_stale_source(site):
    daily = DAILY | {
        "warnings": [
            {"source": "Open-Meteo Archive (ERA5)", "since": "2026-12-03T06:17:00Z"},
            {"source": "MET Norway", "since": None},
        ]
    }
    html = render(page("7-days.html"), site, DATA | {"daily": daily})

    assert "Open-Meteo Archive (ERA5): no new data since 3 Dec 08:17" in html
    assert "MET Norway: could not be read" in html
    assert 'role="status"' not in render(page("7-days.html"), site, DATA)  # no warnings, no block


def test_duration_and_compass():
    assert duration(495) == "8 h 15 min"
    assert duration(45) == "45 min"
    assert compass(319) == "NW"
    assert compass(350) == "N"  # 350° is closer to N than to NW
    assert compass(22.4) == "N" and compass(22.6) == "NE"


def test_pressure_trend_ignores_changes_below_1_hpa():
    assert pressure_trend(-0.7) == "steady"
    assert pressure_trend(None) == "steady"
    assert pressure_trend(-1.4) == "falling"
    assert pressure_trend(1.0) == "rising"


def test_precipitation_text():
    assert precipitation_text(73, 3.04) == "snow about 3 mm"
    assert precipitation_text(61, 0.42) == "rain about 0.4 mm"
    assert precipitation_text(3, 0.2) == "rain or snow about 0.2 mm"  # the code says cloudy, the models give water
    assert precipitation_text(73, 0.0) == "dry"


def test_wet_hour_text():
    assert wet_hour_text(None, "Europe/Kyiv") == "dry until midnight"
    assert wet_hour_text({"time": "2026-12-04T16:00:00Z", "now": False, "weather_code": 71}, "Europe/Kyiv") == (
        "snow from 18:00"
    )
    assert wet_hour_text({"time": "2026-12-04T09:00:00Z", "now": True, "weather_code": 61}, "Europe/Kyiv") == "rain now"


def test_sun_state_by_day_and_by_night():
    noon = sun_state(SUN, "2026-12-04T09:48:03Z")  # the middle of the daylight
    assert round(noon["fraction"], 2) == 0.5
    assert (noon["x"], noon["y"]) == (48.0, 4.0)  # the top of the arc
    assert noon["text"] == "Sunset in 4 h 7 min"

    morning = sun_state(SUN, "2026-12-04T04:00:00Z")
    assert morning["x"] is None and morning["text"] == "Sunrise in 1 h 40 min"

    evening = sun_state(SUN, "2026-12-04T20:00:00Z")  # 22:00 in Kyiv: the next sunrise
    assert evening["x"] is None and evening["text"] == "Sunrise in 9 h 41 min"


def test_now_page_shows_the_weather_now(site):
    html = render(page("index.html"), site, DATA)

    assert "−3°" in html and "Cloudy · feels like −7°" in html
    assert "snow from 18:00" in html  # 16:00 UTC
    assert html.count('<time datetime="2026-12-04T1') == 6  # the next 6 hours
    assert html.count("bg-night") == 2  # 16:00 and 17:00 Kyiv are after sunset (15:55)
    assert "07:40 – 15:55" in html and "day 8 h 15 min" in html
    assert 'href="7-days.html"' in html and "snow about 3 mm" in html
    assert "4 m/s NW" in html and "rotate(139deg)" in html  # from NW, the arrow points to SE
    assert 'aria-label="pressure falling"' in html
    assert '<script src="static/now.js" defer>' in html


def test_every_page_links_the_favicon(site):
    for p in PAGES:
        assert '<link rel="icon" href="static/favicon.svg"' in render(p, site, DATA), p.file


def test_now_details_list_has_only_dt_and_dd_in_each_row(site):
    html = render(page("index.html"), site, DATA)
    details = html[html.index("<dl") : html.index("</dl>")]

    # Each row: <div> <dt>…</dt> <dd>…</dd> </div>; Lighthouse "definition-list" fails on anything else.
    assert details.count("<dt") == details.count("<dd") == 6
    assert "</span>\n      <dt" not in details
