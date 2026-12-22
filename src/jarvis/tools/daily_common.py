"""Small shared helpers for the everyday skill packs: reading numbers and dates, and the replies they give."""

from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta

NUMBER_TEXT = r"(?:\d{1,3}(?:,\d{3})+(?!\d)|\d+)(?:\.\d+)?|\.\d+"  # 1,234.5 but not the commas of "3,5,10"
_NUMBER = re.compile(rf"-?(?:{NUMBER_TEXT})")
_WORDS = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
    "hundred": 100,
    "half": 0.5,
}
MONTHS = [
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
]
_MONTH_AT = {name: number for number, name in enumerate(MONTHS, 1)}
_MONTH_AT |= {name[:3]: number for number, name in enumerate(MONTHS, 1)}
_MONTH_AT["sept"] = 9
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


_PRIVATE = re.compile(
    r"\b(?:pass ?words?|pass ?codes?|passphrase|passwd|pwd|cvv|cvc|otp|secret(?! santa)|token|api ?keys?|"
    r"private key|security code|recovery (?:code|phrase)|seed phrase|social security|ssn)\b|"
    r"\b(?:(?:alarm|door|gate|safe|lock|locker|entry|access|unlock)\s+(?:code|combination|combo)|"
    r"wi-?fi\s+(?:key|pass\w*|code)|sort code|correct horse battery staple|"
    r"pin\s*(?:number|code|no\b|#)|pin\b(?:\s+(?:is|was|=|:))?\W{0,3}\d|"
    r"(?:account|acct|routing|iban)\b(?:\s+(?:number|no|num|#))?\W{0,3}\d|"
    r"passport\s+(?:number|no|num|#)\W{0,3}[a-z]{0,2}\d|"
    r"log ?(?:in|on)\b\s*(?:is\b|[:=])|log ?(?:in|on)\b\W+(?:\w+\W+){0,3}?\S*(?:\d|[@$!#])\S*)"
    r"|\b\d{3}-\d{2}-\d{4}\b|\bp[a@4][s5$]{2}w[o0]rd",
    re.I)
_CARD_LIKE = re.compile(r"\d(?:[ .-]?\d){12,18}")


def _luhn(digits: str) -> bool:
    total = 0
    for place, char in enumerate(reversed(digits)):
        value = int(char)
        if place % 2:
            value = value * 2 - 9 if value > 4 else value * 2
        total += value
    return total % 10 == 0


def looks_private(text: str, cards: bool = True) -> bool:
    """Whether text mentions a password, code or card number: such things are never stored by the everyday skills.

    A long run of digits only counts as a card when it passes the card check digit (so phone numbers and book
    numbers are fine); cards=False leaves that rule out for fields that hold phone numbers and web addresses.
    """
    said = str(text)
    if _PRIVATE.search(said):
        return True
    if cards:
        for found in _CARD_LIKE.finditer(said):
            digits = re.sub(r"\D", "", found[0])
            before = said[max(0, found.start() - 8): found.start()].lower()
            if 13 <= len(digits) <= 19 and digits[0] != "0" and _luhn(digits) and "isbn" not in before:
                return True
    return False


def plural(count: int, word: str, many: str = "") -> str:
    """"1 entry", "2 entries": the count with the right form of the word."""
    return f"{count} {word if count == 1 else (many or word + 's')}"


MAX_SAY = 320


def shorten(text, limit: int = 60) -> str:
    """text cut to limit characters with "..." when it was longer, so one huge value cannot flood a reply."""
    said = str(text)
    return said if len(said) <= limit else said[: max(1, limit - 3)].rstrip() + "..."


def units(value: float, word: str) -> str:
    """"1 hour", "2 hours", "1.5 hours": a number with the right form of the word."""
    return f"{fmt(value)} {word if value == 1 else word + 's'}"


def reply(say: str, verified: bool = True) -> dict:
    return {"say": shorten(say, MAX_SAY), "verified": verified}


def no(say: str) -> dict:
    return reply(say, False)


def num(text, name: str = "number") -> float:
    """A number from "1,200.50", "$80", "15%" or "twenty"; ValueError naming what was missing otherwise."""
    if isinstance(text, (int, float)):
        return float(text)
    cleaned = str(text).strip().lower().replace("$", "").replace("%", "")
    cleaned = cleaned.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")  # minus and long dashes
    found = _NUMBER.search(cleaned)
    if found:
        if re.match(r"e[+-]?\d|:\d", cleaned[found.end():]):  # "1e5" and "7:30" are not plain numbers
            raise ValueError(f"I need {name} as a plain number, without an exponent or a time")
        return _finite(found[0])
    if cleaned in _WORDS:
        return float(_WORDS[cleaned])
    raise ValueError(f"I need {name} as a number")


