import json
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import polars as pl
import pytest

from mriaka.build import PAGES, read_data, render, site_context
from mriaka.charts import COLOURS
from mriaka.config import load_config
from mriaka.export_months import (
    EXTENDED_SCHEMA,
    degrees,
    difference_text,
    export_months,
    half_up,
    model_spans,
    outlook_chart,
    rain_difference_text,
    seasonal_chart,
    spans_text,
    week_label,
)

CONFIG = Path(__file__).resolve().parents[1] / "config.toml"
LOCATION = {"name": "Kyiv", "timezone": "Europe/Kyiv", "latitude": 50.45, "longitude": 30.52}
SOURCES = {
    "open_meteo_seasonal_ec46": {"title": "Open-Meteo Seasonal EC46"},
    "open_meteo_forecast": {"title": "Open-Meteo Forecast"},
}
NOW = datetime(2026, 12, 4, 12, 20, tzinfo=UTC)


@pytest.fixture
def cfg(tmp_path):
    """A tiny DuckDB file with the relations export_months.py reads: 21 outlook days from 3 Dec (UTC) whose models
    drop from 3 to 1, three weeks, two SEAS5 months and 14 ЦГО months."""
    database = tmp_path / "mriaka.duckdb"
    with duckdb.connect(database) as con:
        con.execute("set TimeZone = 'UTC'")
        con.execute("""
            create table mart_extended as
            select cast(date '2026-12-03' + to_days(cast(i as integer)) as date) as utc_date,
                   case when i < 14 then 3 when i < 17 then 2 else 1 end as sources,
                   case when i < 14 then 'ecmwf_ec46,gem_global_ensemble,ncep_gefs05'
                        when i < 17 then 'ecmwf_ec46,gem_global_ensemble' else 'ecmwf_ec46' end as source_names,
                   -6.04 + i / 10 as temperature_min_c, -12.0 - i as temperature_min_c_low,
                   0.46 + i / 10 as temperature_max_c, 3.0 + i as temperature_max_c_high,
                   -2.0 as normal_temperature_min_c, 1.0 as normal_temperature_max_c,
                   -4.04 + i / 10 as anomaly_temperature_min_c, -0.54 + i / 10 as anomaly_temperature_max_c
            from range(21) as t(i)
        """)
        con.execute("""
            create table mart_extended_weekly as
            select * from (values
                (1, date '2026-12-03', date '2026-12-09', 3, -1.2, -0.6, 8.34, 10.5),
                (2, date '2026-12-10', date '2026-12-16', 3, 0.2, 0.1, 12.5, 10.4),
                (3, date '2026-12-17', date '2026-12-23', 1, 1.0, 0.6, 4.0, 9.6)
            ) as t(week, week_start, week_end, sources_min, anomaly_temperature_min_c, anomaly_temperature_max_c,
                   precipitation_mm, normal_precipitation_mm)
        """)
        con.execute("""
            create table mart_seasonal as
            select * from (values
                (date '2026-11-01', 'ecmwf_seas5_ensemble_mean', 0.4, 1.0),
                (date '2026-12-01', 'ecmwf_seas5_ensemble_mean', 1.3, 4.5),
                (date '2027-01-01', 'ecmwf_seas5_ensemble_mean', -0.7, -2.3)
            ) as t(month_start, model, temperature_anomaly_k, precipitation_anomaly_mm),
            (select timestamptz '2026-12-04 12:03:05+00' as ingested_at)
        """)
        con.execute("""
            create table mart_cgo_monthly as
            select cast(date '2025-10-01' + to_months(cast(i as integer)) as date) as month_start,
                   case when i = 13 then null else -1.0 + i end as temperature_mean_c,
                   1.0 as normal_temperature_mean_c,
                   case when i = 13 then null else -2.0 + i end as anomaly_temperature_mean_c
            from range(14) as t(i)
        """)
        con.execute(
            "create table stg_open_meteo_ensemble as select timestamptz '2026-12-04 12:03:05+00' as ingested_at"
        )
        con.execute(
            "create table stg_open_meteo_seasonal_ec46 as select timestamptz '2026-12-04 12:03:11+00' as ingested_at"
        )
    return {
        "location": LOCATION,
        "storage": {
            "database": str(database),
            "site_root": str(tmp_path / "site"),
            "freshness": str(tmp_path / "sources.json"),
        },
        "sources": SOURCES,
        "providers": {"cgo": {"home": "https://cgo-sreznevskyi.kyiv.ua/"}},
    }


def export(cfg):
    paths = export_months(cfg, NOW)
    return paths, json.loads(paths[0].read_text())


