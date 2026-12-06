"""Build the static site from the JSON files that export.py wrote.

    uv run python -m mriaka.build        (then scripts/tailwind.sh builds site/static/app.css)

Reads site/data/*.json (daily, now, ...) and the chart options site/data/charts/*.json; writes one HTML file per page
into site/ (each chart's option goes into its page), the service worker site/sw.js, and copies
src/mriaka/static/ (fonts, scripts, icons, the web app manifest) to site/static/. No data logic here: the pages show what the JSON says.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from mriaka.charts import COLOURS
from mriaka.config import attributed_providers, load_config
from mriaka.export_common import whole_degrees
from mriaka.ingest.storage import atomic_write
from mriaka.weather_codes import icon_name, weather

PACKAGE = Path(__file__).parent
TEMPLATES = PACKAGE / "templates"
STATIC = PACKAGE / "static"
STYLES = PACKAGE / "styles"


@dataclass(frozen=True)
class Page:
    file: str  # the output file in site/, e.g. "7-days.html"
    template: str
    tab: str | None  # the bottom-menu tab it belongs to (aria-current); None = not in the menu


# The bottom menu, in order: (tab, label, icon, file). Working names.
TABS = [
    ("now", "Now", "now", "index.html"),
    ("7-days", "7 days", "days", "7-days.html"),
    ("months", "Months", "months", "months.html"),
    ("history", "History", "history", "history.html"),
]

PAGES = [
    Page("index.html", "index.html.j2", "now"),
    Page("7-days.html", "7-days.html.j2", "7-days"),
    Page("months.html", "months.html.j2", "months"),
    Page("history.html", "history.html.j2", "history"),
    Page("sources.html", "sources.html.j2", None),
    Page("how-it-works.html", "how-it-works.html.j2", None),
]

# When the pipeline starts: the cron "17,37,57 * * * *" of the Cloudflare Worker (trigger/worker.js), that is the
# first run at minute RUN_MINUTE_UTC of every hour and then one every RUN_EVERY_MINUTES (60 must be a multiple of it).
# The service worker uses it to know until when a saved page is still the newest one.
RUN_MINUTE_UTC = 17
RUN_EVERY_MINUTES = 20

# How often each source is downloaded, as the How it works page says it (config.toml: schedule).
SCHEDULE_TEXT = {
    "every_run": f"every {RUN_EVERY_MINUTES} minutes",
    "hourly": "every hour",
    "daily": "every day",
    "monthly": "every month",
}


def environment() -> Environment:
    # StrictUndefined: a missing JSON field fails the build instead of printing an empty cell.
    env = Environment(
        loader=FileSystemLoader(TEMPLATES),
        autoescape=select_autoescape(["html", "j2"]),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["day_label"] = day_label
    env.filters["local_day"] = local_day
    env.filters["local_time"] = local_time
    env.filters["signed"] = signed
    env.filters["since"] = since
    env.filters["temperature_class"] = temperature_class
    env.filters["value_font"] = value_font
    env.filters["hour"] = hour
    env.filters["duration"] = duration
    env.filters["compass"] = compass
    env.filters["pressure_trend"] = pressure_trend
    env.filters["pressure_text"] = pressure_text
    env.filters["uv_text"] = uv_text
    env.filters["precipitation_text"] = precipitation_text
    env.filters["wet_hour_text"] = wet_hour_text
    env.filters["compared_with_today"] = compared_with_today
    env.filters["weather_label"] = lambda code: weather(code).label
    env.filters["weather_icon"] = icon_name
    env.globals["sun_state"] = sun_state
    env.globals["sky_state"] = sky_state
    env.globals["anomaly_step"] = anomaly_step
    env.globals["moon_state"] = moon_state
    env.globals["sky_lines"] = sky_lines
    env.globals["moon_countdown_max_min"] = MOON_COUNTDOWN_MAX_MIN
    env.globals["moon_phase_path"] = moon_phase_path
    env.globals["arc_path"] = arc_path
    env.globals["arc"] = {"cx": ARC_CENTRE[0], "cy": ARC_CENTRE[1], "rx": ARC_RX, "ry": ARC_RY}
    env.globals["moon_glow_opacity"] = moon_glow_opacity
    env.globals["night_stars"] = NIGHT_STARS
    env.globals["night_sparkles"] = [(x, y, sparkle_path(size), twinkles) for x, y, size, twinkles in NIGHT_SPARKLES]
    env.globals["moon_seas"] = [
        (round(x * MOON_R, 2), round(y * MOON_R, 2), round(r * MOON_R, 2)) for x, y, r in MOON_SEAS
    ]
    # `tojson` writes a chart option into its page (the `chart` macro): compact, and "−" as one character, not \u2212.
    env.policies["json.dumps_kwargs"] = {"sort_keys": False, "separators": (",", ":"), "ensure_ascii": False}
    return env


def day_label(iso_date: str, today: str, short: bool = False) -> str:
    """'Today', 'Tomorrow', then 'Mon 7 Dec'. Short (a row of the 7 days page): 'Today', then 'Sat 5'."""
    day, first = date.fromisoformat(iso_date), date.fromisoformat(today)
    offset = (day - first).days
    if offset == 0:
        return "Today"
    if short:
        return f"{day:%a} {day.day}"
    if offset == 1:
        return "Tomorrow"
    return f"{day:%a} {day.day} {day:%b}"


def local_day(iso_utc: str, timezone: str) -> str:
    """'2026-12-04T09:17:03Z' -> 'Fri 4 Dec' (the Kyiv date)."""
    moment = datetime.fromisoformat(iso_utc).astimezone(ZoneInfo(timezone))
    return f"{moment:%a} {moment.day} {moment:%b}"


def local_time(iso_utc: str, timezone: str) -> str:
    """'2026-12-04T09:17:03Z' -> '11:17' (Kyiv)."""
    return datetime.fromisoformat(iso_utc).astimezone(ZoneInfo(timezone)).strftime("%H:%M")


def since(iso_utc: str, timezone: str, today: str) -> str:
    """The Kyiv time of a past moment: '11:17' today, '3 Dec 11:17' on an earlier day."""
    moment = datetime.fromisoformat(iso_utc).astimezone(ZoneInfo(timezone))
    if moment.date() == date.fromisoformat(today):
        return f"{moment:%H:%M}"
    return f"{moment.day} {moment:%b %H:%M}"


def signed(value: float) -> str:
    """Temperatures with a real minus sign, and no '-0'."""
    return whole_degrees(value)


FROST_BELOW_C = 0.0
HEAT_FROM_C = 25.0


def temperature_class(value: float) -> str:
    """The text colour of a temperature: frost blue, heat orange, the rest plain.

    The colour is never the only signal (the number is always there), so colour-blind readers lose nothing.
    Tailwind finds these class names in this file (styles/app.css: @source "../build.py").
    """
    if round(value) < FROST_BELOW_C:  # the shown (rounded) value decides, so "−0" never looks like frost
        return "text-cold"
    if value >= HEAT_FROM_C:
        return "text-warm"
    return "text-text"


def value_font(text: str) -> str:
    """The font class of a cell of values: "num" (the number font) for "+1.3°" or "8 mm", none for words ("as usual",
    "no data"), which stay in the text font (the roles of the text, styles/design.css)."""
    return "num" if any(ch.isdigit() for ch in text) else ""


# The colour of the weather block of Now: today's mean temperature ((min + max) / 2) against the 1991-2020 normal of the
# date, in 5 steps cut at the 10/30/70/90 % points of that difference on the same dates of 30 years (mart_normals). A
# usual day is sand, colder days blue, warmer days gold to coral (the design canvas, round N, scale B; user,
# 2026-12-05). The classes are in styles/design.css; Tailwind finds the names in this file.
ANOMALY_STEPS = ("step-much-colder", "step-colder", "step-usual", "step-warmer", "step-much-warmer")


def anomaly_step(today: dict[str, Any], normal: dict[str, float] | None) -> dict[str, Any] | None:
    """The step of today against the normal: its class, its number (0-4, the dots of the pill) and the text
    "3° colder than usual for 5 Dec" / "As usual for 5 Dec". None without a normal or a temperature for today: the
    block then keeps its plain colours and shows no pill."""
    low, high = today.get("temperature_min_c"), today.get("temperature_max_c")
    if normal is None or low is None or high is None:
        return None
    anomaly = (low + high) / 2 - normal["temperature_mean_c"]
    cuts = [normal[f"mean_anomaly_p{p}_c"] for p in (10, 30, 70, 90)]
    index = sum(anomaly > cut for cut in cuts)  # a value on a cut belongs to the step below it
    day = date.fromisoformat(today["date"])
    degrees = round(anomaly)
    words = "As usual" if degrees == 0 else f"{abs(degrees)}° {'warmer' if degrees > 0 else 'colder'} than usual"
    return {"class": ANOMALY_STEPS[index], "index": index, "text": f"{words} for {day.day} {day:%b}"}


def hour(iso_utc: str, timezone: str) -> str:
    """'2026-12-04T14:00:00Z' -> '16' (the Kyiv hour)."""
    return datetime.fromisoformat(iso_utc).astimezone(ZoneInfo(timezone)).strftime("%H")


def duration(minutes: float) -> str:
    """495 -> '8 h 15 min'; 45 -> '45 min'."""
    h, m = divmod(int(minutes), 60)
    return f"{h} h {m} min" if h else f"{m} min"


COMPASS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


def compass(degrees: float) -> str:
    """Where the wind comes FROM, as one of 8 points: 319° -> 'NW'."""
    return COMPASS[round(degrees / 45) % 8]


# The pressure tendency over 3 hours. Our rule: a change below 1 hPa is "steady" (not checked against a standard).
PRESSURE_STEADY_HPA = 1.0


def pressure_trend(change_3h_hpa: float | None) -> str:
    if change_3h_hpa is None or abs(change_3h_hpa) < PRESSURE_STEADY_HPA:
        return "steady"
    return "rising" if change_3h_hpa > 0 else "falling"


# 1 mm Hg = 133.322 Pa, so 1 hPa = 100 / 133.322 mm Hg. The data stays in hPa (the unit of the sources); only the page
# shows millimetres of mercury (user, 2026-12-06).
MMHG_PER_HPA = 100 / 133.322


def pressure_text(pressure_hpa: float | None) -> str:
    """'771 mm Hg' for 1028 hPa; '–' when there is no value."""
    if pressure_hpa is None:
        return "–"
    return f"{pressure_hpa * MMHG_PER_HPA:.0f} mm Hg"


# The WHO UV index scale (Global Solar UV Index: A Practical Guide, 2002): the upper whole value of each level.
UV_LEVELS = ((2, "Low"), (5, "Moderate"), (7, "High"), (10, "Very high"))


def uv_text(uv_index: float | None) -> str:
    """'1 · Low', '6 · High', '11 · Extreme'; '–' when there is no value. The index is a whole number, as the
    WHO reports it, and the level is the level of that whole number. A half goes up (2.5 -> 3 · Moderate), not to
    the even number as in Python's round(), so the level is never too low."""
    if uv_index is None:
        return "–"
    shown = int(uv_index + 0.5)  # the index is never negative
    level = next((name for top, name in UV_LEVELS if shown <= top), "Extreme")
    return f"{shown} · {level}"


