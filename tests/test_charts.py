import json

import pytest

from mriaka.charts import base_option, write_chart


def test_base_option_has_zoom_and_takes_extra_keys():
    option = base_option(["Fri 4", "Sat 5"], series=[{"type": "line", "data": [1, None]}])

    assert option["xAxis"]["data"] == ["Fri 4", "Sat 5"]
    assert option["dataZoom"][0]["type"] == "inside"
    assert option["series"][0]["data"] == [1, None]


def test_the_start_animation_is_short():
    # The ECharts default (1000 ms) runs on every visit and was the longest wait on a phone.
    assert base_option(["a"])["animationDuration"] == 300


def test_write_chart_writes_compact_json(tmp_path):
    path = write_chart(tmp_path, "test", base_option(["a"]))

    assert path == tmp_path / "data" / "charts" / "test.json"
    assert json.loads(path.read_text())["xAxis"]["data"] == ["a"]
    assert '": ' not in path.read_text()  # no spaces after the keys


def test_write_chart_refuses_a_template_that_charts_js_does_not_fill(tmp_path):
    # charts.js fills the templates itself (for the real minus sign), so only its placeholders may be used.
    option = base_option(["a"], yAxis={"axisLabel": {"formatter": "{value}°"}})
    option["tooltip"]["formatter"] = "{b}<br/>High {c2}° · {a0}"
    option["series"] = [{"label": {"formatter": "−1.2°"}}]
    write_chart(tmp_path, "ok", option)

    option["tooltip"]["formatter"] = "{b}: {d}%"
    with pytest.raises(ValueError, match=r"\['\{d\}'\]"):
        write_chart(tmp_path, "bad", option)
