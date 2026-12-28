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
    and how much longer (+) or shorter (−) the day is than yesterday, and will be in 7 days than today, in seconds.
    The length of tomorrow's day too: after sunset the page shows the coming day, not the one that has ended. The two
    nights around today: the one that ends at today's sunrise (`last_night_length_min`, the page shows it before the
    sunrise) and the one that starts at today's sunset (`night_length_min`). A night is not 24 h minus a day: in
    December each day is about a minute shorter than the one before."""
    sunrise, sunset = sun_times(today, latitude, longitude)
    previous_sunset = sun_times(today - timedelta(days=1), latitude, longitude)[1]
    next_sunrise, next_sunset = sun_times(today + timedelta(days=1), latitude, longitude)
    length = sunset - sunrise
    change = length - day_length(today - timedelta(days=1), latitude, longitude)
    week_change = day_length(today + timedelta(days=7), latitude, longitude) - length
    return {
        "sunrise": sunrise,
        "sunset": sunset,
        "next_sunrise": next_sunrise,
        "next_sunset": next_sunset,
        "day_length_min": round(length.total_seconds() / 60),
        "next_day_length_min": round((next_sunset - next_sunrise).total_seconds() / 60),
        "day_length_change_s": round(change.total_seconds()),
        "week_change_s": round(week_change.total_seconds()),
        "last_night_length_min": round((sunrise - previous_sunset).total_seconds() / 60),
        "night_length_min": round((next_sunrise - sunset).total_seconds() / 60),
        "year": year_of_days(today, latitude, longitude),
        "year_marks": season_marks(today - timedelta(days=YEAR_HALF_DAYS), today + timedelta(days=YEAR_HALF_DAYS + 1)),
    }


# The opened sun card's curve of the day's length over the year (round DA9, user 2026-12-17): half a year each side
# of today, a point every 3 days (122 points: smooth at the card's 340 px, small in now.json).
YEAR_HALF_DAYS, YEAR_STEP_DAYS = 183, 3


def year_of_days(today: date, latitude: float, longitude: float) -> list[dict[str, Any]]:
    """The day's length in minutes around the year, today in the middle: [{"date": "2026-06-16", "min": 989}, ...]."""
    days = (today + timedelta(days=d) for d in range(-YEAR_HALF_DAYS, YEAR_HALF_DAYS + 1, YEAR_STEP_DAYS))
    return [
        {"date": d.isoformat(), "min": round(day_length(d, latitude, longitude).total_seconds() / 60)} for d in days
    ]


# The marks on that curve (user, 2026-12-17): the solstices and the equinoxes, when the sun's apparent longitude is
# 270°, 0°, 90° and 180° (astral's NOAA equations: the December solstice of 2026 at 20:49 UTC, the New Zealand
# Nautical Almanac 20:50), and the Earth's nearest and farthest point from the Sun. Those two come from Meeus
# (Astronomical Algorithms, ch. 38, with the terms for the Moon): astral's distance has no Moon and missed the
# aphelion of 2026 by 32 h; Meeus is within 4 h of the published times (perihelion 2027 at 06:21 UTC, published 02:33;
# aphelion 2026 15:03, published 17:30; aphelion 2027 03:43, published 05:06; checked 2026-12-17 on EarthSky and
# sterngucker.de), so the page gives their date only.
SEASONS = ((270.0, "december_solstice"), (0.0, "march_equinox"), (90.0, "june_solstice"), (180.0, "september_equinox"))
AU_MILLION_KM = 149.5978707


def _julian_century(at: datetime) -> float:
    return float(astral_sun.julianday_to_juliancentury(astral_sun.julianday(at)))


def _sun_longitude(at: datetime) -> float:
    return float(astral_sun.sun_apparent_long(_julian_century(at))) % 360


def _apsis(k: float) -> datetime:
    """Meeus 38.1 with the Earth's corrections: the perihelion for a whole k (k = 26: January 2026), the aphelion for
    k + 0.5. The result is in TT, about 69 s ahead of UTC."""
    jde = 2451547.507 + 365.2596358 * k + 0.0000000156 * k * k
    a = [328.41 + 132.788585 * k, 316.13 + 584.903153 * k, 346.20 + 450.380738 * k, 136.95 + 659.306737 * k,
         249.52 + 329.653368 * k]  # fmt: skip
    sin = [math.sin(math.radians(x)) for x in a]
    if k == int(k):
        jde += 1.278 * sin[0] - 0.055 * sin[1] - 0.091 * sin[2] - 0.056 * sin[3] - 0.045 * sin[4]
    else:
        jde += -1.352 * sin[0] + 0.061 * sin[1] + 0.062 * sin[2] + 0.029 * sin[3] + 0.031 * sin[4]
    return datetime(2000, 1, 1, 12, tzinfo=UTC) + timedelta(days=jde - 2451545.0, seconds=-69)


