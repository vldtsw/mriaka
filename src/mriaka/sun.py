"""Sunrise and sunset for the city, computed (astral: the NOAA solar equations), not downloaded.

They are astronomy, not weather: no source is needed, and the values match Open-Meteo's `daily=sunrise,sunset` to
the minute (checked 2026-12-04: 05:40 and 13:55 UTC at Open-Meteo's grid point, astral 05:40:36 and 13:55:30).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

from astral import Observer
from astral.sun import sun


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
