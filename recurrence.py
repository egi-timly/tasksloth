"""Date arithmetic for repeating tasks
"""

import calendar
from datetime import date, timedelta

from models import RepeatUnit

WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def parse_weekdays(text: str) -> list[int]:
    """"0,3" -> [0, 3] (Monday, Thursday)"""
    days = {int(part) for part in text.split(",") if part.strip().isdigit()}
    return sorted(d for d in days if 0 <= d <= 6)


def format_weekdays(days) -> str:
    return ",".join(str(d) for d in sorted(set(days)))


def add_months(start: date, months: int) -> date:
    """Month repetition logic"""
    year, month = divmod(start.month - 1 + months, 12)
    year += start.year
    month += 1
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


def next_occurrence(unit: RepeatUnit, every: int, weekdays: list[int], anchor: date, after: date) -> date:
    """First occurrence of the schedule that follows `after`"""
    every = max(1, every)

    if unit == RepeatUnit.week and weekdays:
        anchor_week = anchor - timedelta(days=anchor.weekday())
        day = max(after + timedelta(days=1), anchor)
        # Match weeks by modulo 7
        for _ in range(7 * every + 7):
            week = (day - timedelta(days=day.weekday()) - anchor_week).days // 7
            if week % every == 0 and day.weekday() in weekdays:
                return day
            day += timedelta(days=1)
        raise AssertionError("unreachable with a non-empty weekday list")

    if after < anchor:
        return anchor

    if unit in (RepeatUnit.day, RepeatUnit.week):
        step = every * (7 if unit == RepeatUnit.week else 1)
        return anchor + timedelta(days=((after - anchor).days // step + 1) * step)

    if unit in (RepeatUnit.month, RepeatUnit.year):
        months = every * (12 if unit == RepeatUnit.year else 1)
        elapsed = (after.year - anchor.year) * 12 + after.month - anchor.month
        k = max(0, elapsed // months - 1)
        while add_months(anchor, k * months) <= after:
            k += 1
        return add_months(anchor, k * months)

    raise ValueError(f"Not a repeating unit: {unit}")


def first_on(unit: RepeatUnit, every: int, day: int, today: date, month: int | None = None) -> tuple[date, date]:
    """Monthly/yearly schedule
    """
    every = max(1, every)
    step = every * (12 if unit == RepeatUnit.year else 1)
    year, first_month = today.year, month if unit == RepeatUnit.year else today.month

    def on(y: int, m: int) -> date:
        return date(y, m, min(day, calendar.monthrange(y, m)[1]))

    first = on(year, first_month)
    if first < today:
        first = add_months(date(year, first_month, 1), 12 if unit == RepeatUnit.year else 1)
        first = on(first.year, first.month)
    for k in range(8):  # a leap day, yearly, needs up to 4 steps back
        candidate = add_months(date(first.year, first.month, 1), -k * step)
        if calendar.monthrange(candidate.year, candidate.month)[1] >= day:
            return first, date(candidate.year, candidate.month, day)
    return first, first


def describe(unit: RepeatUnit, every: int, weekdays: list[int]) -> str:
    """Short label for recurrence in the task row"""
    if unit == RepeatUnit.none:
        return ""
    if unit == RepeatUnit.week and weekdays:
        days = ", ".join(WEEKDAY_NAMES[d] for d in weekdays)
        return days if every == 1 else f"{days}, every {every} weeks"
    if every == 1:
        return {"day": "Daily", "week": "Weekly", "month": "Monthly", "year": "Yearly"}[unit.value]
    return f"Every {every} {unit.value}s"


def short_date(day: date) -> str:
    """"Shortened date"""
    return f"{WEEKDAY_NAMES[day.weekday()]} {day.day} {calendar.month_abbr[day.month]}"
