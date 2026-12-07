"""Date helpers for the tools commands (pure)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Optional, Tuple


class DateError(ValueError):
    """Message is safe to show to users."""


def parse_date(text: str) -> date:
    t = text.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            continue
    raise DateError("Use a date like `2001-04-23` or `23/04/2001` (day first when using slashes).")


@dataclass
class Age:
    years: int
    months: int
    days: int
    total_days: int
    next_birthday_in: int


def age_on(born: date, today: date) -> Age:
    if born > today:
        raise DateError("That date is in the future.")
    years = today.year - born.year
    months = today.month - born.month
    days = today.day - born.day
    if days < 0:
        months -= 1
        prev_month = (today.month - 2) % 12 + 1
        prev_year = today.year if today.month > 1 else today.year - 1
        import calendar
        days += calendar.monthrange(prev_year, prev_month)[1]
    if months < 0:
        years -= 1
        months += 12
    from .birthdays import days_until
    return Age(years, months, days, (today - born).days, days_until(born.day, born.month, today))


def parse_datetime(text: str, tz: timezone = timezone.utc) -> datetime:
    t = text.strip()
    if re.fullmatch(r"\d{9,11}", t):
        return datetime.fromtimestamp(int(t), tz=timezone.utc)
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d/%m/%Y %H:%M", "%d/%m/%Y"):
        try:
            return datetime.strptime(t, fmt).replace(tzinfo=tz)
        except ValueError:
            continue
    raise DateError("Use `2025-12-31 18:30`, `31/12/2025 18:30`, a date alone, or a Unix timestamp.")


DISCORD_STYLES = {"t": "short time", "T": "long time", "d": "short date", "D": "long date", "f": "short date/time", "F": "full date/time", "R": "relative"}


def discord_stamps(dt: datetime) -> dict:
    epoch = int(dt.timestamp())
    return {style: f"<t:{epoch}:{style}>" for style in DISCORD_STYLES}


def snowflake_time(snowflake: int) -> datetime:
    if not 0 < snowflake < 2 ** 63:
        raise DateError("That isn't a valid Discord ID.")
    return datetime.fromtimestamp(((snowflake >> 22) + 1420070400000) / 1000, tz=timezone.utc)


def days_between(a: date, b: date) -> int:
    return (b - a).days


# ---- calendar and astronomy helpers -------------------------------------------------
import calendar as _calendar
import math as _math

_ZODIAC = [(1, 20, "Aquarius ♒"), (2, 19, "Pisces ♓"), (3, 21, "Aries ♈"), (4, 20, "Taurus ♉"), (5, 21, "Gemini ♊"), (6, 21, "Cancer ♋"),
           (7, 23, "Leo ♌"), (8, 23, "Virgo ♍"), (9, 23, "Libra ♎"), (10, 23, "Scorpio ♏"), (11, 22, "Sagittarius ♐"), (12, 22, "Capricorn ♑")]
_CHINESE = ["Rat", "Ox", "Tiger", "Rabbit", "Dragon", "Snake", "Horse", "Goat", "Monkey", "Rooster", "Dog", "Pig"]
SYNODIC_MONTH = 29.530588853


def zodiac_sign(day: int, month: int) -> str:
    """Western sun sign by calendar date (for entertainment)."""
    if not 1 <= month <= 12 or not 1 <= day <= _calendar.monthrange(2024, month)[1]:
        raise DateError("That date doesn't exist.")
    sign = "Capricorn ♑"  # 1 January to 19 January
    for m, d, name in _ZODIAC:
        if (month, day) >= (m, d):
            sign = name
    return sign


def chinese_zodiac(year: int) -> str:
    """Animal of the Chinese zodiac by calendar year (the real year changes at Lunar New Year, in January or February)."""
    if not 1 <= year <= 9999:
        raise DateError("Use a year from 1 to 9999.")
    return _CHINESE[(year - 4) % 12]


def moon_phase(day: date) -> Tuple[str, float, float]:
    """(phase name, illuminated fraction 0-1, age in days) using the mean synodic month from the 6 Jan 2000 new moon."""
    ref = datetime(2000, 1, 6, 18, 14, tzinfo=timezone.utc)
    noon = datetime(day.year, day.month, day.day, 12, tzinfo=timezone.utc)
    age = ((noon - ref).total_seconds() / 86400) % SYNODIC_MONTH
    illum = (1 - _math.cos(2 * _math.pi * age / SYNODIC_MONTH)) / 2
    bands = [(1.84566, "New Moon 🌑"), (5.53699, "Waxing Crescent 🌒"), (9.22831, "First Quarter 🌓"), (12.91963, "Waxing Gibbous 🌔"),
             (16.61096, "Full Moon 🌕"), (20.30228, "Waning Gibbous 🌖"), (23.99361, "Last Quarter 🌗"), (27.68493, "Waning Crescent 🌘")]
    name = next((n for limit, n in bands if age < limit), "New Moon 🌑")
    return name, illum, age


def is_leap(year: int) -> bool:
    return _calendar.isleap(year)