def precipitation_text(code: int | None, mm: float | None) -> str:
    """'snow about 3 mm', 'rain about 0.4 mm' or 'dry' (the Tomorrow card)."""
    if not mm:
        return "dry"
    kind = weather(code).kind or "rain or snow"
    return f"{kind} about {mm:.0f} mm" if mm >= 1 else f"{kind} about {mm:.1f} mm"


def compared_with_today(tomorrow_max_c: float | None, today_max_c: float | None) -> str:
    """'4° colder than today', '2° warmer than today' or 'same as today' (the Tomorrow card), by the day's highest
    temperature. It compares the values as the page shows them (whole degrees), so the text agrees with the numbers
    next to it: today 0.4 ("0°") and tomorrow −4.3 ("−4°") are 4° apart, not 4.7°. "" when one is missing."""
    if tomorrow_max_c is None or today_max_c is None:
        return ""
    shown = [int(whole_degrees(v).replace("−", "-")) for v in (tomorrow_max_c, today_max_c)]
    difference = shown[0] - shown[1]
    if difference == 0:
        return "same as today"
    return f"{abs(difference)}° {'warmer' if difference > 0 else 'colder'} than today"


def wet_hour_text(next_wet_hour: dict[str, Any] | None, timezone: str, now_code: int | None = None) -> str:
    """'snow from 18:00', 'snow now', 'light snow on and off' or 'no rain or snow ahead' (the line under the
    temperature). Not "until midnight": a page built just after midnight would mean the next one, 24 hours away.

    "" when it only repeats the weather now (`now_code`, the line above it): "Light snow" now and "snow now" or "light
    snow on and off" (user, 2026-12-05). A change says something new and stays: "snow from 18:00", another kind."""
    if next_wet_hour is None:
        return "no rain or snow ahead"
    kind = weather(next_wet_hour["weather_code"]).kind or "rain or snow"
    repeats = (next_wet_hour.get("on_and_off") or next_wet_hour["now"]) and weather(now_code).kind == kind
    if now_code is not None and repeats:
        return ""
    if next_wet_hour.get("on_and_off"):
        return f"light {kind} on and off"
    if next_wet_hour["now"]:
        return f"{kind} now"
    return f"{kind} from {local_time(next_wet_hour['time'], timezone)}"


