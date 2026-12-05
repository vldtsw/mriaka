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

# The site colours come from the design system (styles/design.css, its @theme block), so the charts follow a new
# palette with no change here. Series colours: warm = maximum / above normal, cold = minimum / below normal and
# precipitation, muted = the normal, accent = a highlight (today, the sun).
DESIGN_CSS = Path(__file__).parent / "styles" / "design.css"


def theme_colours(css: str) -> dict[str, str]:
    """`--color-<name>: #hex;` of the @theme block: {"card": "#1c2c50", "line-2": "#525b6c", ...}. Only the @theme
    block: the colour blocks (.surface-*) set some names again for their own inside."""
    theme = re.search(r"@theme\s*\{([^}]*)\}", css)
    if theme is None:
        raise ValueError("design.css has no @theme block")
    return dict(re.findall(r"--color-([\w-]+):\s*(#[0-9a-fA-F]{6})\s*;", theme.group(1)))


def design_value(css: str, name: str) -> str:
    """`--<name>: ...;` of design.css, e.g. "font-sans": the charts use the page's font and spacing."""
    found = re.search(rf"--{name}:\s*([^;]+);", css)
    if found is None:
        raise ValueError(f"design.css has no --{name}")
    return found.group(1).strip()


_DESIGN = DESIGN_CSS.read_text()
COLOURS = {name.replace("-", "_"): hex_colour for name, hex_colour in theme_colours(_DESIGN).items()}
FONT = design_value(_DESIGN, "font-sans")
# The y-axis labels start on the text line of every card, 16 px inside it (user, 2026-12-05). The chart card has
# 8 px padding (the `chart` macro), and the text of a label starts 3 px right of grid.left: containLabel puts the
# widest label there, whatever the labels are (measured 2026-12-05: grid.left 0, 8, 20 gave 3, 11, 23 px; the cause
# of the 3 px is not checked). So 16 - 8 - 3 = 5. scripts/screens.py checks the line on the drawn charts.
GRID_LEFT = 5
GRID_RIGHT = 8


def base_option(categories: list[str], **extra: Any) -> dict[str, Any]:
    """What every chart shares: the dark colours, a category x axis, a tooltip on tap, two-finger zoom.
    `extra` (series, yAxis, legend, ...) is added on top; a given key replaces the default."""
    option: dict[str, Any] = {
        # The start animation: 200 ms, not the ECharts default 1000 ms. It runs on every visit, also when ECharts
        # comes from the cache, and on a phone it was the longest wait before a complete chart (2026-12-04; 300 ms
        # until 2026-12-05, then a little faster at the user's request).
        "animationDuration": 200,
        "backgroundColor": "transparent",
        "textStyle": {"fontFamily": FONT, "color": COLOURS["sec"], "fontSize": 12},
        # top 0: containLabel already leaves room for the top y-axis label, so the label starts at the top of the
        # chart and the card's own padding is the gap above it (16 px on every side of a chart card, user 2026-12-05).
        # bottom 0: the 12 px between the x-axis labels and the text under the chart are design.css .chart-caption,
        # so a chart without that text ends 16 px above the card's bottom too.
        "grid": {"left": GRID_LEFT, "right": GRID_RIGHT, "top": 0, "bottom": 0, "containLabel": True},
        "tooltip": {
            "trigger": "axis",
            "confine": True,
            "backgroundColor": COLOURS["card"],
            "borderColor": COLOURS["line_2"],
            "textStyle": {"color": COLOURS["text"], "fontSize": 14},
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
