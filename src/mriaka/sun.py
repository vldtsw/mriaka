"""Sunrise and sunset for the city, computed (astral: the NOAA solar equations), not downloaded.

They are astronomy, not weather: no source is needed, and the values match Open-Meteo's `daily=sunrise,sunset` to
the minute (checked 2026-12-04: 05:40 and 13:55 UTC at Open-Meteo's grid point, astral 05:40:36 and 13:55:30).
"""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from astral import Observer, SunDirection, moon
from astral import sun as astral_sun
from astral.sun import sun, time_at_elevation

# astral.moon.phase() counts the age of the moon from 0 (new) through 7 (first quarter), 14 (full) and 21 (last
# quarter) to 27.99: a 28-unit cycle, not the 29.53 days of a real lunation.
MOON_CYCLE = 28.0
# How many UTC dates of moonrises and moonsets the Now page gets, from the day before today: enough for the night
# after a page is built, and for a page that is opened some hours later.
MOON_EVENT_DAYS = 4


def sun_times(day: date, latitude: float, longitude: float) -> tuple[datetime, datetime]:
    """(sunrise, sunset) of a date at the place, as aware UTC datetimes."""
    times = sun(Observer(latitude=latitude, longitude=longitude), date=day, tzinfo=UTC)
    return times["sunrise"], times["sunset"]


def day_length(day: date, latitude: float, longitude: float) -> timedelta:
    sunrise, sunset = sun_times(day, latitude, longitude)
    return sunset - sunrise


def sun_summary(today: date, latitude: float, longitude: float) -> dict[str, Any]:
    """What the Now page shows about the sun on the local date `today`: the times (UTC), the day length in minutes,
    and how much longer (+) or shorter (−) the day is than yesterday, in whole minutes. The length of tomorrow's
    day too: after sunset the page shows the coming day, not the one that has ended. The two nights around today:
    the one that ends at today's sunrise (`last_night_length_min`, the page shows it before the sunrise) and the one
    that starts at today's sunset (`night_length_min`). A night is not 24 h minus a day: in December each day is
    about a minute shorter than the one before."""
    sunrise, sunset = sun_times(today, latitude, longitude)
    previous_sunset = sun_times(today - timedelta(days=1), latitude, longitude)[1]
    next_sunrise, next_sunset = sun_times(today + timedelta(days=1), latitude, longitude)
    length = sunset - sunrise
    change = length - day_length(today - timedelta(days=1), latitude, longitude)
    return {
        "sunrise": sunrise,
        "sunset": sunset,
        "next_sunrise": next_sunrise,
        "next_sunset": next_sunset,
        "day_length_min": round(length.total_seconds() / 60),
        "next_day_length_min": round((next_sunset - next_sunrise).total_seconds() / 60),
        "day_length_change_min": round(change.total_seconds() / 60),
        "last_night_length_min": round((sunrise - previous_sunset).total_seconds() / 60),
        "night_length_min": round((next_sunrise - sunset).total_seconds() / 60),
    }


# The sun card's background is one gradient strip for the day (dawn → dusk) and one for the night (dusk → dawn) that
# slide with the hour (design.css .sky-card). Where each sun event sits on the day strip (0 = dawn, 1 = dusk):
DAY_STRIP = (("dawn", 0.0), ("sunrise", 0.12), ("golden_end", 0.26), ("noon", 0.5), ("golden_start", 0.74),
             ("sunset", 0.88), ("dusk", 1.0))  # fmt: skip
GOLDEN_HOUR_ELEVATION = 6.0  # the golden hour: the sun up to 6° above the horizon
NAUTICAL = 12.0  # the sun 12° under the horizon: the end of the blue hour
NIGHT_GLOW = 0.30  # the night strip's rose glow at the horizon: strongest at dusk and dawn, none at midnight


def sun_events(day: date, latitude: float, longitude: float, timezone: str) -> dict[str, datetime]:
    """The sun events of a local date (aware UTC datetimes): dawn and dusk (6° under the horizon), the nautical ones
    (12°), sunrise, sunset, noon, and where the golden hour ends in the morning and starts in the evening.

    astral is asked in the local zone, so an event after local midnight but before UTC midnight (a June nautical dawn
    is about 23:30 UTC) belongs to the right date. Where the sun never reaches an angle (not in Kyiv, but astral
    raises ValueError then), the event is put between its neighbours."""
    observer, zone = Observer(latitude=latitude, longitude=longitude), ZoneInfo(timezone)
    times = sun(observer, date=day, tzinfo=zone)
    events = {name: times[name] for name in ("dawn", "sunrise", "noon", "sunset", "dusk")}
    try:
        events["nautical_dawn"] = astral_sun.dawn(observer, day, depression=NAUTICAL, tzinfo=zone)
        events["nautical_dusk"] = astral_sun.dusk(observer, day, depression=NAUTICAL, tzinfo=zone)
    except ValueError:
        events["nautical_dawn"], events["nautical_dusk"] = events["dawn"] - BLUE_HOUR, events["dusk"] + BLUE_HOUR
    try:
        events["golden_end"] = time_at_elevation(observer, GOLDEN_HOUR_ELEVATION, day, SunDirection.RISING, zone)
        events["golden_start"] = time_at_elevation(observer, GOLDEN_HOUR_ELEVATION, day, SunDirection.SETTING, zone)
    except ValueError:
        events["golden_end"] = events["sunrise"] + (events["noon"] - events["sunrise"]) / 2
        events["golden_start"] = events["noon"] + (events["sunset"] - events["noon"]) / 2
    return {name: moment.astimezone(UTC) for name, moment in events.items()}