# The small sun arc on the Now page (templates/index.html.j2): an ellipse from (6, 36) over the top to (90, 36). The only
# place of these numbers: the page draws the arc with arc_path() and writes them in `data-arc` for static/now.js.
ARC_CENTRE, ARC_RX, ARC_RY = (48.0, 36.0), 42.0, 32.0


def arc_path(x: float, y: float) -> str:
    """The SVG path along the arc from its left end (rise) to (x, y). static/now.js builds the same string."""
    return f"M{ARC_CENTRE[0] - ARC_RX:g} {ARC_CENTRE[1]:g} A {ARC_RX:g} {ARC_RY:g} 0 0 1 {x:g} {y:g}"


def sun_state(sun: dict[str, Any], at_iso: str) -> dict[str, Any]:
    """Where the sun is at a moment: the share of the daylight that has passed (None at night), the point of the
    sun on the arc, how close it is to midday (`noon`: 0 at sunrise and sunset, 1 at midday; it sets the colour of
    the sky under the arc, pink-orange low and gold high), the text "Sunset in 1 h 35 min" / "Sunrise in 9 h 20 min"
    and the time of that event (`event_time`). The page shows it for the build time; static/now.js computes it again when the page is opened."""
    at = datetime.fromisoformat(at_iso)
    sunrise, sunset = datetime.fromisoformat(sun["sunrise"]), datetime.fromisoformat(sun["sunset"])
    if at < sunrise:
        fraction, event, text = None, sunrise, "Sunrise"
    elif at < sunset:
        fraction, event, text = (at - sunrise) / (sunset - sunrise), sunset, "Sunset"
    else:
        fraction, event, text = None, datetime.fromisoformat(sun["next_sunrise"]), "Sunrise"
    x, y = arc_point(fraction) if fraction is not None else (None, None)
    noon = round(1 - abs(fraction - 0.5) * 2, 3) if fraction is not None else None
    text = f"{text} in {duration((event - at).total_seconds() // 60)}"
    return {"fraction": fraction, "x": x, "y": y, "noon": noon, "text": text, "event_time": event}


