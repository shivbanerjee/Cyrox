"""Birthday parsing and date maths (pure)."""
from __future__ import annotations

import calendar
import re
from datetime import date
from typing import Optional, Tuple

MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})


class BirthdayError(ValueError):
    """Message is safe to show to users."""


def parse_birthday(text: str) -> Tuple[int, int]:
    """Accepts '25/12', '25-12', '25 Dec', 'Dec 25', 'December 25'. Day comes before month for numbers. Returns (day, month)."""
    t = text.strip().lower().replace(",", " ")
    day = month = None
    m = re.fullmatch(r"(\d{1,2})\s*[/.\-]\s*(\d{1,2})", t)
    if m:
        day, month = int(m.group(1)), int(m.group(2))
    else:
        m = re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]+)", t)
        if m and m.group(2) in MONTHS:
            day, month = int(m.group(1)), MONTHS[m.group(2)]
        else:
            m = re.fullmatch(r"([a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?", t)
            if m and m.group(1) in MONTHS:
                day, month = int(m.group(2)), MONTHS[m.group(1)]
    if day is None or month is None:
        raise BirthdayError("Use a format like `25/12`, `25 Dec` or `December 25`.")
    if not 1 <= month <= 12 or not 1 <= day <= calendar.monthrange(2024, month)[1]:  # 2024 is a leap year, so 29 Feb is allowed
        raise BirthdayError("That date doesn't exist.")
    return day, month


def next_occurrence(day: int, month: int, today: date) -> date:
    for year in (today.year, today.year + 1, today.year + 2, today.year + 3, today.year + 4):
        try:
            candidate = date(year, month, day)
        except ValueError:  # 29 Feb in a non-leap year
            continue
        if candidate >= today:
            return candidate
    raise BirthdayError("No upcoming date found.")


def days_until(day: int, month: int, today: date) -> int:
    return (next_occurrence(day, month, today) - today).days


def format_birthday(day: int, month: int) -> str:
    return f"{day} {calendar.month_name[month]}"


def is_birthday_today(day: int, month: int, today: date) -> bool:
    if (day, month) == (29, 2) and not calendar.isleap(today.year):
        return (today.day, today.month) == (28, 2)
    return (today.day, today.month) == (day, month)
