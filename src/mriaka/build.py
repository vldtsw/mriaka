"""Build the static site from the JSON files that export.py wrote.

    uv run python -m mriaka.build        (then scripts/tailwind.sh builds site/static/app.css)
    uv run python -m mriaka.build --measure    (after the CSS: the measured numbers of How it works)

Reads site/data/*.json (daily, now, ...) and the chart options site/data/charts/*.json; writes one HTML file per page
into site/ (each chart's option goes into its page), the service worker site/sw.js, and copies
src/mriaka/static/ (fonts, scripts, icons, the web app manifest) to site/static/. No data logic here: the pages show what the JSON says.
"""

from __future__ import annotations

import argparse
import functools
import gzip
import hashlib
import itertools
import json
import math
import os
import random
import re
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from mriaka.charts import COLOURS
from mriaka.config import attributed_providers, load_config
from mriaka.export_common import dbt_var, whole_degrees
from mriaka.ingest.storage import atomic_write
from mriaka.weather_codes import NIGHT_FORMS, icon_name, weather, word_beyond_icon

PACKAGE = Path(__file__).parent
TEMPLATES = PACKAGE / "templates"
STATIC = PACKAGE / "static"
STYLES = PACKAGE / "styles"


@dataclass(frozen=True)
class Page:
    file: str  # the output file in site/, e.g. "months.html"
    template: str
    tab: str | None  # the bottom-menu tab it belongs to (aria-current); None = not in the menu


# The bottom menu, in order: (tab, label, icon, file). Working names.
TABS = [
    ("now", "Now", "now", "index.html"),
    ("months", "Months", "months", "months.html"),
    ("history", "History", "history", "history.html"),
]

