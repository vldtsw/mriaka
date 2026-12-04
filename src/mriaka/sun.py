"""Sunrise and sunset for the city, computed (astral: the NOAA solar equations), not downloaded.

They are astronomy, not weather: no source is needed, and the values match Open-Meteo's `daily=sunrise,sunset` to
the minute (checked 2026-12-04: 05:40 and 13:55 UTC at Open-Meteo's grid point, astral 05:40:36 and 13:55:30).
"""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from astral import Observer, moon
from astral.sun import sun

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
    and how much longer (+) or shorter (−) the day is than yesterday, in whole minutes."""
    sunrise, sunset = sun_times(today, latitude, longitude)
    next_sunrise, _ = sun_times(today + timedelta(days=1), latitude, longitude)
    length = sunset - sunrise
    change = length - day_length(today - timedelta(days=1), latitude, longitude)
    return {
        "sunrise": sunrise,
        "sunset": sunset,
        "next_sunrise": next_sunrise,
        "day_length_min": round(length.total_seconds() / 60),
        "day_length_change_min": round(change.total_seconds() / 60),
    }


def is_daylight(moment: datetime, latitude: float, longitude: float, local_day: date) -> bool:
    """True between sunrise and sunset of `local_day` (the Kyiv date of `moment`)."""
    sunrise, sunset = sun_times(local_day, latitude, longitude)
    return sunrise <= moment < sunset


def moon_events(start: date, days: int, latitude: float, longitude: float) -> list[tuple[datetime, str]]:
    """The moonrises and moonsets on `days` UTC dates from `start`, in time order: [(time UTC, "rise" | "set")].

    The moon rises about 50 minutes later every day, so about once a month a date has no moonrise (or no moonset):
    astral raises ValueError for it, and that date simply adds one event less."""
    observer = Observer(latitude=latitude, longitude=longitude)
    events = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        for kind, event in (("rise", moon.moonrise), ("set", moon.moonset)):
            try:
                events.append((event(observer, day, tzinfo=UTC), kind))
            except ValueError:
                continue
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