def test_export_writes_the_page_and_three_charts(cfg):
    paths, data = export(cfg)

    assert [p.name for p in paths] == ["months.json", "months-outlook.json", "months-seasonal.json", "months-cgo.json"]
    assert data["updated_at"] == "2026-12-04T12:03:11Z"  # the newest ensemble download, not the hourly forecast
    assert data["today"] == "2026-12-04"


def test_the_outlook_starts_today(cfg):
    _, data = export(cfg)
    outlook = data["outlook"]

    assert (outlook["first"], outlook["last"], outlook["days"]) == ("2026-12-04", "2026-12-23", 20)  # not 3 Dec
    assert outlook["range"] == "4 Dec – 23 Dec"
    assert outlook["summary"] == "Highs 1° to 2°, lows −6° to −4°. On average 1.2° colder than the 1991–2020 normal."
    assert outlook["models_text"] == "GEFS until 16 Dec, GEM until 19 Dec; then EC46 alone."


def test_weeks_say_the_difference_and_the_models_honestly(cfg):
    _, data = export(cfg)
    first, second, third = data["weeks"]  # week 1 ends 9 Dec: not past yet on 4 Dec

    assert first["label"] == "3–9 Dec"
    assert (first["temperature_text"], first["temperature_class"]) == ("0.9° colder than normal", "text-cold")
    assert first["precipitation_text"] == "rain and snow 8 mm (normal 11)"  # 10.5 rounds up, not to even
    assert (first["models_text"], first["fewer_models"]) == ("3 models", False)
    assert second["temperature_text"] == "near normal"
    assert (third["models_text"], third["fewer_models"]) == ("down to 1 model", True)


def test_seasonal_starts_this_month_and_rain_is_per_month(cfg):
    _, data = export(cfg)
    months = data["seasonal"]["months"]

    assert [m["label"] for m in months] == ["Dec 2026", "Jan 2027"]  # November is past
    assert months[0]["temperature_text"] == "1.3° warmer"
    assert months[0]["precipitation_text"] == "5 mm more"  # 4.5 -> 5
    assert months[1]["temperature_text"] == "0.7° colder" and months[1]["precipitation_text"] == "2 mm less"


def test_cgo_shows_the_last_12_months_with_data(cfg):
    _, data = export(cfg)
    cgo = data["cgo"]

    assert len(cgo["months"]) == 12
    assert (cgo["months"][0]["label"], cgo["months"][-1]["label"]) == ("Nov 2025", "Oct 2026")  # Nov 2026 is null
    assert cgo["months"][0]["difference_text"] == "−1.0°"
    assert cgo["summary"].startswith("In the last 12 months: 10 warmer than normal, 1 colder, 1 near normal.")
    assert "coldest: Nov 2025 (−1.0°)" in cgo["summary"]


def test_export_fails_without_an_outlook_for_today(cfg):
    with pytest.raises(ValueError, match="no row for today"):
        export_months(cfg, datetime(2027, 1, 1, 12, 0, tzinfo=UTC))


def test_only_this_pages_sources_are_warned_about(cfg):
    results = [
        {
            "unique_id": "source.mriaka.raw.open_meteo_seasonal_ec46",
            "status": "warn",
            "max_loaded_at": "2026-12-02T06:17:00+00:00",
        },
        {
            "unique_id": "source.mriaka.raw.open_meteo_forecast",
            "status": "warn",
            "max_loaded_at": "2026-12-04T06:17:00+00:00",
        },
        {"unique_id": "source.mriaka.raw.cgo", "status": "runtime error"},
    ]
    Path(cfg["storage"]["freshness"]).write_text(json.dumps({"results": results}))
    _, data = export(cfg)

    assert data["warnings"] == [
        {"source": "Open-Meteo Seasonal EC46", "since": "2026-12-02T06:17:00Z"},
        {"source": "cgo", "since": None},  # no title in this test's SOURCES
    ]


def test_text_helpers():
    assert half_up(4.5) == 5 and half_up(-4.5) == -5 and half_up(2.49) == 2
    assert degrees(-4.6) == "−5°" and degrees(-0.4) == "0°" and degrees(1.26, 1, plus=True) == "+1.3°"
    assert degrees(-0.04, 1, plus=True) == "0.0°"
    assert difference_text(-0.44) == "near normal"
    assert difference_text(0.46) == "0.5° warmer than normal"  # shown as 0.5: not "near"
    assert difference_text(None) == "no data"
    assert week_label(date(2026, 12, 28), date(2027, 1, 3)) == "28 Dec – 3 Jan"
    assert rain_difference_text(0.4) == "as usual" and rain_difference_text(-12.7) == "13 mm less"