def season_marks(start: date, end: date) -> list[dict[str, Any]]:
    """The solstices, the equinoxes, the perihelion and the aphelion from `start` to `end`, in time order:
    [{"kind": "december_solstice", "time": <UTC>, "distance_mkm": None}, ...]; `distance_mkm` is the Earth–Sun
    distance in million km for the perihelion and the aphelion."""
    marks: list[dict[str, Any]] = []
    first = datetime.combine(start, time(), UTC)
    last = datetime.combine(end, time(), UTC)
    at, before = first, _sun_longitude(first)
    while at < last:
        step = at + timedelta(hours=6)
        now = _sun_longitude(step)
        for degrees, kind in SEASONS:
            if (before - degrees) % 360 > 300 and (now - degrees) % 360 < 60:
                lo, hi = at, step
                while hi - lo > timedelta(minutes=1):
                    mid = lo + (hi - lo) / 2
                    lo, hi = (mid, hi) if (_sun_longitude(mid) - degrees) % 360 > 180 else (lo, mid)
                marks.append({"kind": kind, "time": hi, "distance_mkm": None})
        at, before = step, now
    for year in range(start.year - 1, end.year + 1):
        for k, kind in ((year - 2000.0, "perihelion"), (year - 2000.0 + 0.5, "aphelion")):
            moment = _apsis(k)
            if first <= moment < last:
                distance = float(astral_sun.sun_rad_vector(_julian_century(moment))) * AU_MILLION_KM
                marks.append({"kind": kind, "time": moment, "distance_mkm": round(distance, 1)})
    return sorted(marks, key=lambda m: m["time"])


