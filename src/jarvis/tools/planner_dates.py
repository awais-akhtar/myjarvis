"""Spoken dates, clock times and durations read by rules, with the clock passed in so tests can fix "now".

Every function is pure. A weekday name means its next occurrence after today ("friday" said on a Friday is
a week away); say "today" for today. A bare "at 10" is taken as 10:00 because the speaker named the hour on
a 24-hour clock; "at 3" alone is 03:00, so people should say "3 pm", and the tools echo the parsed time back.
"""
import re
from datetime import date, datetime, time, timedelta

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_DAY = re.compile(r"\b(today|tomorrow|(?:next |this |on )?(" + "|".join(WEEKDAYS) + r")|in (\d{1,3}) days?|"
                  r"\d{4}-\d{2}-\d{2})\b", re.I)
_CLOCK = re.compile(r"\b(?:at )?(\d{1,2})(?:[:.](\d{2}))? ?(a\.?m\.?|p\.?m\.?)\b|\b(?:at )?(\d{1,2}):(\d{2})\b|"
                    r"\bat (\d{1,2})\b|\b(noon|midnight)\b", re.I)
_LENGTH = re.compile(r"\b(?:for )?(an?|\d{1,3}(?:\.\d)?) ?(hours?|hrs?|minutes?|mins?)\b(?: and a half)?", re.I)


def parse_day(text: str, today: date) -> date | None:
    """The date named in ``text``, or None."""
    found = _DAY.search(text)
    if not found:
        return None
    word = found[1].lower()
    if word == "today":
        return today
    if word == "tomorrow":
        return today + timedelta(days=1)
    if found[3]:
        return today + timedelta(days=int(found[3]))
    if found[2]:
        ahead = (WEEKDAYS.index(found[2].lower()) - today.weekday()) % 7 or 7
        return today + timedelta(days=ahead)
    try:
        return date.fromisoformat(word)
    except ValueError:
        return None


def parse_clock(text: str) -> time | None:
    """The time of day named in ``text``, or None."""
    found = _CLOCK.search(text)
    if not found:
        return None
    if found[7]:
        return time(12 if found[7].lower() == "noon" else 0)
    if found[1]:
        hour, minute = int(found[1]), int(found[2] or 0)
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if found[3][0].lower() == "p" else 0)
    elif found[4]:
        hour, minute = int(found[4]), int(found[5])
    else:
        hour, minute = int(found[6]), 0
    return time(hour, minute) if hour <= 23 and minute <= 59 else None


def parse_minutes(text: str, default: int = 60) -> int:
    """A length such as "1 hour", "45 minutes" or "an hour and a half"; ``default`` when none is named."""
    found = _LENGTH.search(text)
    if not found:
        return default
    amount = 1.0 if found[1].lower() in ("a", "an") else float(found[1])
    if found[2].lower().startswith("h"):
        amount *= 60
        if found[0].lower().endswith("and a half"):
            amount += 30
    return max(1, min(int(amount), 24 * 60))


def parse_when(text: str, now: datetime, default_clock: time | None = None) -> datetime | None:
    """A date and time together. A clock alone means its next occurrence; a day alone needs ``default_clock``."""
    day, clock = parse_day(text, now.date()), parse_clock(text) or default_clock
    if clock is None:
        return None
    if day is None:
        moment = datetime.combine(now.date(), clock)
        return moment if moment > now else moment + timedelta(days=1)
    return datetime.combine(day, clock)