def outlook_days():
    rows = [
        (
            date(2026, 12, 4),
            3,
            "ecmwf_ec46,ncep_gefs05,gem_global_ensemble",
            -3.0,
            -9.0,
            1.0,
            4.0,
            -2.0,
            1.0,
            -1.0,
            0.0,
        ),
        (date(2026, 12, 5), 2, "ecmwf_ec46,gem_global_ensemble", -4.0, -10.0, 0.0, 5.0, -2.0, 1.0, -2.0, -1.0),
        (date(2026, 12, 6), 1, "ecmwf_ec46", -5.0, -12.0, -1.0, 6.0, -2.0, 1.0, -3.0, -2.0),
        (date(2026, 12, 7), 1, "ecmwf_ec46", -5.0, None, -1.0, 6.0, -2.0, 1.0, -3.0, -2.0),
    ]
    return pl.DataFrame(rows, schema=EXTENDED_SCHEMA, orient="row")


def test_model_spans_name_each_model_until_its_last_day():
    spans = model_spans(outlook_days())

    assert spans == [
        {"model": "EC46", "last": "2026-12-07"},
        {"model": "GEM", "last": "2026-12-05"},
        {"model": "GEFS", "last": "2026-12-04"},
    ]
    assert spans_text(spans) == "GEFS until 4 Dec, GEM until 5 Dec; then EC46 alone."
    assert spans_text(spans[:1]) == "EC46 only."


def test_outlook_chart_stacks_the_shade_from_the_coldest_to_the_warmest_run():
    option = outlook_chart(outlook_days())
    base, shade, high, low, normal_high, normal_low = option["series"]

    assert option["xAxis"]["data"] == ["4 Dec", "5 Dec", "6 Dec", "7 Dec"]
    assert base["data"] == [-9.0, -10.0, -12.0, None]
    assert [b + w for b, w in zip(base["data"][:3], shade["data"][:3], strict=True)] == [4.0, 5.0, 6.0]
    assert shade["data"][3] is None  # no coldest run: a gap, not a shade from 0
    assert base["stack"] == shade["stack"] and base["stackStrategy"] == shade["stackStrategy"] == "all"
    assert shade["markArea"]["data"] == [[{"name": "1 model", "xAxis": "6 Dec"}, {"xAxis": "7 Dec"}]]
    assert (high["name"], low["name"]) == ("High", "Low")
    assert normal_high["lineStyle"]["type"] == normal_low["lineStyle"]["type"] == "dashed"
    assert "{c2}" in option["tooltip"]["formatter"] and "{c0}" not in option["tooltip"]["formatter"]


def test_seasonal_chart_colours_and_labels_each_bar():
    months = pl.DataFrame(
        [(date(2026, 12, 1), 1.3, 4.5), (date(2027, 1, 1), -0.7, -2.3)],
        schema={"month_start": pl.Date, "temperature_anomaly_k": pl.Float64, "precipitation_anomaly_mm": pl.Float64},
        orient="row",
    )
    option = seasonal_chart(months)
    temperature, rain = option["series"]

    assert option["xAxis"][0]["data"] == ["Dec", "Jan"]
    assert [b["itemStyle"]["color"] for b in temperature["data"]] == [COLOURS["warm"], COLOURS["cold"]]
    assert [b["label"]["formatter"] for b in temperature["data"]] == ["+1.3°", "−0.7°"]
    assert [b["label"]["position"] for b in temperature["data"]] == ["top", "bottom"]
    assert [b["label"]["formatter"] for b in rain["data"]] == ["+5", "−2"]
    assert (rain["xAxisIndex"], rain["yAxisIndex"]) == (1, 1)
    assert "title" not in option  # the site's ECharts build has no title component


def test_months_page_renders_the_exported_data(cfg):
    export(cfg)
    data = read_data(Path(cfg["storage"]["site_root"]))
    page = next(p for p in PAGES if p.file == "months.html")
    html = render(page, site_context(load_config(CONFIG)), data)

    assert "Kyiv · Months" in html and "Fri 4 Dec · updated 14:03" in html
    assert html.count('data-chart="months-') == 3
    assert html.count('<script type="application/json" id="chart-months-') == 3
    assert "GEFS until 16 Dec, GEM until 19 Dec; then EC46 alone." in html  # the outlook chart's text
    assert html.count("<li class=") >= 3 and "down to 1 model" in html
    assert "called the <em>anomaly</em>" in html
    assert "Seasonal forecasts are uncertain" in html and "1.3° warmer" in html
    assert 'href="https://cgo-sreznevskyi.kyiv.ua/"' in html