# The sun card's background is one gradient strip for the day (sunrise → sunset) and one for the night (sunset →
# sunrise) that slide with the hour (design.css .sky-card); the card shows the quarter of a strip around the point.
# Where each sun event sits on the day strip (0 and 1 its ends):
DAY_STRIP = (("sunrise", 0.12), ("golden_end", 0.26), ("noon", 0.5), ("golden_start", 0.74), ("sunset", 0.88))
# ... and on the night strip: the twilight in its first and last quarter, so its colours pass through the card in the
# hour after the sunset and before the sunrise, and the deep night (the strip's middle) at the solar midnight.
EVENING_STRIP = (("sunset", 0.125), ("dusk", 0.25), ("nautical_dusk", 0.375))
MORNING_STRIP = (("nautical_dawn", 0.625), ("dawn", 0.75), ("sunrise", 0.875))
GOLDEN_HOUR_ELEVATION = 6.0  # the golden hour: the sun up to 6° above the horizon
NAUTICAL = 12.0  # the sun 12° under the horizon: the end of the blue hour
NIGHT_GLOW = 0.30  # the night strip's rose glow at the horizon: strongest at its ends, none at midnight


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
    static/now.js) only interpolates. The night is the sun under the horizon, as everywhere on Now (the weather
    block, the hours; user, 2026-12-18): the card turns at the sunset and the sunrise, and the twilight is the colour
    of the night strip's ends, not a later switch. Dark text by day and white text at night cannot both reach 4.5:1
    on any colour, so the text turns at that one moment (the design canvas, round Q)."""
    before, day, after = (sun_events(today + timedelta(days=n), latitude, longitude, timezone) for n in (-1, 0, 1))
    marks: list[dict[str, Any]] = []
    day_start, day_end = DAY_STRIP[0][1], DAY_STRIP[-1][1]

    def mark(at: datetime, night: bool, day_pos: float, night_pos: float) -> None:
        marks.append({"time": at, "night": night, "day_pos": round(day_pos, 4), "night_pos": round(night_pos, 4),
                      "glow": round(NIGHT_GLOW * abs(2 * night_pos - 1), 3)})  # fmt: skip

    def night(evening: dict[str, datetime], morning: dict[str, datetime]) -> None:
        """From the sunset to the last mark before the sunrise; the hidden day strip moves from its sunset end back
        to its sunrise end, so it is in place when the card turns back to day."""
        start, end = evening["sunset"], morning["sunrise"]
        points = [(evening[name], pos) for name, pos in EVENING_STRIP] + [(start + (end - start) / 2, 0.5)]
        points += [(morning[name], pos) for name, pos in MORNING_STRIP[:-1]]
        for at, pos in points:
            mark(at, True, day_end - (day_end - day_start) * ((at - start) / (end - start)), pos)

    # By day the hidden night strip waits at the end of the night next to it: the sunrise end before noon, the sunset
    # end after it.
    night(before, day)
    for name, pos in DAY_STRIP[:-1]:  # the night's first mark is the sunset
        mark(day[name], False, pos, MORNING_STRIP[-1][1] if pos < 0.5 else EVENING_STRIP[0][1])
    night(day, after)
    # After the next sunrise the page is a day old (static/now.js keeps its build-time values).
    for name, pos in DAY_STRIP[:2]:
        mark(after[name], False, pos, MORNING_STRIP[-1][1])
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


# The sums of Meeus, "Astronomical Algorithms" (2nd ed.), chapter 49, for the true new and full moon: each term is
# (coefficient in days, power of E, multipliers of M, M', F, Ω). The 14 planetary terms (each < 0.0004 days) are
# left out: they move a phase by about a minute at most.
_NEW_MOON_TERMS = (
    (-0.40720, 0, 0, 1, 0, 0), (0.17241, 1, 1, 0, 0, 0), (0.01608, 0, 0, 2, 0, 0), (0.01039, 0, 0, 0, 2, 0),
    (0.00739, 1, -1, 1, 0, 0), (-0.00514, 1, 1, 1, 0, 0), (0.00208, 2, 2, 0, 0, 0), (-0.00111, 0, 0, 1, -2, 0),
    (-0.00057, 0, 0, 1, 2, 0), (0.00056, 1, 1, 2, 0, 0), (-0.00042, 0, 0, 3, 0, 0), (0.00042, 1, 1, 0, 2, 0),
    (0.00038, 1, 1, 0, -2, 0), (-0.00024, 1, -1, 2, 0, 0), (-0.00017, 0, 0, 0, 0, 1), (-0.00007, 0, 2, 1, 0, 0),
    (0.00004, 0, 0, 2, -2, 0), (0.00004, 0, 3, 0, 0, 0), (0.00003, 0, 1, 1, -2, 0), (0.00003, 0, 0, 2, 2, 0),
    (-0.00003, 0, 1, 1, 2, 0), (0.00003, 0, -1, 1, 2, 0), (-0.00002, 0, -1, 1, -2, 0), (-0.00002, 0, 1, 3, 0, 0),
    (0.00002, 0, 0, 4, 0, 0),
)  # fmt: skip
_FULL_MOON_TERMS = (
    (-0.40614, 0, 0, 1, 0, 0), (0.17302, 1, 1, 0, 0, 0), (0.01614, 0, 0, 2, 0, 0), (0.01043, 0, 0, 0, 2, 0),
    (0.00734, 1, -1, 1, 0, 0), (-0.00515, 1, 1, 1, 0, 0), (0.00209, 2, 2, 0, 0, 0), (-0.00111, 0, 0, 1, -2, 0),
    (-0.00057, 0, 0, 1, 2, 0), (0.00056, 1, 1, 2, 0, 0), (-0.00042, 0, 0, 3, 0, 0), (0.00042, 1, 1, 0, 2, 0),
    (0.00038, 1, 1, 0, -2, 0), (-0.00024, 1, -1, 2, 0, 0), (-0.00017, 0, 0, 0, 0, 1), (-0.00007, 0, 2, 1, 0, 0),
    (0.00004, 0, 0, 2, -2, 0), (0.00004, 0, 3, 0, 0, 0), (0.00003, 0, 1, 1, -2, 0), (0.00003, 0, 0, 2, 2, 0),
    (-0.00003, 0, 1, 1, 2, 0), (0.00003, 0, -1, 1, 2, 0), (-0.00002, 0, -1, 1, -2, 0), (-0.00002, 0, 1, 3, 0, 0),
    (0.00002, 0, 0, 4, 0, 0),
)  # fmt: skip
_J2000 = datetime(2000, 1, 1, 12, tzinfo=UTC)  # Julian day 2451545.0
# A full or new moon is named on the page from this long before its moment to this long after it.
MOON_PHASE_NAME_HOURS = 12
# A quarter is named while the lit share is this close to 50 %: it changes by about 12 % a day there, so this is
# about the same ±12 hours.
MOON_QUARTER_LIT_PCT = 6


def moon_phase_time(k: float) -> datetime:
    """The moment of the true new moon (k whole) or full moon (k + 0.5) number k since the new moon of 6 Jan 2000
    (Meeus, chapter 49). Meeus gives the time in TT; UT is about 70 s earlier, left out (the page shows a date)."""
    t = k / 1236.85
    jde = 2451550.09766 + 29.530588861 * k + 0.00015437 * t**2 - 0.000000150 * t**3 + 0.00000000073 * t**4
    e = 1 - 0.002516 * t - 0.0000074 * t**2
    m = math.radians(2.5534 + 29.10535670 * k - 0.0000014 * t**2 - 0.00000011 * t**3)
    m1 = math.radians(201.5643 + 385.81693528 * k + 0.0107582 * t**2 + 0.00001238 * t**3 - 0.000000058 * t**4)
    f = math.radians(160.7108 + 390.67050284 * k - 0.0016118 * t**2 - 0.00000227 * t**3 + 0.000000011 * t**4)
    omega = math.radians(124.7746 - 1.56375588 * k + 0.0020672 * t**2 + 0.00000215 * t**3)
    terms = _FULL_MOON_TERMS if k % 1 else _NEW_MOON_TERMS
    jde += sum(c * e**pe * math.sin(a * m + b * m1 + g * f + o * omega) for c, pe, a, b, g, o in terms)
    return _J2000 + timedelta(days=jde - 2451545.0)


def moon_phases_around(at: datetime) -> dict[str, datetime]:
    """The full and new moons just before and just after a moment: `last_new`, `next_new`, `last_full`, `next_full`."""
    k0 = math.floor((at - _J2000) / timedelta(days=29.530588861)) - 1
    news = [moon_phase_time(k) for k in range(k0, k0 + 4)]
    fulls = [moon_phase_time(k + 0.5) for k in range(k0, k0 + 4)]
    return {
        "last_new": max(t for t in news if t <= at),
        "next_new": min(t for t in news if t > at),
        "last_full": max(t for t in fulls if t <= at),
        "next_full": min(t for t in fulls if t > at),
    }


def moon_phase_name(at: datetime, lit_pct: int, phases: dict[str, datetime]) -> str:
    """The phase's name at a moment: "Full moon" or "New moon" within MOON_PHASE_NAME_HOURS of that moment,
    "First quarter" or "Last quarter" while the lit share is near 50 %, else a waxing or waning crescent or gibbous
    moon. Waxing = the next full moon comes before the next new moon."""
    window = timedelta(hours=MOON_PHASE_NAME_HOURS)
    for kind in ("full", "new"):
        if min(at - phases[f"last_{kind}"], phases[f"next_{kind}"] - at) <= window:
            return f"{kind.capitalize()} moon"
    waxing = phases["next_full"] < phases["next_new"]
    if abs(lit_pct - 50) <= MOON_QUARTER_LIT_PCT:
        return "First quarter" if waxing else "Last quarter"
    return f"{'Waxing' if waxing else 'Waning'} {'crescent' if lit_pct < 50 else 'gibbous'}"


def moon_summary(at: datetime, latitude: float, longitude: float) -> dict[str, Any]:
    """What the Now page shows about the moon: the moonrises and moonsets around `at`, the lit share of the disc in %,
    whether it is waxing (the lit side is on the right, as seen from Kyiv), the phase's name and the next full and
    new moon.

    Checked 2026-12-05 against the US Naval Observatory (aa.usno.navy.mil/api/rstt/oneday, coords 50.45, 30.52):
    moonrise and moonset to the minute on 5, 6, 12 and 20 Dec (e.g. 5 Dec 02:00 and 11:31 UTC); lit at 00:00 UTC
    11, 6, 11 and 82 % against USNO's 12, 6, 10 and 82 % (the time of day of USNO's figure is not checked).
    The full and new moons come from Meeus, not from astral's age: astral put the full moon of 24 Dec 2026 at
    23 Dec 17:00 UTC and the new moon of 7 Jan 2027 at 08:00 UTC, 8 and 12 hours early (USNO
    aa.usno.navy.mil/api/moon/phases/date: 24 Dec 01:28 and 7 Jan 20:24 UTC), a day off in Kyiv for the full moon.
    Meeus against that USNO list, the 30 new and full moons of 2026 and 2027 (checked 2026-12-15): at most 2.7 min
    apart. So `waxing` comes from them too; the lit share stays astral's (checked above)."""
    age = moon_age(at)
    lit_pct = round((1 - math.cos(2 * math.pi * age / MOON_CYCLE)) / 2 * 100)
    phases = moon_phases_around(at)
    start = at.astimezone(UTC).date() - timedelta(days=1)
    return {
        "events": moon_events(start, MOON_EVENT_DAYS, latitude, longitude),
        "lit_pct": lit_pct,
        "waxing": phases["next_full"] < phases["next_new"],
        "phase": moon_phase_name(at, lit_pct, phases),
        "next_full": phases["next_full"],
        "next_new": phases["next_new"],
    }