def sky_state(marks: list[dict[str, Any]], at_iso: str) -> dict[str, Any] | None:
    """The background of the sun card at a moment, from the marks of sun.sky_marks: day or night (the flag of the last
    mark at or before the moment) and the numbers between the two marks around it, linearly (`day_pos`, `night_pos`
    on the strips, the night's `glow`). Before the first mark the first one holds, after the last one the last.
    static/now.js has the same rule. None without marks (an old now.json): the card keeps its plain colour."""
    if not marks:
        return None
    at = datetime.fromisoformat(at_iso)
    times = [datetime.fromisoformat(m["time"]) for m in marks]
    after = next((i for i, t in enumerate(times) if t > at), len(marks))
    if after in (0, len(marks)):
        mark = marks[min(after, len(marks) - 1)]
        return {key: mark[key] for key in ("night", "day_pos", "night_pos", "glow")}
    a, b, share = marks[after - 1], marks[after], (at - times[after - 1]) / (times[after] - times[after - 1])
    numbers = {key: round(a[key] + (b[key] - a[key]) * share, 4) for key in ("day_pos", "night_pos", "glow")}
    return {"night": a["night"], **numbers}


def arc_point(fraction: float) -> tuple[float, float]:
    """The point on the arc after `fraction` of the way from the left end (rise) to the right end (set)."""
    angle = math.pi * fraction
    return round(ARC_CENTRE[0] - ARC_RX * math.cos(angle), 1), round(ARC_CENTRE[1] - ARC_RY * math.sin(angle), 1)


