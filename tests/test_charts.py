import json

from mriaka.charts import base_option, write_chart


def test_base_option_has_zoom_and_takes_extra_keys():
    option = base_option(["Fri 4", "Sat 5"], series=[{"type": "line", "data": [1, None]}])

    assert option["xAxis"]["data"] == ["Fri 4", "Sat 5"]
    assert option["dataZoom"][0]["type"] == "inside"
    assert option["series"][0]["data"] == [1, None]


def test_write_chart_writes_compact_json(tmp_path):
    path = write_chart(tmp_path, "test", base_option(["a"]))

    assert path == tmp_path / "data" / "charts" / "test.json"
    assert json.loads(path.read_text())["xAxis"]["data"] == ["a"]
    assert '": ' not in path.read_text()  # no spaces after the keys
