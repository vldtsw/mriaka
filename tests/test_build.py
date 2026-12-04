import json

import pytest
from jinja2 import UndefinedError

from mriaka.build import build_site, day_label, local_time, render, signed

DAILY = {
    "location": "Kyiv",
    "timezone": "Europe/Kyiv",
    "updated_at": "2026-12-04T09:17:03Z",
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


def test_local_time_is_kyiv_time():
    assert local_time("2026-12-04T09:17:03Z", "Europe/Kyiv") == "11:17"  # UTC+2 in winter
    assert local_time("2026-07-04T09:17:03Z", "Europe/Kyiv") == "12:17"  # UTC+3 in summer


def test_day_label():
    assert day_label("2026-12-04", "2026-12-04") == "Today"
    assert day_label("2026-12-05", "2026-12-04") == "Tomorrow"
    assert day_label("2026-12-07", "2026-12-04") == "Mon 7 Dec"


def test_signed_uses_a_real_minus_and_no_minus_zero():
    assert signed(-4.6) == "−5"
    assert signed(-0.4) == "0"
    assert signed(3.5) == "4"


def test_page_has_one_row_per_day_and_the_update_time():
    html = render(DAILY)

    assert html.count('<tr>\n        <th scope="row">') == 8
    assert "Updated 11:17" in html
    assert ">Today<" in html and ">Tomorrow<" in html


def test_page_links_open_meteo_next_to_the_table_and_in_the_footer():
    html = render(DAILY)
    table_end, footer = html.index("</table>"), html.index("<footer>")

    # The Open-Meteo licence wants a link next to the data, not only in the footer.
    assert '<a href="https://open-meteo.com/">' in html[table_end:footer]
    assert "creativecommons.org/licenses/by/4.0" in html[footer:]


def test_a_missing_field_fails_the_build():
    broken = {**DAILY, "days": [{k: v for k, v in DAILY["days"][0].items() if k != "sources"}]}
    with pytest.raises(UndefinedError):
        render(broken)


def test_build_site_writes_index_html(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "daily.json").write_text(json.dumps(DAILY))

    path = build_site({"storage": {"site_root": str(tmp_path)}})

    assert path == tmp_path / "index.html"
    assert "<!DOCTYPE html>" in path.read_text()