# The moon on the arc at night: a disc of this radius, its lit part drawn by moon_phase_path().
MOON_R = 7.0
# The dark "seas" (maria) on the lit part of the moon: (x, y, radius) as shares of MOON_R. Not a map of the real
# seas: five soft spots, enough to read as the moon at 14 px (the design canvas, round L2, variant M8).
MOON_SEAS = ((-0.32, -0.28, 0.30), (0.22, -0.12, 0.24), (0.04, 0.36, 0.20), (-0.38, 0.28, 0.14), (0.42, 0.34, 0.09))


# The stars over the sun card at night (the design canvas, round L3, variant T3; user, 2026-12-05): dark on the day
# strip after sunset, light on the night strip (design.css .sky-day, .sky-night). Positions are shares of the card (%), so they stay in place on any phone width (none on the text); the moon moves over
# them. Dots: (x %, y %, radius px, opacity). Sparkles (four-point stars): (x %, y %, size px, twinkles).
NIGHT_STARS = (
    (24.0, 90.0, 0.7, 0.5), (91.5, 46.9, 1.0, 0.65), (19.2, 51.1, 0.7, 0.5), (72.0, 96.0, 0.7, 0.5),
    (10.3, 32.2, 1.4, 0.9), (10.0, 78.1, 1.4, 0.9), (68.9, 8.5, 1.0, 0.65), (97.1, 92.1, 1.0, 0.65),
    (16.5, 6.0, 0.7, 0.5), (52.8, 10.1, 0.7, 0.5), (4.1, 46.7, 0.7, 0.5), (40.0, 95.0, 0.7, 0.5),
)  # fmt: skip
NIGHT_SPARKLES = ((29.0, 15.0, 3.6, True), (83.8, 78.1, 3.0, True), (62.0, 12.5, 2.2, False))


def sparkle_path(size: float) -> str:
    """A four-point star around (0, 0): four curved points of length `size`."""
    s = f"{size:g}"
    return f"M0 -{s}Q0 0 {s} 0Q0 0 0 {s}Q0 0 -{s} 0Q0 0 0 -{s}Z"


def moon_glow_opacity(lit_pct: int) -> float:
    """How strong the glow around the moon is: faint for a thin crescent, strongest for a full moon."""
    return round(0.15 + 0.6 * lit_pct / 100, 2)


def moon_state(moon: dict[str, Any], at_iso: str, timezone: str) -> dict[str, Any]:
    """Where the moon is at a moment (the page draws it at night, when the sun is down): on the arc between its
    rise and its set, the same way as the sun by day; while it is below the horizon the page does not draw it.
    The text is shown day and night.
    The text in two parts, so the page can put the lit share under the day length: the event ("Moonset in 2 h 10 min",
    "Moonrise at 04:00", or "" when the moon does not rise again; moon_when), its time (`event_time`, None without
    one) and the lit share ("12 % lit").
    static/now.js has the same rule."""
    at = datetime.fromisoformat(at_iso)
    events = [(datetime.fromisoformat(e["time"]), e["kind"]) for e in moon["events"]]
    last = next(((t, kind) for t, kind in reversed(events) if t <= at), None)
    following = [(t, kind) for t, kind in events if t > at]
    lit = f"{moon['lit_pct']} % lit"
    if last and last[1] == "rise" and following and following[0][1] == "set":
        rise, moonset = last[0], following[0][0]
        x, y = arc_point((at - rise) / (moonset - rise))
        event = f"Moonset {moon_when(moonset, at, timezone)}"
        return {"up": True, "x": x, "y": y, "event": event, "event_time": moonset, "lit": lit}
    rise = next((t for t, kind in following if kind == "rise"), None)
    event = f"Moonrise {moon_when(rise, at, timezone)}" if rise else ""
    return {
        "up": False,
        "x": ARC_CENTRE[0] - ARC_RX,
        "y": ARC_CENTRE[1],
        "event": event,
        "event_time": rise,
        "lit": lit,
    }


