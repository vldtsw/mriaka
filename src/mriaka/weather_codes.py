"""WMO weather codes (WMO 4677, the subset Open-Meteo uses) -> what the page shows: a label, an icon and a kind.

The codes come from dbt (the most common code of the models, MET Norway symbols mapped to WMO by a seed). The list
and the meanings are Open-Meteo's "WMO Weather interpretation codes" table (open-meteo.com/en/docs).
"""

from __future__ import annotations

import sys
from typing import NamedTuple


class Weather(NamedTuple):
    label: str  # "Light snow"
    icon: str  # an icon name in templates/_weather_icons.html.j2; "clear" and "partly" have day / night forms
    kind: str | None  # "rain", "snow", "freezing rain" or None (no precipitation): "snow from 18:00"


CODES: dict[int, Weather] = {
    0: Weather("Clear", "clear", None),
    1: Weather("Mostly clear", "partly", None),
    2: Weather("Partly cloudy", "partly", None),
    3: Weather("Cloudy", "cloudy", None),
    45: Weather("Fog", "fog", None),
    48: Weather("Rime fog", "fog", None),
    51: Weather("Light drizzle", "drizzle", "rain"),
    53: Weather("Drizzle", "drizzle", "rain"),
    55: Weather("Heavy drizzle", "drizzle", "rain"),
    56: Weather("Freezing drizzle", "sleet", "freezing rain"),
    57: Weather("Freezing drizzle", "sleet", "freezing rain"),
    61: Weather("Light rain", "rain", "rain"),
    63: Weather("Rain", "rain", "rain"),
    65: Weather("Heavy rain", "rain", "rain"),
    66: Weather("Freezing rain", "sleet", "freezing rain"),
    67: Weather("Heavy freezing rain", "sleet", "freezing rain"),
    71: Weather("Light snow", "snow", "snow"),
    73: Weather("Snow", "snow", "snow"),
    75: Weather("Heavy snow", "snow", "snow"),
    77: Weather("Snow grains", "snow", "snow"),
    80: Weather("Light showers", "rain", "rain"),
    81: Weather("Showers", "rain", "rain"),
    82: Weather("Heavy showers", "rain", "rain"),
    85: Weather("Snow showers", "snow", "snow"),
    86: Weather("Heavy snow showers", "snow", "snow"),
    95: Weather("Thunderstorm", "thunder", "rain"),
    96: Weather("Thunderstorm with hail", "thunder", "rain"),
    97: Weather("Heavy thunderstorm", "thunder", "rain"),  # not used by Open-Meteo; the MET Norway seed maps to it
    99: Weather("Thunderstorm with hail", "thunder", "rain"),
}

UNKNOWN = Weather("Unknown weather", "cloudy", None)
NIGHT_FORMS = {"clear", "partly"}  # the icons with a moon at night
# The codes whose icon says all that their label says: the weather block shows no word for them (user, 2026-12-06).
# The word stays when it adds something the 9 icons cannot draw: a strength (Light, Heavy), ice (Freezing), showers,
# hail, rime or grains. "Mostly clear" and "Partly cloudy" share an icon, but the difference is too small to say.
ICON_SAYS_ALL = frozenset({0, 1, 2, 3, 45, 53, 63, 73, 95})


def weather(code: int | None) -> Weather:
    """The Weather of a code. An unknown code (or none) does not stop the hourly build: it shows "Unknown weather"
    and says so on stderr, so the run log shows it."""
    if code is None:
        return UNKNOWN
    found = CODES.get(int(code))
    if found is None:
        print(f"weather_codes: unknown WMO code {code}", file=sys.stderr)
        return UNKNOWN
    return found


def word_beyond_icon(code: int | None) -> str:
    """The label when it says more than the icon ("Light snow", "Freezing rain"); "" when the icon says it all
    ("Clear", "Snow"). An unknown code keeps its "Unknown weather": its cloud icon would say something wrong."""
    return "" if code is not None and int(code) in ICON_SAYS_ALL else weather(code).label


def icon_name(code: int | None, is_day: bool = True) -> str:
    """'clear' -> 'clear-night' at night; the other icons are the same day and night."""
    name = weather(code).icon
    return f"{name}-night" if name in NIGHT_FORMS and not is_day else name