BLUE_HOUR = timedelta(minutes=40)


def sky_marks(today: date, latitude: float, longitude: float, timezone: str) -> list[dict[str, Any]]:
    """The points of the sun card's background from the night before `today` to the sunrise after it.

    Each mark: its time (UTC), whether the night strip is shown from it on, where the day strip and the night strip
    are (0-1), and the night's horizon glow. Between two marks every number changes linearly, so the page (build.py,
    static/now.js) only interpolates. The card turns from day to night in the middle of the evening blue hour (dusk
    → nautical dusk) and back in the middle of the morning one: dark text by day and white text at night cannot
    both reach 4.5:1 on any colour, so the text turns at one moment (the design canvas, round Q, T3; user,
    2026-12-05). The night strip runs from dusk (0) to the next dawn (1), its middle is the darkest."""
    before, day, after = (sun_events(today + timedelta(days=n), latitude, longitude, timezone) for n in (-1, 0, 1))
    marks: list[dict[str, Any]] = []

    def mark(at: datetime, night: bool, day_pos: float, dusk: datetime, dawn: datetime) -> None:
        night_pos = min(1.0, max(0.0, (at - dusk) / (dawn - dusk)))
        marks.append({"time": at, "night": night, "day_pos": round(day_pos, 4), "night_pos": round(night_pos, 4),
                      "glow": round(NIGHT_GLOW * abs(2 * night_pos - 1), 3)})  # fmt: skip

    def night(evening: dict[str, datetime], morning: dict[str, datetime]) -> None:
        """From the middle of the evening blue hour to the middle of the morning one; the hidden day strip moves from
        its dusk end (1) to its dawn end (0), so it is in place when the card turns back to day."""
        dusk, dawn = evening["dusk"], morning["dawn"]
        to_night = dusk + (evening["nautical_dusk"] - dusk) / 2
        to_day = morning["nautical_dawn"] + (dawn - morning["nautical_dawn"]) / 2
        midnight = dusk + (dawn - dusk) / 2
        mark(to_night, True, 1.0, dusk, dawn)
        mark(midnight, True, (to_day - midnight) / (to_day - to_night), dusk, dawn)
        mark(to_day, False, 0.0, dusk, dawn)

    # By day the hidden night strip waits at the end of the night next to it: the dawn end before noon, the dusk end
    # after it.
    night(before, day)
    for name, pos in DAY_STRIP:
        mark(day[name], False, pos, *((before["dusk"], day["dawn"]) if pos < 0.5 else (day["dusk"], after["dawn"])))
    night(day, after)
    # After the next sunrise the page is a day old (static/now.js keeps its build-time values).
    for name, pos in DAY_STRIP[:2]:
        mark(after[name], False, pos, day["dusk"], after["dawn"])
    return marks


def is_daylight(moment: datetime, latitude: float, longitude: float, local_day: date) -> bool:
    """True between sunrise and sunset of `local_day` (the Kyiv date of `moment`)."""
    sunrise, sunset = sun_times(local_day, latitude, longitude)
    return sunrise <= moment < sunset


def moon_events(start: date, days: int, latitude: float, longitude: float) -> list[tuple[datetime, str]]:
    """The moonrises and moonsets on `days` UTC dates from `start`, in time order: [(time UTC, "rise" | "set")].

    The moon rises about 50 minutes later every day, so about once a month a date has no moonrise (or no moonset):
    astral raises ValueError for it, and that date simply adds one event less. astral can also return None (when its
    second try finds the event on the next date): that date adds one event less too, else sorted() would fail."""
    observer = Observer(latitude=latitude, longitude=longitude)
    events: list[tuple[datetime, str]] = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        for kind, event in (("rise", moon.moonrise), ("set", moon.moonset)):
            try:
                moment = event(observer, day, tzinfo=UTC)
            except ValueError:
                continue
            if moment is not None:
                events.append((moment, kind))
    return sorted(events)


def moon_age(at: datetime) -> float:
    """The age of the moon at a moment, on astral's 0–28 scale: astral gives it for a date (at 00:00 UTC), so take
    the share of the day between this date and the next one."""
    day = at.astimezone(UTC).date()
    start, end = moon.phase(day), moon.phase(day + timedelta(days=1))
    if end < start:  # a new moon in between
        end += MOON_CYCLE
    share = (at - datetime.combine(day, time(), UTC)) / timedelta(days=1)
    return (start + (end - start) * share) % MOON_CYCLE


def moon_summary(at: datetime, latitude: float, longitude: float) -> dict[str, Any]:
    """What the Now page shows about the moon at night: the moonrises and moonsets around `at`, the lit share of the
    disc in % and whether it is waxing (the lit side is on the right, as seen from Kyiv).

    Checked 2026-12-05 against the US Naval Observatory (aa.usno.navy.mil/api/rstt/oneday, coords 50.45, 30.52):
    moonrise and moonset to the minute on 5, 6, 12 and 20 Dec (e.g. 5 Dec 02:00 and 11:31 UTC); lit at 00:00 UTC
    11, 6, 11 and 82 % against USNO's 12, 6, 10 and 82 % (the time of day of USNO's figure is not checked)."""
    age = moon_age(at)
    lit = (1 - math.cos(2 * math.pi * age / MOON_CYCLE)) / 2
    start = at.astimezone(UTC).date() - timedelta(days=1)
    return {
        "events": moon_events(start, MOON_EVENT_DAYS, latitude, longitude),
        "lit_pct": round(lit * 100),
        "waxing": age < MOON_CYCLE / 2,
    }