def numbers(text: str) -> list[float]:
    """Every number in a sentence, in order: "3, 5 and 10.5" gives [3, 5, 10.5]."""
    return [_finite(n) for n in _NUMBER.findall(str(text))]


def _finite(text: str) -> float:
    """float("1,200") is 1200.0; a number too long to hold (400 nines) is refused, not turned into infinity."""
    value = float(text.replace(",", ""))
    if not math.isfinite(value):
        raise ValueError("that number is too large for me")
    return value


def whole(value, default: int, low: int, high: int) -> int:
    """A count from text, kept between low and high: "inf" is just the most allowed, "abc" is a ValueError."""
    try:
        number = float(value or default)
    except (TypeError, ValueError):
        raise ValueError("I need that as a number") from None
    if math.isnan(number):
        raise ValueError("I need that as a number")
    return int(max(low, min(number, high)))


def fmt(value: float, places: int = 2) -> str:
    """12.0 -> "12", 1234.5 -> "1,234.5", 0.3333333 -> "0.33"."""
    text = f"{round(value, places) + 0.0:,.{places}f}"  # + 0.0 turns -0.0 into 0.0
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def money(value: float) -> str:
    return f"{value:,.2f}"


def parse_date(text: str, today: date | None = None) -> date:
    """A date from "2026-03-14", "14 March 1990", "march 14 1990", "14/03/1990" (day first), "today", "tomorrow"."""
    today = today or date.today()
    said = str(text).strip().lower().replace(",", " ")
    said = re.sub(r"(\d)(?:st|nd|rd|th)\b", r"\1", said)
    said = re.sub(r"\s+", " ", said)
    if said in ("today", "now"):
        return today
    if said == "tomorrow":
        return today + timedelta(days=1)
    if said == "yesterday":
        return today - timedelta(days=1)
    if found := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", said):
        return date(int(found[1]), int(found[2]), int(found[3]))
    if found := re.fullmatch(r"(\d{1,2})[/.](\d{1,2})[/.](\d{4})", said):
        return date(int(found[3]), int(found[2]), int(found[1]))
    if found := re.fullmatch(r"(\d{1,2}) ([a-z]{3,9}) (\d{4})", said):
        return date(int(found[3]), _month(found[2]), int(found[1]))
    if found := re.fullmatch(r"([a-z]{3,9}) (\d{1,2}) (\d{4})", said):
        return date(int(found[3]), _month(found[1]), int(found[2]))
    if found := re.fullmatch(r"(\d{1,2}) ([a-z]{3,9})", said):
        return _this_year(_month(found[2]), int(found[1]), today)
    if found := re.fullmatch(r"([a-z]{3,9}) (\d{1,2})", said):
        return _this_year(_month(found[1]), int(found[2]), today)
    raise ValueError(f"I could not read {text!r} as a date. Say it like 14 March 1990")


def _month(word: str) -> int:
    if word not in _MONTH_AT:
        raise ValueError(f"{word} is not a month")
    return _MONTH_AT[word]


def _this_year(month: int, day: int, today: date) -> date:
    return date(today.year, month, day)


def parse_clock(text: str) -> tuple[int, int]:
    """(hour, minute) from "3:45 pm", "15:30", "7 am", "noon", "midnight"."""
    said = str(text).strip().lower().replace(".", "")
    if said == "noon":
        return 12, 0
    if said == "midnight":
        return 0, 0
    found = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", said)
    if not found:
        raise ValueError(f"I could not read {text!r} as a time. Say it like 3:45 pm")
    hour, minute, half = int(found[1]), int(found[2] or 0), found[3]
    if half and not 1 <= hour <= 12:
        raise ValueError(f"{text!r} is not a time of day")
    if half == "pm" and hour < 12:
        hour += 12
    if half == "am" and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        raise ValueError(f"{text!r} is not a time of day")
    return hour, minute


def clock_text(moment: datetime) -> str:
    hour = moment.hour % 12 or 12
    return f"{hour}:{moment.minute:02d} {'am' if moment.hour < 12 else 'pm'}"