PAGES = [
    Page("index.html", "index.html.j2", "now"),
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

# The numbers on How it works that the run measures, each in an element with data-measure="<key>" (the template shows
# "…" until then). `build` is filled when the pages are made (build_site); `run`, `css` and `size` after the CSS
# (`python -m mriaka.build --measure`, the last step of the pipeline), because the CSS exists only then.
HOW_IT_WORKS = "how-it-works.html"
MEASURED = re.compile(r'(data-measure="(?P<key>[a-z]+)"[^>]*>)[^<]*')
# The dbt layers that How it works counts: one folder each (staging, normalized, consensus, marts).
DBT_MODELS = Path("dbt/models")


@functools.cache
def environment() -> Environment:
    """One environment for every page and the service worker: it keeps the compiled templates, so base.html.j2 and
    the macro files are compiled once, not once per page (2026-12-15: 43 compiles took 1.24 s of the 1.31 s build).
    A template changed on disk is still read again (Jinja's `auto_reload` checks the file's time)."""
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
    env.filters["duration"] = duration
    env.filters["compass"] = compass
    env.filters["pressure_text"] = pressure_text
    env.filters["uv_text"] = uv_text
    env.filters["air_text"] = air_text
    env.filters["precipitation_badge"] = precipitation_badge
    env.filters["wet_hour"] = wet_hour
    env.filters["compared_with_today"] = compared_with_today
    env.filters["tomorrow_tint"] = tomorrow_tint
    env.filters["weather_label"] = lambda code: weather(code).label
    env.filters["word_beyond_icon"] = word_beyond_icon
    env.filters["weather_icon"] = icon_name
    env.globals["detail_lines"] = detail_lines
    env.globals["temp_gradient"] = temp_gradient
    env.globals["sun_state"] = sun_state
    env.globals["sky_state"] = sky_state
    env.globals["weather_sky"] = weather_sky
    env.globals["moon_state"] = moon_state
    env.globals["sky_lines"] = sky_lines
    env.globals["day_change"] = day_change
    env.globals["week_change"] = week_change
    env.globals["arc_pass"] = arc_pass
    env.globals["year_curve"] = year_curve
    env.globals["hours_scene"] = hours_scene
    env.globals["sky_details"] = sky_details
    env.globals["dial_point"] = dial_point
    env.globals["dial"] = {"c": DIAL_C, "r": DIAL_R, "width": DIAL_WIDTH, "moon_r": DIAL_MOON_R, "hand": DIAL_HAND}
    env.globals["moon_countdown_max_min"] = MOON_COUNTDOWN_MAX_MIN
    env.globals["moon_lead_min"] = MOON_LEAD_MIN
    env.globals["moon_phase_path"] = moon_phase_path
    env.globals["arc_path"] = arc_path
    env.globals["arc"] = {"cx": ARC_CENTRE[0], "cy": ARC_CENTRE[1], "rx": ARC_RX, "ry": ARC_RY}
    env.globals["moon_glow_opacity"] = moon_glow_opacity
    env.globals["night_stars"] = {layer: star_marks(layer) for layer in NIGHT_STARS}
    env.globals["moon_seas"] = [
        (round(x * MOON_R, 2), round(y * MOON_R, 2), round(r * MOON_R, 2)) for x, y, r in MOON_SEAS
    ]
    # `tojson` writes a chart option into its page (the `chart` macro): compact, and "−" as one character, not \u2212.
    env.policies["json.dumps_kwargs"] = {"sort_keys": False, "separators": (",", ":"), "ensure_ascii": False}
    return env


def day_label(iso_date: str, today: str, short: bool = False) -> str:
    """'Today', 'Tomorrow', then 'Mon 7 Dec'. Short (a column of the days on Now): 'Today', then 'Sat 5'."""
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


def temp_gradient(stops: list[float], angle: str = "0deg") -> str:
    """The fill of a temperature bar (design.css .temp-bar): full blue up to the first of the four stops (the % along
    the bar, export_common.temperature_bar), pale at the two middle ones, full red from the last; `angle` 0deg for a
    standing bar, 90deg for a lying one.
    Every stop written here is between 0 and 100 %, with the colour that the scale has there: with stops outside the
    bar a day of 3 … 6 °C was one flat pale colour on a real screen (2026-12-28; probably Firefox, not reproduced),
    and right in Chromium."""

    def colour(side: str, share: float) -> str:
        return f"color-mix(in srgb, var(--color-temp-{side}) {share * 100:.0f}%, var(--temp-{side}-near))"

    cold, pale_cold, pale_warm, warm = stops
    pieces = [
        (-math.inf, cold, ("cold", 1.0), ("cold", 1.0)),
        (cold, pale_cold, ("cold", 1.0), ("cold", 0.0)),
        (pale_cold, pale_warm, ("cold", 0.0), ("warm", 0.0)),
        (pale_warm, warm, ("warm", 0.0), ("warm", 1.0)),
        (warm, math.inf, ("warm", 1.0), ("warm", 1.0)),
    ]
    marks: list[str] = []
    for start, end, first, last in pieces:
        low, high = max(start, 0.0), min(end, 100.0)
        if low >= high:
            continue
        for at in (low, high):
            if first == last:
                side, share = first
            elif first[0] == last[0]:
                side, share = first[0], first[1] + (last[1] - first[1]) * (at - start) / (end - start)
            else:  # between the two pale stops: the pale colour of the nearer one
                side, share = (first if at - start < end - at else last)[0], 0.0
            mark = f"{colour(side, share)} {at:g}%"
            if mark not in marks[-1:]:
                marks.append(mark)
    return f"linear-gradient({angle}, {', '.join(marks)})"


def value_font(text: str) -> str:
    """The font class of a cell of values: "num" (the number font) for "+1.3°" or "8 mm", none for words ("as usual",
    "no data"), which stay in the text font (the roles of the text, styles/design.css)."""
    return "num" if any(ch.isdigit() for ch in text) else ""


# The sky of the weather block of Now: the weather now, drawn as the sky over Kyiv (the design canvas, round CK2; user,
# 2026-12-15): weather icon name (weather_codes.icon_name) -> (the sky's class in styles/design.css, dark sky). A
# dark sky takes light text (`surface-sky-dark`). At night every sky is dark; the clear and the partly night keep a
# little blue, the clouds are grey. Tailwind finds the class names in this file.
WEATHER_SKIES: dict[str, tuple[str, bool]] = {
    "clear": ("sky-w-clear", False),
    "partly": ("sky-w-partly", False),
    "cloudy": ("sky-w-cloudy", False),
    "fog": ("sky-w-fog", False),
    "drizzle": ("sky-w-rain", False),
    "rain": ("sky-w-rain", False),
    "sleet": ("sky-w-rain", False),
    "snow": ("sky-w-snow", False),
    "thunder": ("sky-w-thunder", True),
    "clear-night": ("sky-w-clear-night", True),
    "partly-night": ("sky-w-partly-night", True),
}
NIGHT_SKIES = {"thunder": "sky-w-thunder-night"}  # any other night icon: the grey night of the clouds
CLOUDY_NIGHT = "sky-w-cloudy-night"


def weather_sky(code: int | None, is_day: bool) -> str:
    """The classes of Now's weather block for the weather now: "sky-w-snow" or "sky-w-cloudy-night surface-sky-dark"."""
    name = icon_name(code, is_day)  # "clear-night" and "partly-night" at night, the other names stay
    if not is_day and not name.endswith("-night"):
        sky, dark = NIGHT_SKIES.get(name, CLOUDY_NIGHT), True
    else:
        sky, dark = WEATHER_SKIES[name]
    return f"{sky} surface-sky-dark" if dark else sky


def duration(minutes: float) -> str:
    """495 -> '8 h 15 min'; 45 -> '45 min'."""
    h, m = divmod(int(minutes), 60)
    return f"{h} h {m} min" if h else f"{m} min"


def day_change(now_sun: dict[str, Any]) -> tuple[str, str] | None:
    """How much longer or shorter today is than yesterday (user, 2026-12-18): ('2 min', 'shorter day'), ('38 s',
    'longer day'); the words, not a sign, say what the number is (user, 2026-12-18). In seconds under a minute
    (around the solstices the change is that small, and whole minutes would say 0), else in whole minutes; None when
    the same."""
    change = now_sun["day_length_change_s"]
    if not change:
        return None
    step = f"{abs(change)} s" if abs(change) < 60 else f"{round(abs(change) / 60)} min"
    return step, "longer day" if change > 0 else "shorter day"


def week_change(now_sun: dict[str, Any]) -> str:
    """The lead of History's Day length: how much longer or shorter the day will be in 7 days than today. Under half a
    minute (a week over a solstice) it says that the length stays the same, not "0 min"."""
    change = now_sun["week_change_s"]
    minutes = round(abs(change) / 60)
    if not minutes:
        return "The day stays about the same over the next 7 days"
    return f"The day gets {duration(minutes)} {'longer' if change > 0 else 'shorter'} over the next 7 days"


COMPASS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


def compass(degrees: float) -> str:
    """Where the wind comes FROM, as one of 8 points: 319° -> 'NW'."""
    return COMPASS[round(degrees / 45) % 8]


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


# The European air quality index (open-meteo.com/en/docs/air-quality-api): the upper value of each level.
AIR_LEVELS = ((20, "Good"), (40, "Fair"), (60, "Moderate"), (80, "Poor"), (100, "Very poor"))


def air_text(european_aqi: float | None) -> str:
    """'49 · Moderate', '104 · Extreme'; '–' when there is no value. As in uv_text, the level is that of the whole
    number shown; a bound belongs to the lower level (40 is "Fair"). The scale's own word above 100 is "Extremely
    poor": it is wider than half a phone screen."""
    if european_aqi is None:
        return "–"
    shown = int(european_aqi + 0.5)  # the index is never negative
    level = next((name for top, name in AIR_LEVELS if shown <= top), "Extreme")
    return f"{shown} · {level}"


# The line "about now" on the cards of Now's details (a tap on a row, user 2026-12-28): the number of the row in everyday
# words, above the card's fixed explanation (templates/index.html.j2). Each takes the number as the row shows it, so
# the two never disagree, and gives None without a value: the card then has only the explanation.
UV_ADVICE = {
    # WHO: no protection is needed up to 2; shade, a shirt, sunscreen and a hat from 3; from 8 stay in at midday.
    "Low": "no sunscreen needed.",
    "Moderate": "hat and sunscreen, shade at midday.",
    "High": "hat, sunscreen, shade at midday.",
    "Very high": "stay out of the midday sun.",
    "Extreme": "stay out of the midday sun, skin burns in minutes.",
}
AIR_ADVICE = {
    "Good": "open the window.",
    "Fair": "fine for a walk or a run.",
    "Moderate": "fine for a walk; take it easier if you have asthma.",
    "Poor": "better to run another day.",
    "Very poor": "keep it short outside and close the window.",
    "Extreme": "stay in if you can and close the window.",
}


def advice(level_text: str, tips: dict[str, str]) -> str | None:
    """'Low: no sunscreen needed.' for the row's '0 · Low' (uv_text, air_text); None for its '–'."""
    level = level_text.partition(" · ")[2]
    return f"{level}: {tips[level]}" if level else None


def feels_line(temperature_c: float, apparent_c: float | None) -> str | None:
    """'It is 0°, but feels like −3°.'"""
    if apparent_c is None:
        return None
    real, felt = whole_degrees(temperature_c), whole_degrees(apparent_c)
    return f"It is {real}° and feels like {felt}°." if real == felt else f"It is {real}°, but feels like {felt}°."


INDOOR_C = 21
INDOOR_LINE_BELOW_C = 15  # warmer outside: nobody heats the air, so the line says nothing


def vapour_pressure(temperature_c: float) -> float:
    """The most water vapour the air can hold, as its pressure in hPa (the Magnus formula)."""
    return 6.112 * math.exp(17.62 * temperature_c / (243.12 + temperature_c))


def indoor_humidity_line(temperature_c: float, humidity_pct: float | None) -> str | None:
    """How dry the air of now gets in a heated room: the same water, more room for it. None on a warm day."""
    if humidity_pct is None or temperature_c >= INDOOR_LINE_BELOW_C:
        return None
    indoor = round(humidity_pct * vapour_pressure(temperature_c) / vapour_pressure(INDOOR_C))
    return f"Indoors, at {INDOOR_C}°, this air is {'only ' if indoor < 40 else ''}about {indoor} % humid."


def pressure_line(change_3h_hpa: float | None) -> str | None:
    """'1 mm lower than 3 hours ago.'"""
    if change_3h_hpa is None:
        return None
    mm = round(change_3h_hpa * MMHG_PER_HPA)
    return f"{abs(mm)} mm {'higher' if mm > 0 else 'lower'} than 3 hours ago." if mm else "Steady for the last 3 hours."


def water_line(precipitation_mm: float | None) -> str | None:
    """'About 3 litres of water on every square metre.': 1 mm is 1 litre on 1 m²."""
    if precipitation_mm is None:
        return None
    shown = float(f"{precipitation_mm:.1f}")
    if shown == 0:
        return "Dry all day."
    if shown < 1:
        return "Less than a litre of water on every square metre."
    litres = round(shown)
    return f"About {litres} litre{'' if litres == 1 else 's'} of water on every square metre."


def detail_lines(now: dict[str, Any], today: dict[str, Any]) -> dict[str, str | None]:
    """The line "about now" of each card of Now's details."""
    return {
        "wind": feels_line(now["temperature_c"], now["apparent_temperature_c"]),
        "humidity": indoor_humidity_line(now["temperature_c"], now["relative_humidity_pct"]),
        "pressure": pressure_line(now["pressure_change_3h_hpa"]),
        "air": advice(air_text(now["european_aqi"]), AIR_ADVICE),
        "precipitation": water_line(today["precipitation_mm"]),
        "uv": advice(uv_text(now["uv_index"]), UV_ADVICE),
    }


def precipitation_icon(kind: str) -> str:
    """The icon of a kind of rain or snow, the same on the Tomorrow badge and the rain line: `flake` for snow, else
    `drop` (rain, freezing rain, "rain or snow")."""
    return "flake" if kind == "snow" else "drop"


def precipitation_badge(
    code: int | None, mm: float | None, chance_pct: int | None = None, chance_min_pct: int = 15
) -> dict[str, str] | None:
    """The rain or snow of the Tomorrow card as a badge (design canvas AM3 and AO4, user 2026-12-07): the icon
    (`flake` for snow, else `drop`), the kind for a screen reader (the icon says it on the page, so the word is not
    shown), the amount ('0.8 mm', '3 mm'; "" without one) and the chance ('94%'; "" under `chance_min_pct`, as the
    hours and the days of Now). A day with no amount but a chance from `chance_min_pct` on (some models are wet, the
    mean rounds to 0) gets the drop and the chance alone: "dry" there would contradict "20%". None for a dry day (the
    card then shows "dry")."""
    chance = f"{chance_pct}%" if chance_pct is not None and chance_pct >= chance_min_pct else ""
    if not mm and not chance:
        return None
    kind = weather(code).kind or "rain or snow"
    amount = "" if not mm else f"{mm:.0f} mm" if mm >= 1 else f"{mm:.1f} mm"
    return {"icon": precipitation_icon(kind), "kind": kind, "amount": amount, "chance": chance}


def compared_with_today(tomorrow_max_c: float | None, today_max_c: float | None) -> int | None:
    """How many degrees tomorrow's highest temperature is above (+) or below (−) today's: the Tomorrow card shows it
    as a red arrow up or a blue arrow down with the degrees (design canvas AK3, user 2026-12-07). It compares the
    values as the page shows them (whole degrees), so the badge agrees with the numbers next to it: today 0.4 ("0°")
    and tomorrow −4.3 ("−4°") are 4° apart, not 4.7°. None when one is missing."""
    if tomorrow_max_c is None or today_max_c is None:
        return None
    shown = [int(whole_degrees(v).replace("−", "-")) for v in (tomorrow_max_c, today_max_c)]
    return shown[0] - shown[1]


# The Tomorrow card takes a tint when tomorrow is clearly warmer or colder than today (user, 2026-12-15): warm paper
# from 2° warmer, cold paper from 2° colder, plain paper for a change of 0 or 1° (the same badge "±0°" / "↑ 1°" says a
# small change). The classes are in styles/design.css; Tailwind finds the names in this file.
TOMORROW_TINT_MIN_C = 2


def tomorrow_tint(diff_c: int | None) -> str:
    """The tint class of the Tomorrow card from compared_with_today: "tomorrow-warmer", "tomorrow-colder" or ""."""
    if diff_c is None or abs(diff_c) < TOMORROW_TINT_MIN_C:
        return ""
    return "tomorrow-warmer" if diff_c > 0 else "tomorrow-colder"


def wet_hour(next_wet_hour: dict[str, Any] | None, timezone: str, now_code: int | None = None) -> dict[str, str] | None:
    """The rain line under the temperature: the icon of the kind, the kind for a screen reader and the short text
    after the icon: '❄ from 18:00', '❄ now', '❄ on and off' (user, 2026-12-07: an icon, as the Tomorrow badge,
    not the word "snow"). None for a dry rest of today (user, 2026-12-06: before, "no rain or snow ahead" said that
    nothing will happen).

    None also when it only repeats the weather now (`now_code`, the line above it): "Light snow" now and "snow now" or
    "snow on and off" (user, 2026-12-05). A change says something new and stays: "snow from 18:00", another kind."""
    if next_wet_hour is None:
        return None
    kind = weather(next_wet_hour["weather_code"]).kind or "rain or snow"
    repeats = (next_wet_hour.get("on_and_off") or next_wet_hour["now"]) and weather(now_code).kind == kind
    if now_code is not None and repeats:
        return None
    if next_wet_hour.get("on_and_off"):
        text = "on and off"
    elif next_wet_hour["now"]:
        text = "now"
    else:
        text = f"from {local_time(next_wet_hour['time'], timezone)}"
    return {"icon": precipitation_icon(kind), "kind": kind, "text": text}


# The small sun arc on the Now page (templates/index.html.j2): an ellipse from (6, 30) over the top (y 6) to (90, 30).
# The only place of these numbers: the page draws the arc with arc_path() and writes them in `data-arc` for
# static/now.js. 24 units high, so the arc, the midday sun's rays and the times fit the card
# centred without making it taller.
ARC_CENTRE, ARC_RX, ARC_RY = (48.0, 30.0), 42.0, 24.0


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


# The stars on the sun card at night (the design canvas, round L3, variant T3; user, 2026-12-05): dark on the day
# strip after sunset, light on the night strip (design.css .sky-day, .sky-night). No star stands behind a text (user,
# 2026-12-06: one sat on the sunrise time under the arc). So each star belongs to the part of the card it keeps
# clear of, and moves with it on every phone (a larger phone has larger text, and the arc stays 96 px):
# - "arc": in the arc's own units (96 wide, y -1 to 49, the times end at y 45, 12 units high at both ends), under the
#   arc;
# - "text": around the text, x from its left edge; y < 0 above its top, y > 0 under its bottom;
# - "beside": the layer after the text, which takes only the width that the text leaves (templates/index.html.j2):
#   x < 0 from the card's right edge, y in % of the card's height; a star the text comes near is not drawn.
# Dots: (x, y, radius, opacity); sparkles (four-point stars): (x, y, size, the twinkle's delay in s or None).
NIGHT_STARS: dict[str, dict[str, tuple[tuple[Any, ...], ...]]] = {
    "arc": {
        "dots": ((-10, 23, 0.7, 0.5), (23, 16, 1.4, 0.9), (57, 22, 0.7, 0.5), (47, -4, 0.7, 0.5), (48, 49, 0.7, 0.5),
                 (-11, 45, 1.4, 0.9)),
        "sparkles": ((94, 1, 3.6, 0),),
    },
    "text": {
        "dots": ((24, 7, 0.7, 0.5), (73, -7, 0.7, 0.5), (134, -7, 1.0, 0.65), (146, 7, 0.7, 0.5)),
        "sparkles": ((108, -6, 2.2, None),),
    },
    "beside": {"dots": ((-11, 93, 1.0, 0.65), (-30, 10, 1.0, 0.65)), "sparkles": ((-48, 74, 3.0, -2.2),)},
}  # fmt: skip


def star_marks(layer: str) -> list[dict[str, Any]]:
    """The stars of one layer of NIGHT_STARS as the template draws them: the place (`x`, `y`, `%` for a share), a dot
    (`r`, `opacity`) or a sparkle (`d`, `delay`), and `wrap`: an inner <svg> that moves the origin to the right edge
    (`x="100%"`) or to the bottom edge (`y="100%"`), for a place counted from there."""
    stars = NIGHT_STARS[layer]
    marks = [{"x": x, "y": y, "r": r, "opacity": opacity} for x, y, r, opacity in stars["dots"]]
    marks += [{"x": x, "y": y, "d": sparkle_path(size), "delay": delay} for x, y, size, delay in stars["sparkles"]]
    for mark in marks:
        mark["wrap"] = ""
        if layer == "text" and mark["y"] > 0:
            mark["wrap"] = 'y="100%"'
        if layer == "beside":
            mark["wrap"], mark["y"] = 'x="100%"', f"{mark['y']}%"
    return marks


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
    Its event ("Moonset in 2 h 10 min", "Moonrise at 04:00", or "" when the moon does not rise again; moon_when), the
    time of that event (`event_time`, None without one) and the pass the arc stands for (`rise`, `set`: the current
    one while the moon is up, else the next one; None where the data has no such event).
    static/now.js has the same rule."""
    at = datetime.fromisoformat(at_iso)
    events = [(datetime.fromisoformat(e["time"]), e["kind"]) for e in moon["events"]]
    last = next(((t, kind) for t, kind in reversed(events) if t <= at), None)
    following = [(t, kind) for t, kind in events if t > at]
    if last and last[1] == "rise" and following and following[0][1] == "set":
        rise, moonset = last[0], following[0][0]
        x, y = arc_point((at - rise) / (moonset - rise))
        event = f"Moonset {moon_when(moonset, at, timezone)}"
        return {"up": True, "x": x, "y": y, "event": event, "event_time": moonset, "rise": rise, "set": moonset}
    next_rise = next((t for t, kind in following if kind == "rise"), None)
    next_set = next((t for t, kind in following if kind == "set" and next_rise and t > next_rise), None)
    event = f"Moonrise {moon_when(next_rise, at, timezone)}" if next_rise else ""
    return {
        "up": False,
        "x": ARC_CENTRE[0] - ARC_RX,
        "y": ARC_CENTRE[1],
        "event": event,
        "event_time": next_rise,
        "rise": next_rise,
        "set": next_set,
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


# At night the moon counts only when its pass begins at least this long before the sunrise: a moon that rises just
# before the sun is lost in the dawn. On 8 Dec 2026 the moon rose at 07:37 and the sun at 07:46, and the card said
# "Moonrise at 07:37" over an empty arc all night, with no sunrise anywhere.
MOON_LEAD_MIN = 60


def arc_pass(
    now_sun: dict[str, Any], sun: dict[str, Any], moon: dict[str, Any]
) -> tuple[bool, tuple[datetime | None, datetime | None]]:
    """Whose pass the sun card's arc draws (the rule is in sky_lines) and that pass's two ends: (True, the moon's rise
    and set) or (False, the sun's). sky_details leaves these two moments out of the opened card: they stand under the
    arc already."""
    before_sunrise = sun["event_time"] == datetime.fromisoformat(now_sun["sunrise"])
    by_day = sun["fraction"] is not None
    today = by_day or before_sunrise
    sun_arc = (now_sun["sunrise"], now_sun["sunset"]) if today else (now_sun["next_sunrise"], now_sun["next_sunset"])
    sunrise = sun["event_time"]  # at night: the coming sunrise
    moon_arc = not by_day and moon["rise"] is not None and moon["rise"] <= sunrise - timedelta(minutes=MOON_LEAD_MIN)
    if moon_arc:
        return True, (moon["rise"], moon["set"])
    return False, (datetime.fromisoformat(sun_arc[0]), datetime.fromisoformat(sun_arc[1]))


def sky_lines(now_sun: dict[str, Any], sun: dict[str, Any], moon: dict[str, Any], timezone: str) -> dict[str, Any]:
    """The text of the sun card (design canvas AH4 + AJ1, user 2026-12-06): the big line (`head`) is the state of the
    sky at the moment; by day the line under it is the day's length in words (`length`: "Day 8 h 2 min"; sheet CW1,
    user 2026-12-15: the night as a moon in its phase read as "about the moon"), at night nothing ("too much text":
    user 2026-12-15, under "Sunrise in 14 h 8 min"; the card opens to the rest, sky_details); the
    times of the arc's two ends stand under the arc (`arc`).
    `now_sun` is now.json's sun; `sun` and `moon` are sun_state and moon_state at the same moment.
    - By day: "Sunset in 3 h 54 min"; today's day and the coming night; under the arc the sunrise and the sunset.
    - At night, when the moon's pass (the current one while it is up, else the next one) begins at least
      MOON_LEAD_MIN before the sunrise, the arc is the moon's: the moon on it while it is up, and under it the
      moonrise and the moonset of that pass (the sun's times there were the user's question on AH4). A moon that
      rises later does not count: the arc stays the sun's, and the moon is not drawn.
    - At night otherwise: "Sunrise in 9 h 20 min"; under the arc the coming day's sunrise and sunset.
    At night the big line is the event that comes first: the moon's ("Moonset in 2 h 10 min", "Moonrise at 06:28")
    when the arc is the moon's and its event comes before the sunrise, else the sunrise. A moon that sets after the
    sunrise stays on the arc under "Sunrise in 2 h 10 min" (before, "Moonset at 11:31" hid the sunrise). When the
    moon's event is the big line, the sunrise is a small line under it (`next`, design canvas BI2, user 2026-12-08),
    else `next` is "".
    A time the data does not have is "".
    `arc_of` ("sun" or "moon") names the two times for a screen reader (the arc is aria-hidden) and says whether the
    page draws the moon. static/now.js has the same rule."""
    by_day = sun["fraction"] is not None
    sunrise = sun["event_time"]  # at night: the coming sunrise
    moon_arc, ends = arc_pass(now_sun, sun, moon)
    moon_head = moon_arc and moon["event_time"] is not None and moon["event_time"] < sunrise
    return {
        "head": moon["event"] if moon_head else sun["text"],
        "next": sun["text"] if moon_head else "",
        "length": f"Day {duration(now_sun['day_length_min'])}" if by_day else "",
        "arc": tuple(local_time(t.isoformat(), timezone) if t else "" for t in ends),
        "arc_of": "moon" if moon_arc else "sun",
    }


# The 24-hour dial of the opened sun card (round ME4 on MD3, user 2026-12-18): a thick ring with 00 at the bottom and
# 12 at the top, the day as a gold arc of it, the moon's time above the horizon as a band outside it, a hand from the
# centre to the ring's outer edge (DIAL_R + DIAL_WIDTH / 2). The only place of these numbers: the page draws the dial
# with them and writes them in `data-dial` for static/now.js.
DIAL_C, DIAL_R, DIAL_WIDTH, DIAL_MOON_R, DIAL_HAND = 44.0, 27.0, 12.0, 39.0, (0.0, 33.0)


def dial_point(hours: float, r: float) -> tuple[float, float]:
    """The point of the dial at a clock hour (0–24, Kyiv) on radius r: 00 at the bottom, 12 at the top, clockwise."""
    angle = math.radians(hours / 24 * 360 + 180)
    return round(DIAL_C + r * math.sin(angle), 2), round(DIAL_C - r * math.cos(angle), 2)


def dial_arc(start: datetime | None, end: datetime | None, r: float, timezone: str) -> str:
    """The SVG arc of the dial from one moment's clock hour to another's ("" without both). static/now.js builds the
    same string."""
    if start is None or end is None:
        return ""
    h1, h2 = (clock_hours(t, timezone) for t in (start, end))
    (x1, y1), (x2, y2) = dial_point(h1, r), dial_point(h2, r)
    large = 1 if (h2 - h1) % 24 > 12 else 0
    return f"M{x1:g} {y1:g}A{r:g} {r:g} 0 {large} 1 {x2:g} {y2:g}"


def clock_hours(moment: datetime, timezone: str) -> float:
    local = moment.astimezone(ZoneInfo(timezone))
    return local.hour + local.minute / 60


def event_when(moment: datetime, at: datetime, timezone: str) -> str:
    """When a sun or moon event of the opened card comes, beside its time: "" today, "tomorrow", then the weekday
    ("Thu"). No countdown: the closed card already counts down to the next event (round SA1, user 2026-12-17)."""
    zone = ZoneInfo(timezone)
    days = days_from(at, moment, zone)
    return "" if days == 0 else "tomorrow" if days == 1 else f"{moment.astimezone(zone):%a}"


def days_from(at: datetime, moment: datetime, zone: ZoneInfo) -> int:
    """How many local dates later `moment` is than `at`: 0 the same date, 1 the next."""
    return (moment.astimezone(zone).date() - at.astimezone(zone).date()).days


def sky_details(
    now_sun: dict[str, Any],
    now_moon: dict[str, Any],
    at_iso: str,
    timezone: str,
    arc_ends: tuple[datetime | None, ...] = (),
) -> dict[str, Any]:
    """The opened sun card (round SA1, user 2026-12-17: CV1 with each value in one line, quick to read): per body its
    next set and rise in time order (`sun`, `moon`: [{"verb", "time", "when"}]), with no "tomorrow" beside the sun's
    times when both are tomorrow (after the sunset: plainly the coming day; round ME4, user 2026-12-18); the dial's
    arcs: the day (the current one, or after the sunset the coming one) and the moon's pass (moon_state: the current
    one, else the next) and its hand. Only the times (round SB2, user 2026-12-17: "simpler"): the day's length is in
    the closed card. An event at one of `arc_ends` (arc_pass: the times under the arc) is left out (round SC1, user
    2026-12-17: "the time under the arc is repeated"), so a body has 0 to 2 events. static/now.js has the same rule.
    `full_moon`: the Kyiv date of the next full moon ("24 Dec": its line has no room for the weekday on a 360 px
    phone)."""
    at = datetime.fromisoformat(at_iso)
    sunrise, sunset, next_sunrise, next_sunset = (
        datetime.fromisoformat(now_sun[k]) for k in ("sunrise", "sunset", "next_sunrise", "next_sunset")
    )
    after_sunset = at >= sunset

    def events(pairs: list[tuple[str, datetime]], when: bool = True) -> list[dict[str, str]]:
        return [
            {
                "verb": verb,
                "kind": "rise" if verb == "Rises" else "set",
                "time": local_time(moment.isoformat(), timezone),
                "when": event_when(moment, at, timezone) if when else "",
            }
            for verb, moment in pairs
            if moment not in arc_ends
        ]

    if at < sunrise:
        sun_pairs = [("Rises", sunrise), ("Sets", sunset)]
    elif not after_sunset:
        sun_pairs = [("Sets", sunset), ("Rises", next_sunrise)]
    else:
        sun_pairs = [("Rises", next_sunrise), ("Sets", next_sunset)]
    # Both sun events tomorrow (after the sunset): the coming day, said by neither.
    both_tomorrow = all(event_when(t, at, timezone) == "tomorrow" for _, t in sun_pairs)
    moon_times = [(datetime.fromisoformat(e["time"]), e["kind"]) for e in now_moon["events"]]
    moon_next = [next((t for t, kind in moon_times if kind == k and t > at), None) for k in ("set", "rise")]
    moon_pairs = sorted(
        (("Sets" if k == 0 else "Rises", t) for k, t in enumerate(moon_next) if t is not None), key=lambda p: p[1]
    )

    day_start, day_end = (next_sunrise, next_sunset) if after_sunset else (sunrise, sunset)
    moon_now = moon_state(now_moon, at_iso, timezone)
    hand = clock_hours(at, timezone)
    return {
        "sun": events(sun_pairs, when=not both_tomorrow),
        "moon": events(moon_pairs),
        # The next full moon's Kyiv date, always shown (user, 2026-12-18): a date, never "tomorrow", so a page left
        # open past midnight does not say a wrong word.
        "full_moon": local_day(now_moon["next_full"], timezone).split(" ", 1)[1],
        "dial": {
            "day": dial_arc(day_start, day_end, DIAL_R, timezone),
            "moon": dial_arc(moon_now["rise"], moon_now["set"], DIAL_MOON_R, timezone),
            "hand": (*dial_point(hand, DIAL_HAND[0]), *dial_point(hand, DIAL_HAND[1])),
        },
    }


# The curve of the day's length over the year under the opened sun card (round DA9 as SD2, user 2026-12-17: no title,
# the hours on a y axis say what it is; daylight as a gold area under the curve; today only a dot: its length stands
# in the closed card): the card's inner width on the Pixel 7a (348 px) as the viewBox, so its text is 10 px there;
# the axis' hours in the first YEAR_AXIS px, the curve between y 6 (the longest day) and y 58 (the shortest), the
# marks of the year in a row under it (y YEAR_MARKS_Y), the month names at the bottom.
YEAR_W, YEAR_H, YEAR_TOP, YEAR_BOTTOM, YEAR_AXIS, YEAR_MARKS_Y = 348.0, 88.0, 6.0, 58.0, 26.0, 70.0
# Two marks closer than this are pushed apart (the December solstice and the perihelion are 13 days, 11 px, apart).
YEAR_MARKS_GAP = 15.0
# What each mark of the year says when tapped (user, 2026-12-17: "so one can tap and see what it is"): a name, a
# symbol in the row (design.css .year-mark) and at most two sentences.
YEAR_MARKS = {
    "december_solstice": ("December solstice", "solstice", "The shortest day of the year. After it, the light slowly comes back."),
    "march_equinox": ("March equinox", "equinox", ("Day and night are almost equal, about 12 hours each. From here the days "
                      "win until September.")),
    "june_solstice": ("June solstice", "solstice", "The longest day of the year. After it, the days slowly get shorter."),
    "september_equinox": ("September equinox", "equinox", ("Day and night are almost equal again, about 12 hours each. From "
                          "here the nights win until March.")),
    "perihelion": ("Perihelion", "perihelion", ("The Earth is at its closest to the Sun, {d} million km away. It is still "
                   "winter here, because the seasons come from the tilt of the Earth's axis, not from the distance.")),
    "aphelion": ("Aphelion", "aphelion", ("The Earth is at its farthest from the Sun, {d} million km away. It is still "
                 "summer here, because the seasons come from the tilt of the Earth's axis, not from the distance.")),
}  # fmt: skip


def year_curve(points: list[dict[str, Any]], marks: list[dict[str, Any]], timezone: str) -> dict[str, Any]:
    """sun.year_of_days as an SVG curve (`path`) and the area under it (`fill`), today's point (the middle one: the
    export's date), the y axis (`hours`: every 4 h in the year's range, a faint line each), every other
    month's name at its first day (Jan, Mar, … : the same months whatever today is), the shortest and the longest day
    for a screen reader, and sun.season_marks as buttons in a row under the curve (`marks`: where, in % of the
    chart, so an HTML button can stand over the SVG; the Kyiv date; the card's text)."""
    lo, hi = min(p["min"] for p in points), max(p["min"] for p in points)
    first, last = date.fromisoformat(points[0]["date"]), date.fromisoformat(points[-1]["date"])
    span = (last - first).days

    def x_of(day: date) -> float:
        return round(YEAR_AXIS + (day - first).days / span * (YEAR_W - YEAR_AXIS), 1)

    def y_of(minutes: int) -> float:
        return round(YEAR_TOP + (hi - minutes) / max(hi - lo, 1) * (YEAR_BOTTOM - YEAR_TOP), 1)

    xy = [(x_of(date.fromisoformat(p["date"])), y_of(p["min"])) for p in points]
    path = "M" + "L".join(f"{x:g} {y:g}" for x, y in xy)
    months = []
    for i in range(14):
        day = date(first.year + (first.month - 1 + i) // 12, (first.month - 1 + i) % 12 + 1, 1)
        if day.month % 2 == 1 and YEAR_AXIS + 12 <= x_of(day) <= YEAR_W - 12:
            months.append((x_of(day), f"{day:%b}"))
    hours = [(y_of(h * 60), f"{h} h") for h in range(0, 25, 4) if lo <= h * 60 <= hi]

    zone = ZoneInfo(timezone)
    row: list[dict[str, Any]] = []
    for mark in marks:
        moment = datetime.fromisoformat(mark["time"]).astimezone(zone)
        x = YEAR_AXIS + ((moment.date() - first).days + 0.5) / span * (YEAR_W - YEAR_AXIS)
        if not YEAR_AXIS <= x <= YEAR_W:
            continue
        name, symbol, text = YEAR_MARKS[mark["kind"]]
        row.append({"name": name, "symbol": symbol, "x": x,
                    "date": f"{moment.day} {moment:%b}", "text": text.format(d=mark["distance_mkm"])})  # fmt: skip
    for before, after in itertools.pairwise(row):
        after["x"] = max(after["x"], before["x"] + YEAR_MARKS_GAP)
    for n, mark in enumerate(row):
        mark["id"] = f"year-mark-{n}"  # a kind can come twice in the 367 days
        mark["left"] = round(mark["x"] / YEAR_W * 100, 2)
        mark["top"] = round(YEAR_MARKS_Y / YEAR_H * 100, 2)

    today = points[len(points) // 2]
    shortest = min(points, key=lambda p: p["min"])
    longest = max(points, key=lambda p: p["min"])

    def said(p: dict[str, Any]) -> str:
        day = date.fromisoformat(p["date"])
        return f"{duration(p['min'])} on {day.day} {day:%b}"

    return {
        "w": YEAR_W,
        "h": YEAR_H,
        "axis": YEAR_AXIS,
        "path": path,
        "fill": f"{path}L{YEAR_W:g} {YEAR_BOTTOM + 4:g}L{YEAR_AXIS:g} {YEAR_BOTTOM + 4:g}Z",
        "today": xy[len(points) // 2],
        "hours": hours,
        "marks": row,
        "months": months,
        "said": f"Day length over the year: today {duration(today['min'])}, shortest {said(shortest)}, longest "
        f"{said(longest)}.",
    }


# The next 12 hours over the city of Now's weather block (round HF4, user 2026-12-28; before, a chart in a block of its
# own). x is the time, from the hour of now at HOURS_X0 to 12 hours later; the units are those of the city's
# drawing (_macros.html.j2, kyiv_skyline), 412 wide. The hours stand on the ground, not in the sky with the weather:
# there they crowded it, and the ground takes white text by day and at night.
HOURS_W, HOURS_X0 = 412.0, 16.0
HOURS_SHOWN = 12  # now.json has 24: export.py also looks in them for the next rain of today
HOURS_STEP = 2  # from one number and time to the next; 6 fit the width
HOURS_LABELS = range(HOURS_STEP // 2, HOURS_SHOWN, HOURS_STEP)  # each has the sky of the 2 hours around it
FALL_TOP, FALL_BOTTOM = 27.0, 84.0  # from under the clouds to the hills
SUN_DAYS = (("sunrise", "sunset"), ("next_sunrise", "next_sunset"))
FALL_PER_HOUR = 26  # the drops or flakes of an hour with a chance of 100 %
FALL_TURNS = 8  # the drops or flakes fall in so many turns, one path each (design.css, .scene-fall)
FALL_TRIES = 14  # the random places that a drop chooses from: more = more even, fewer = more by chance
FALL_MIN_HOURS = 1.5  # the narrowest rain or snow: about as wide as a cloud


def cell_sky(hours: list[dict[str, Any]]) -> str:
    """The sky of a few hours as one sign: "thunder" or "wet" when something falls in one of them, else the most
    common of clear, partly, cloudy and fog (the cloudier one of two that are as common)."""
    if any(h["falls"] for h in hours):
        return "thunder" if any(icon_name(h["weather_code"]) == "thunder" for h in hours) else "wet"
    order = ["clear", "partly", "cloudy", "fog"]
    # A code of rain without a chance or an amount to show is a cloud.
    names = [name if (name := icon_name(h["weather_code"])) in order else "cloudy" for h in hours]
    return max(order, key=lambda name: (names.count(name), order.index(name)))


def hours_scene(hours: list[dict[str, Any]], sun: dict[str, Any], chance_min_pct: int, timezone: str) -> dict[str, Any]:
    """now.json's hours (the hour of now first) as the weather over the city: the signs of the sky (`signs`: x and
    kind), what falls as SVG paths of dots and strokes, one per turn (`snow`, `rain`: under its own hour, more of it for
    a higher chance; a short one across its cloud), the hours on the ground (`labels`, `left` in %) and the same in
    words (`said`: only here the chance is a number). Clear hours side by side have one sun or one moon in their middle,
    every cloud stands over its 2 hours."""
    hours = hours[: HOURS_SHOWN + 1]
    step = (HOURS_W - 2 * HOURS_X0) / (len(hours) - 1)
    times = [datetime.fromisoformat(h["time"]) for h in hours]
    lit = [(datetime.fromisoformat(sun[a]), datetime.fromisoformat(sun[b])) for a, b in SUN_DAYS]

    def x_of(hour: float) -> float:
        return round(HOURS_X0 + hour * step, 1)

    cells = []
    for i in HOURS_LABELS:
        sky = cell_sky(hours[i - HOURS_STEP // 2 : i + HOURS_STEP // 2])
        night = not any(rise <= times[i] < down for rise, down in lit)
        cells.append((f"{sky}-night" if night and sky in NIGHT_FORMS else sky, i))
    signs = []
    for kind, run in itertools.groupby(cells, key=lambda cell: cell[0]):
        at = [i for _, i in run]
        one = kind.removesuffix("-night") in NIGHT_FORMS
        signs += [{"kind": kind, "x": x_of(i)} for i in ([sum(at) / len(at)] if one else at)]

    # What falls as bands: kind, first hour, width in hours, drops or flakes. One hour of a kind alone is only
    # a few strokes, in a gap between two clouds or cut off at the edge, so it falls across the whole cloud over it.
    def amount(i: int) -> int:
        return max(6, round((hours[i]["precipitation_probability_pct"] or 0) / 100 * FALL_PER_HOUR))

    bands: list[tuple[str, float, float, int]] = []
    for falls, group in itertools.groupby(range(len(hours) - 1), key=lambda i: hours[i]["falls"]):
        wet = list(group)
        if falls is None:
            continue
        if len(wet) >= FALL_MIN_HOURS:
            bands += [(falls, i, 1, amount(i)) for i in wet]
            continue
        for cloud, under in itertools.groupby(wet, key=lambda i: HOURS_LABELS[i // HOURS_STEP]):
            most = max(amount(i) for i in under)
            bands.append((falls, cloud - FALL_MIN_HOURS / 2, FALL_MIN_HOURS, round(most * FALL_MIN_HOURS)))

    # The places are random, but not anywhere: of a few random places each drop takes the one farthest from the others,
    # so there are no lumps, and no rows either (steps of a fixed fraction stood in straight lines). One seed: the same
    # places on every build. Up and down counts half, or strokes of rain one under another join into a long line.
    rng = random.Random(4)
    snow, rain = [""] * FALL_TURNS, [""] * FALL_TURNS
    places: list[tuple[float, float]] = []

    def room(place: tuple[float, float]) -> float:
        return min((math.hypot(place[0] - x, (place[1] - y) / 2) for x, y in places), default=0)

    for falls, start, width, count in bands:
        for _ in range(count):
            tries = [
                (HOURS_X0 + (start + rng.random() * width) * step, rng.uniform(FALL_TOP, FALL_BOTTOM))
                for _ in range(FALL_TRIES)
            ]
            x, y = max(tries, key=room)
            places.append((x, y))
            turn = len(places) % FALL_TURNS
            if falls == "snow" or (falls == "freezing rain" and len(places) % 2):
                snow[turn] += f"M{x:.1f} {y:.1f}v.01"
            else:
                long = rng.uniform(5, 9)
                rain[turn] += f"M{x:.1f} {y - long / 2:.1f}l{-0.09 * long:.1f} {long:.1f}"

    labels = [
        {
            "left": round(x_of(i) / HOURS_W * 100, 2),
            "temperature_c": hours[i]["temperature_c"],
            "time": local_time(hours[i]["time"], timezone),
        }
        for i in HOURS_LABELS
    ]
    said = ", ".join(f"{whole_degrees(label['temperature_c'])}° at {label['time']}" for label in labels)
    likely = max(hours, key=lambda h: h["precipitation_probability_pct"] or 0)
    top = likely["precipitation_probability_pct"] or 0
    chance = (
        f"up to {top}% at {local_time(likely['time'], timezone)}"
        if top >= chance_min_pct
        else f"under {chance_min_pct}%"
    )
    return {
        "signs": signs,
        "snow": snow,
        "rain": rain,
        "labels": labels,
        "said": f"Temperature: {said}. Chance of rain or snow: {chance}.",
    }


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
    enabled = [src for src in cfg["sources"].values() if src.get("enabled", True)]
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
        "sources": [{"title": src["title"], "schedule": SCHEDULE_TEXT[src["schedule"]]} for src in enabled],
        # How it works counts these, so its numbers follow the code: the run interval, the first year of the raw
        # data (the oldest start_date of a source) and the dbt layers.
        "run_every_minutes": RUN_EVERY_MINUTES,
        "first_year": min(date.fromisoformat(src["start_date"]).year for src in enabled if "start_date" in src),
        "dbt_layers": sum(1 for path in DBT_MODELS.iterdir() if path.is_dir()),
        # The chart info cards: a provider's name and link, and how many models vote in the forecast.
        "providers": {p: {"name": v["name"], "home": v["home"]} for p, v in providers.items() if "name" in v},
        "forecast_models": forecast_models(cfg),
        # The normal period of the SQL and the station of History, so no page types them.
        "normal_years": f"{dbt_var('normal_first_year')}–{dbt_var('normal_last_year')}",
        "station_wmo": STATION_WMO,
        "timeline": source_timeline(cfg, date.today()),
    }


# The Kyiv weather station whose records History shows (NOAA names it "KIEV"; ghcnd-stations.txt, 2026-12-08).
STATION_WMO = 33345
# How it works' timeline of when each source starts: the source in config.toml and its name on the line.
TIMELINE_SOURCES = (("noaa_ghcnm", "Kyiv weather station"), ("open_meteo_archive", "ERA5"), ("nasa_power", "NASA"))


def source_timeline(cfg: dict[str, Any], today: date) -> list[dict[str, Any]]:
    """The dots of the timeline: each source's first year at its place in % on a line from the first to today."""
    years = [(date.fromisoformat(cfg["sources"][key]["start_date"]).year, name) for key, name in TIMELINE_SOURCES]
    first = years[0][0]
    span = today.year - first
    dots = [{"left": round(100 * (year - first) / span), "year": year, "name": name} for year, name in years]
    return [*dots, {"left": 100, "year": None, "name": "today"}]


def forecast_models(cfg: dict[str, Any]) -> int:
    """The votes of the forecast (cns_hourly_forecast): every Open-Meteo Forecast model, plus MET Norway when enabled."""
    sources = cfg["sources"]
    return len(sources["open_meteo_forecast"]["models"]) + int(sources["met_norway"].get("enabled", True))


def render(page: Page, site: dict[str, Any], data: dict[str, Any]) -> str:
    """`data` = the JSON files of site/data by name: data["daily"], data["now"], and data["charts"][<chart name>]."""
    template = environment().get_template(page.template)
    return template.render(site=site, page=page.tab, page_file=page.file, **data)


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
    "static/fonts/inter-tight-200-digits.woff2",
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


def fill_measures(html: str, values: dict[str, str]) -> str:
    """Put each measured value into its data-measure element; a key without a value keeps its text."""
    return MEASURED.sub(lambda m: m[1] + values[m["key"]] if m["key"] in values else m[0], html)


def measures(site_root: Path, started_at: float | None) -> dict[str, str]:
    """What the run measures after the CSS: `css` = app.css gzip-compressed in KB (GitHub Pages serves it gzipped:
    8971 bytes on 2026-12-08, 8994 here), `size` = the whole site in MB without the dbt docs (a separate tool, most of
    their size is the dbt manifest), `run` = whole minutes since `started_at` (the start of the job; the upload and
    the deploy, about 20 s, come after it), only in the pipeline."""
    css = gzip.compress((site_root / "static" / "app.css").read_bytes(), compresslevel=9)
    files = (p for p in site_root.rglob("*") if p.is_file() and p.relative_to(site_root).parts[0] != "docs")
    values = {"css": f"{round(len(css) / 1000)}", "size": f"{sum(p.stat().st_size for p in files) / 1e6:.1f}"}
    if started_at is not None:
        values["run"] = f"~{max(1, round((time.time() - started_at) / 60))}"
    return values


def measure_site(site_root: Path) -> Path:
    """`--measure`: fill the numbers of How it works that exist only after the CSS. RUN_STARTED_AT (epoch seconds) is
    set by the first step of the pipeline; without it (a local build, CI) the run time stays "…"."""
    page = site_root / HOW_IT_WORKS
    started = os.environ.get("RUN_STARTED_AT")
    html = fill_measures(page.read_text("utf-8"), measures(site_root, float(started) if started else None))
    return atomic_write(page, text_writer(html))


def text_writer(text: str) -> Callable[[Path], object]:
    """For atomic_write: write `text` as UTF-8 to its temporary file."""
    return lambda tmp: tmp.write_text(text, "utf-8")


def build_site(cfg: dict[str, Any]) -> list[Path]:
    site_root = Path(cfg["storage"]["site_root"])
    data = read_data(site_root)
    site = site_context(cfg)
    written = []
    # The time to make every page (How it works shows it), without writing the files and copying the static ones.
    start = time.perf_counter()
    pages = [(page, render(page, site, data)) for page in PAGES]
    took = {"build": f"{max(time.perf_counter() - start, 0.1):.1f}"}
    for page, html in pages:
        written.append(atomic_write(site_root / page.file, text_writer(fill_measures(html, took))))
    written.append(atomic_write(site_root / SERVICE_WORKER, text_writer(render_service_worker(code_version()))))
    copy_static(site_root)
    return written


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m mriaka.build", description=__doc__.split("\n")[0])
    parser.add_argument(
        "--measure", action="store_true", help="after the CSS: put the measured numbers into How it works"
    )
    args = parser.parse_args(argv)
    cfg = load_config()
    if args.measure:
        print(f"measured {measure_site(Path(cfg['storage']['site_root']))}")
        return
    for path in build_site(cfg):
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