# A moon event at most this far away is a countdown ("Moonset in 2 h 10 min"), a later one its clock time
# ("Moonrise at 06:28"): "in 14 h 17 min" is hard to read (user, 2026-12-06). The sun's events are always a countdown.
MOON_COUNTDOWN_MAX_MIN = 180


def moon_when(event_time: datetime, at: datetime, timezone: str) -> str:
    """'in 2 h 10 min' up to MOON_COUNTDOWN_MAX_MIN ahead, else 'at 06:28' (Kyiv)."""
    seconds = (event_time - at).total_seconds()
    if seconds <= MOON_COUNTDOWN_MAX_MIN * 60:
        return f"in {duration(seconds // 60)}"
    return f"at {local_time(event_time.isoformat(), timezone)}"


def sky_lines(now_sun: dict[str, Any], sun: dict[str, Any], moon: dict[str, Any], timezone: str) -> dict[str, Any]:
    """The text of the sun card (user, 2026-12-06): the big line (`head`) is the state of the sky at the moment, the
    small lines carry the rest. `now_sun` is now.json's sun; `sun` and `moon` are sun_state and moon_state at the
    same moment.
    - By day: "Sunset in 3 h 54 min"; under it the day ("07:43 – 15:54", its length) and the moon's event.
    - At night, when the moon is up or rises before the sun: the moon's event ("Moonset in 2 h 10 min",
      "Moonrise at 06:28"); under it "Sunrise at 07:44" with the coming day's length, and the moon's lit share.
    - At night otherwise: "Sunrise in 9 h 20 min"; under it its clock time, and the moon's event.
    Before, the big line was always today's "07:43 – 15:54", also after the sunset (the user: what is it?).
    Returns `head`, `sun` (the sun line), `day_min` (the day length on it), `moon` and `lit` (the moon line; "" for
    an empty cell). static/now.js has the same rule."""
    sunrise, sunset = now_sun["sunrise"], now_sun["sunset"]
    if sun["fraction"] is not None:
        return {
            "head": sun["text"],
            "sun": f"{local_time(sunrise, timezone)} – {local_time(sunset, timezone)}",
            "day_min": now_sun["day_length_min"],
            "moon": moon["event"],
            "lit": moon["lit"],
        }
    # Before the sunrise the coming day is today, after the sunset it is tomorrow.
    before_sunrise = sun["event_time"] == datetime.fromisoformat(sunrise)
    night = {
        "sun": f"Sunrise at {local_time(sun['event_time'].isoformat(), timezone)}",
        "day_min": now_sun["day_length_min"] if before_sunrise else now_sun["next_day_length_min"],
    }
    if moon["up"] or (moon["event_time"] is not None and moon["event_time"] < sun["event_time"]):
        return {"head": moon["event"], **night, "moon": moon["lit"], "lit": ""}
    return {"head": sun["text"], **night, "moon": moon["event"], "lit": moon["lit"]}


def moon_phase_path(lit_pct: int, waxing: bool, r: float = MOON_R) -> str:
    """The lit part of the moon as an SVG path around (0, 0): the half disc on the lit side (the right side while the
    moon waxes, as seen from the northern hemisphere), closed by the terminator, a half ellipse of radius
    r·|1 − 2·lit|. A crescent's terminator bulges toward the lit side, a gibbous moon's away from it."""
    term = round(r * abs(1 - 2 * lit_pct / 100), 2)
    crescent = lit_pct < 50
    limb_sweep = 1 if waxing else 0  # from the top to the bottom: clockwise passes the right side
    term_sweep = (0 if waxing else 1) if crescent else limb_sweep
    return f"M0 {-r:g}A{r:g} {r:g} 0 0 {limb_sweep} 0 {r:g}A{term:g} {r:g} 0 0 {term_sweep} 0 {-r:g}Z"


