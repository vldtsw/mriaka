"""ECharts chart options as Python dicts: all chart logic stays in Python, the browser only draws.

export code builds an option with `base_option()` + its series and writes it with `write_chart()` to
site/data/charts/<name>.json. build.py puts that JSON into the page with the `chart` macro (templates/_macros.html.j2):
static/charts.js loads ECharts (static/vendor/echarts.min.js) once, when the first chart scrolls into view,
reads the JSON from the page and calls setOption.

Rules for the options (they travel as JSON, so there are no JavaScript functions in them):
- the x axis is a "category" axis with labels made in Python ("Fri 4", "Dec"): the browser does no time-zone work;
- labels and tooltips use ECharts string templates, such as "{value}°". static/charts.js fills them itself, to write a
  real minus sign "−" (ECharts writes "-"), so a template may use only {value} (an axis) and {a} / {b} / {c} with an
  optional series number (a tooltip or a label); `write_chart` refuses any other placeholder;
- `null` is a gap in a line (a day without data), not zero.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from mriaka.ingest.storage import atomic_write

# The site colours (styles/app.css @theme). Series colours: warm = maximum / above normal, cold = minimum / below
# normal and precipitation, muted = the normal, accent = a highlight (today, the sun).
COLOURS = {
    "bg": "#101418",
    "card": "#181e24",
    "line": "#26303a",
    "line_2": "#36424f",
    "text": "#eef2f5",
    "sec": "#c8d0d8",
    "muted": "#9aa6b2",
    "accent": "#ffb547",
    "cold": "#8fc3f7",
    "warm": "#ff9f43",
}

FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif"


def base_option(categories: list[str], **extra: Any) -> dict[str, Any]:
    """What every chart shares: the dark colours, a category x axis, a tooltip on tap, two-finger zoom.
    `extra` (series, yAxis, legend, ...) is added on top; a given key replaces the default."""
    option: dict[str, Any] = {
        # The start animation: 300 ms, not the ECharts default 1000 ms. It runs on every visit, also when ECharts
        # comes from the cache, and on a phone it was the longest wait before a complete chart (2026-12-04).
        "animationDuration": 300,
        "backgroundColor": "transparent",
        "textStyle": {"fontFamily": FONT, "color": COLOURS["sec"], "fontSize": 12},
        "grid": {"left": 8, "right": 8, "top": 24, "bottom": 8, "containLabel": True},
        "tooltip": {
            "trigger": "axis",
            "confine": True,
            "backgroundColor": COLOURS["card"],
            "borderColor": COLOURS["line_2"],
            "textStyle": {"color": COLOURS["text"], "fontSize": 13},
        },
        # Pinch to zoom, drag to move (type "inside": no slider takes screen space on a phone).
        "dataZoom": [{"type": "inside", "zoomOnMouseWheel": False, "moveOnMouseMove": True}],
        "xAxis": {
            "type": "category",
            "data": categories,
            "axisLine": {"lineStyle": {"color": COLOURS["line_2"]}},
            "axisTick": {"show": False},
            "axisLabel": {"color": COLOURS["muted"]},
        },
        "yAxis": {
            "type": "value",
            "scale": True,
            "splitLine": {"lineStyle": {"color": COLOURS["line"]}},
            "axisLabel": {"color": COLOURS["muted"]},
        },
        "series": [],
    }
    option.update(extra)
    return option


# A placeholder that static/charts.js fills; ECharts has more ({d}, {@name}, ...), which charts.js leaves as text.
PLACEHOLDER = re.compile(r"\{[^{}]*\}")
FILLED = re.compile(r"\{(value|[abc]\d*)\}")


def unfilled_placeholders(node: Any) -> list[str]:
    """The placeholders of every "formatter" template in an option that static/charts.js would not fill."""
    if isinstance(node, list):
        return [p for item in node for p in unfilled_placeholders(item)]
    if not isinstance(node, dict):
        return []
    found = []
    for key, value in node.items():
        if key == "formatter" and isinstance(value, str):
            found += [p for p in PLACEHOLDER.findall(value) if not FILLED.fullmatch(p)]
        else:
            found += unfilled_placeholders(value)
    return found


def write_chart(site_root: Path | str, name: str, option: dict[str, Any]) -> Path:
    """site/data/charts/<name>.json; compact, because build.py puts it into the page that the phone downloads."""
    if unfilled := unfilled_placeholders(option):
        raise ValueError(f"chart {name}: static/charts.js does not fill {unfilled}")
    path = Path(site_root) / "data" / "charts" / f"{name}.json"
    text = json.dumps(option, ensure_ascii=False, separators=(",", ":"))
    return atomic_write(path, lambda tmp: tmp.write_text(text, encoding="utf-8"))