def site_context(cfg: dict[str, Any]) -> dict[str, Any]:
    """What every page shares: the city, the menu, the credits for every provider whose data is shown, the
    enabled sources (the How it works page), and the page colour for the browser bar (from design.css)."""
    providers = cfg["providers"]
    return {
        "location": cfg["location"]["name"],
        "theme_colour": COLOURS["bg"],
        "tabs": [{"page": tab, "label": label, "icon": icon, "href": href} for tab, label, icon, href in TABS],
        "attribution": [
            {
                "name": providers[p]["name"],
                "home": providers[p]["home"],
                "licence": providers[p]["licence"],
                "licence_url": providers[p].get("licence_url", ""),
                "credit": providers[p]["credit"],
            }
            for p in attributed_providers(cfg)
        ],
        "sources": [
            {"title": src["title"], "schedule": SCHEDULE_TEXT[src["schedule"]]}
            for src in cfg["sources"].values()
            if src.get("enabled", True)
        ],
    }


def render(page: Page, site: dict[str, Any], data: dict[str, Any]) -> str:
    """`data` = the JSON files of site/data by name: data["daily"], data["now"], and data["charts"][<chart name>]."""
    template = environment().get_template(page.template)
    return template.render(site=site, page=page.tab, **data)


def copy_static(site_root: Path) -> None:
    """Fonts and scripts, as they are. site/static/app.css is written by scripts/tailwind.sh, not copied."""
    shutil.copytree(STATIC, site_root / "static", dirs_exist_ok=True)


# The service worker (templates/sw.js.j2 -> site/sw.js). It sits at the site root, because a service worker controls
# only its own folder and the folders under it.
SERVICE_WORKER = "sw.js"
# What every page needs, cached when the service worker is installed (with every page): the whole site then opens
# offline after one visit. ECharts too (about 200 KB gzip, user 2026-12-06: faster charts): the worker installs
# after the page has loaded, so the first page does not wait for it.
PRECACHE_STATIC = [
    "static/app.css",
    "static/fonts/space-grotesk-latin.woff2",
    "static/charts.js",
    "static/vendor/echarts.min.js",
    "static/now.js",
    "static/pwa.js",
    "static/manifest.webmanifest",
    "static/favicon-lavra.svg",
    "static/icons/icon-lavra.svg",
    "static/icons/icon-lavra-192.png",
]


def code_version(roots: tuple[Path, ...] = (STATIC, TEMPLATES, STYLES, PACKAGE / "build.py")) -> str:
    """A short hash of the code that makes site/static/ (app.css comes from the templates and build.py too).

    It names the service worker cache. It changes only when this code changes, not on every build, so the
    phones of the readers download the static files again only when they really changed.
    """
    digest = hashlib.sha256()
    for root in roots:
        files = sorted(p for p in root.rglob("*") if p.is_file()) if root.is_dir() else [root]
        for path in files:
            digest.update(path.relative_to(root.parent).as_posix().encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def render_service_worker(version: str) -> str:
    # "./" too: the browser asks for the folder (…/mriaka/), not for index.html.
    pages = ["./", *(page.file for page in PAGES)]
    return (
        environment()
        .get_template(f"{SERVICE_WORKER}.j2")
        .render(
            cache_name=f"mriaka-{version}",
            precache=pages + PRECACHE_STATIC,
            run_minute=RUN_MINUTE_UTC,
            run_every_minutes=RUN_EVERY_MINUTES,
        )
    )


def read_data(site_root: Path) -> dict[str, Any]:
    """What the export wrote, for `render`: site/data/<name>.json as data[<name>], and every chart option
    site/data/charts/<name>.json as data["charts"][<name>]."""

    def read(folder: Path) -> dict[str, Any]:
        return {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in sorted(folder.glob("*.json"))}

    return read(site_root / "data") | {"charts": read(site_root / "data" / "charts")}


def text_writer(text: str) -> Callable[[Path], object]:
    """For atomic_write: write `text` as UTF-8 to its temporary file."""
    return lambda tmp: tmp.write_text(text, "utf-8")


def build_site(cfg: dict[str, Any]) -> list[Path]:
    site_root = Path(cfg["storage"]["site_root"])
    data = read_data(site_root)
    site = site_context(cfg)
    written = []
    for page in PAGES:
        written.append(atomic_write(site_root / page.file, text_writer(render(page, site, data))))
    written.append(atomic_write(site_root / SERVICE_WORKER, text_writer(render_service_worker(code_version()))))
    copy_static(site_root)
    return written


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m mriaka.build", description=__doc__.split("\n")[0])
    parser.parse_args(argv)
    for path in build_site(load_config()):
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
