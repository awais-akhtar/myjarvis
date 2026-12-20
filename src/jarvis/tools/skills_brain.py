"""Everyday thinking skills: maths, units, dates, world clock, bill splitting, chance, passwords and clipboard text.

Everything runs on this computer. The clock and the clipboard are injected, so tests never touch the real ones.
"""
import ast
import ctypes
import math
import operator
import random
import re
import secrets
import string
import time
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal, InvalidOperation
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .base import Tool

MAX_CLIPBOARD = 1_000_000
MAX_EXPRESSION = 200
LIMIT = 1e100


def _done(say, verified=True):
    return {"say": say, "verified": verified}


def _number(value: float) -> str:
    """A number as it should be read out: no trailing zeros and no floating point noise."""
    if isinstance(value, int) or (float(value).is_integer() and abs(value) < 1e15):
        whole = int(value)
        return str(whole) if abs(whole) < 10**15 else f"{whole:.10g}"
    if abs(value) >= 1:
        value = round(value, 4)
    return f"{value:.10g}"


# --- calculator ----------------------------------------------------------------------------------------------------

_UNITS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
          "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_SCALES = {"hundred": 100, "thousand": 1000, "million": 10**6, "billion": 10**9}
_WORD = "|".join(sorted([*_UNITS, *_TENS, *_SCALES], key=len, reverse=True))
_NUMBER_WORDS = re.compile(rf"\b(?:a (?=(?:hundred|thousand|million|billion)\b))?"
                           rf"(?:{_WORD})(?:(?:[ -]|[ ]and )(?:{_WORD}))*\b")


def _words_to_digits(found) -> str:
    total = current = 0
    for word in re.findall(r"[a-z]+", found[0]):
        if word in _UNITS:
            current += _UNITS.index(word)
        elif word in _TENS:
            current += (_TENS.index(word) + 2) * 10
        elif word == "hundred":
            current = (current or 1) * 100
        elif word in _SCALES:
            total += (current or 1) * _SCALES[word]
            current = 0
    return str(total + current)


_NUM = r"(\d+(?:\.\d+)?)"
_SPOKEN_MATHS = (
    (r"(?<=\d),(?=\d{3}\b)", ""),
    (rf"{_NUM} (plus|minus) {_NUM} ?(?:%|percent)$", lambda m: f"{m[1]}*(1{'+' if m[2] == 'plus' else '-'}{m[3]}/100)"),
    (rf"{_NUM} ?(?:%|percent) of ", r"(\1/100)*"),
    (rf"(?:the )?square root of {_NUM}", r"sqrt(\1)"),
    (rf"(?:the )?cube root of {_NUM}", r"cbrt(\1)"),
    (rf"half of {_NUM}", r"(\1/2)"),
    (r"\bsquared\b", "**2"),
    (r"\bcubed\b", "**3"),
    (r"\b(?:to the power(?: of)?|raised to)\b|\^", "**"),
    (r"\b(?:multiplied by|times)\b|×|(?<=\d) ?x ?(?=\d)", "*"),
    (r"\b(?:divided by|over)\b|÷", "/"),
    (r"\bplus\b", "+"),
    (r"\bminus\b|\btake away\b", "-"),
    (r"\bmod(?:ulo)?\b", "%"),
    (r"\bpoint\b", "."),
)


def spoken_to_expression(text: str) -> str | None:
    """Turn "15 percent of 240" into an arithmetic expression, or None when the words are not a sum."""
    text = text.strip().lower()
    if len(text) > MAX_EXPRESSION:
        return None
    text = _NUMBER_WORDS.sub(_words_to_digits, text)
    text = re.sub(r"(\d) point (\d)", r"\1.\2", text)
    for pattern, replacement in _SPOKEN_MATHS:
        text = re.sub(pattern, replacement, text)
    if not re.fullmatch(r"(?:sqrt|cbrt|[\d\s.+\-*/%()])+", text) or not re.search(r"\d", text):
        return None
    try:
        tree = ast.parse(text.strip(), mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    # A lone number is not a sum.
    return None if isinstance(tree.body, ast.Constant) else text.strip()


_BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
           ast.Mod: operator.mod, ast.Pow: operator.pow}
_FUNCTIONS = {"sqrt": math.sqrt, "cbrt": math.cbrt}


def _evaluate(node):
    """Walk the syntax tree, allowing only numbers, arithmetic and two roots. Nothing is ever executed."""
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        value = node.value
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd | ast.USub):
        value = _evaluate(node.operand) * (-1 if isinstance(node.op, ast.USub) else 1)
    elif isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        left, right = _evaluate(node.left), _evaluate(node.right)
        if isinstance(node.op, ast.Pow) and left and right * math.log10(abs(left)) > 100:
            raise OverflowError
        value = _BINARY[type(node.op)](left, right)
    elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCTIONS
          and len(node.args) == 1 and not node.keywords):
        value = _FUNCTIONS[node.func.id](_evaluate(node.args[0]))
    else:
        raise ValueError("Not a sum")
    if isinstance(value, complex):
        raise ValueError("Not a real number")
    if abs(value) > LIMIT:
        raise OverflowError
    return value


# --- units ---------------------------------------------------------------------------------------------------------

def _table(*rows):
    return {name: (kind, factor, label) for kind, factor, label, names in rows for name in names.split("|")}


UNITS = _table(
    ("length", 0.001, "millimetres", "mm|millimetre|millimetres|millimeter|millimeters"),
    ("length", 0.01, "centimetres", "cm|centimetre|centimetres|centimeter|centimeters"),
    ("length", 1, "metres", "m|metre|metres|meter|meters"),
    ("length", 1000, "kilometres", "km|kms|kilometre|kilometres|kilometer|kilometers"),
    ("length", 0.0254, "inches", "in|inch|inches"), ("length", 0.3048, "feet", "ft|foot|feet"),
    ("length", 0.9144, "yards", "yd|yard|yards"), ("length", 1609.344, "miles", "mile|miles"),
    ("weight", 0.000001, "milligrams", "mg|milligram|milligrams"), ("weight", 0.001, "grams", "g|gram|grams"),
    ("weight", 1, "kilograms", "kg|kgs|kilo|kilos|kilogram|kilograms"),
    ("weight", 1000, "tonnes", "tonne|tonnes|metric ton|metric tons"),
    ("weight", 0.028349523125, "ounces", "oz|ounce|ounces"),
    ("weight", 0.45359237, "pounds", "lb|lbs|pound|pounds"), ("weight", 6.35029318, "stone", "stone|stones"),
    ("volume", 0.001, "millilitres", "ml|millilitre|millilitres|milliliter|milliliters"),
    ("volume", 1, "litres", "l|litre|litres|liter|liters"),
    ("volume", 3.785411784, "US gallons", "gallon|gallons"), ("volume", 0.946352946, "US quarts", "quart|quarts"),
    ("volume", 0.473176473, "US pints", "pint|pints"), ("volume", 0.2365882365, "US cups", "cup|cups"),
    ("volume", 0.0295735295625, "US fluid ounces", "fl oz|fluid ounce|fluid ounces"),
    ("volume", 0.01478676478125, "tablespoons", "tbsp|tablespoon|tablespoons"),
    ("volume", 0.00492892159375, "teaspoons", "tsp|teaspoon|teaspoons"),
    ("data", 1 / 8, "bits", "bit|bits"), ("data", 1, "bytes", "byte|bytes"),
    ("data", 1024, "kilobytes", "kb|kilobyte|kilobytes"),
    ("data", 1024**2, "megabytes", "mb|megabyte|megabytes|meg|megs"),
    ("data", 1024**3, "gigabytes", "gb|gigabyte|gigabytes|gig|gigs"),
    ("data", 1024**4, "terabytes", "tb|terabyte|terabytes"),
    ("speed", 1, "metres per second", "m/s|metres per second|meters per second"),
    ("speed", 1 / 3.6, "kilometres per hour",
     "km/h|kmh|kph|kilometres per hour|kilometers per hour|km per hour"),
    ("speed", 0.44704, "miles per hour", "mph|miles per hour|miles an hour"),
    ("speed", 1852 / 3600, "knots", "knot|knots"),
    ("temperature", "c", "degrees Celsius", "c|celsius|centigrade|degrees celsius|degrees c|degrees centigrade"),
    ("temperature", "f", "degrees Fahrenheit", "f|fahrenheit|degrees fahrenheit|degrees f"),
    ("temperature", "k", "kelvin", "k|kelvin|kelvins"),
)


def unit_pair(source: str, target: str):
    """Both units as (kind, factor, label), or None when either is unknown or they measure different things."""
    a, b = UNITS.get(source.lower().strip()), UNITS.get(target.lower().strip())
    if not a or not b:
        return None
    # "ounces" next to a volume means fluid ounces.
    if a[2] == "ounces" and b[0] == "volume":
        a = UNITS["fl oz"]
    if b[2] == "ounces" and a[0] == "volume":
        b = UNITS["fl oz"]
    return (a, b) if a[0] == b[0] else None


# --- dates ---------------------------------------------------------------------------------------------------------

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]
_MONTH = "|".join(MONTHS) + "|jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec"
_HOLIDAYS = {"christmas": (12, 25), "christmas day": (12, 25), "christmas eve": (12, 24), "new year": (1, 1),
             "new year's day": (1, 1), "new years day": (1, 1), "new year's eve": (12, 31),
             "new years eve": (12, 31), "halloween": (10, 31), "valentine's day": (2, 14), "valentines day": (2, 14)}


def parse_date(text: str, today: date, prefer: str = "future") -> date | None:
    """A spoken date. Without a year it is the next one, or the latest past one when ``prefer`` is "past"."""
    text = re.sub(r"\s+", " ", text.lower().strip().replace(",", " ")).removeprefix("the ")
    fixed = {"today": 0, "tomorrow": 1, "yesterday": -1}
    if text in fixed:
        return today + timedelta(days=fixed[text])
    year = None
    try:
        if found := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", text):
            return date(int(found[1]), int(found[2]), int(found[3]))
        if text in _HOLIDAYS:
            month, day = _HOLIDAYS[text]
        elif found := re.fullmatch(rf"(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? ({_MONTH})(?: (\d{{4}}))?", text):
            day, month, year = int(found[1]), _month(found[2]), found[3]
        elif found := re.fullmatch(rf"({_MONTH}) (?:the )?(\d{{1,2}})(?:st|nd|rd|th)?(?: (\d{{4}}))?", text):
            month, day, year = _month(found[1]), int(found[2]), found[3]
        else:
            return None
        if year:
            return date(int(year), month, day)
        step = -1 if prefer == "past" else 1
        for offset in range(9):  # 29 February needs a leap year
            try:
                candidate = date(today.year + step * offset, month, day)
            except ValueError:
                continue
            if (candidate <= today) if step < 0 else (candidate >= today):
                return candidate
    except ValueError:
        return None
    return None


def _month(name: str) -> int:
    return next(i for i, month in enumerate(MONTHS, 1) if month.startswith(name[:3]))


def _long(day: date) -> str:
    return f"{day:%A}, {day.day} {day:%B} {day.year}"


def _plural(count, word):
    return f"{count} {word}" + ("" if count == 1 else "s")


# --- world clock ---------------------------------------------------------------------------------------------------

# city: (IANA zone, standard offset from UTC in hours, daylight saving rule)
CITIES = {
    "london": ("Europe/London", 0, "eu"), "dublin": ("Europe/Dublin", 0, "eu"), "lisbon": ("Europe/Lisbon", 0, "eu"),
    "paris": ("Europe/Paris", 1, "eu"), "berlin": ("Europe/Berlin", 1, "eu"), "madrid": ("Europe/Madrid", 1, "eu"),
    "rome": ("Europe/Rome", 1, "eu"), "amsterdam": ("Europe/Amsterdam", 1, "eu"),
    "athens": ("Europe/Athens", 2, "eu"), "istanbul": ("Europe/Istanbul", 3, ""), "moscow": ("Europe/Moscow", 3, ""),
    "cairo": ("Africa/Cairo", 2, "eg"), "lagos": ("Africa/Lagos", 1, ""), "nairobi": ("Africa/Nairobi", 3, ""),
    "johannesburg": ("Africa/Johannesburg", 2, ""), "riyadh": ("Asia/Riyadh", 3, ""),
    "jeddah": ("Asia/Riyadh", 3, ""), "mecca": ("Asia/Riyadh", 3, ""), "doha": ("Asia/Qatar", 3, ""),
    "dubai": ("Asia/Dubai", 4, ""), "abu dhabi": ("Asia/Dubai", 4, ""), "tehran": ("Asia/Tehran", 3.5, ""),
    "kabul": ("Asia/Kabul", 4.5, ""), "karachi": ("Asia/Karachi", 5, ""), "lahore": ("Asia/Karachi", 5, ""),
    "islamabad": ("Asia/Karachi", 5, ""), "delhi": ("Asia/Kolkata", 5.5, ""), "new delhi": ("Asia/Kolkata", 5.5, ""),
    "mumbai": ("Asia/Kolkata", 5.5, ""), "dhaka": ("Asia/Dhaka", 6, ""), "bangkok": ("Asia/Bangkok", 7, ""),
    "jakarta": ("Asia/Jakarta", 7, ""), "singapore": ("Asia/Singapore", 8, ""),
    "kuala lumpur": ("Asia/Kuala_Lumpur", 8, ""), "hong kong": ("Asia/Hong_Kong", 8, ""),
    "beijing": ("Asia/Shanghai", 8, ""), "shanghai": ("Asia/Shanghai", 8, ""), "tokyo": ("Asia/Tokyo", 9, ""),
    "seoul": ("Asia/Seoul", 9, ""), "sydney": ("Australia/Sydney", 10, "au"),
    "melbourne": ("Australia/Melbourne", 10, "au"), "auckland": ("Pacific/Auckland", 12, "nz"),
    "new york": ("America/New_York", -5, "us"), "washington": ("America/New_York", -5, "us"),
    "toronto": ("America/Toronto", -5, "us"), "chicago": ("America/Chicago", -6, "us"),
    "denver": ("America/Denver", -7, "us"), "los angeles": ("America/Los_Angeles", -8, "us"),
    "san francisco": ("America/Los_Angeles", -8, "us"), "vancouver": ("America/Vancouver", -8, "us"),
    "mexico city": ("America/Mexico_City", -6, ""), "sao paulo": ("America/Sao_Paulo", -3, ""),
}


def _sunday(year, month, nth):
    """The nth Sunday of a month; -1 is the last one."""
    if nth > 0:
        first = date(year, month, 1)
        return first + timedelta(days=(6 - first.weekday()) % 7 + 7 * (nth - 1))
    last = date(year, month + 1, 1) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() + 1) % 7)


def _last_weekday(year, month, weekday):
    last = date(year, month + 1, 1) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def _offset_hours(utc: datetime, standard: float, rule: str) -> float:
    """The offset without a time zone database, using the current daylight saving rules."""
    if not rule:
        return standard
    year = utc.year

    def at(day, local_hour, offset):
        return datetime(day.year, day.month, day.day, tzinfo=UTC) + timedelta(hours=local_hour - offset)

    if rule == "eu":
        summer = at(_sunday(year, 3, -1), 1, 0) <= utc < at(_sunday(year, 10, -1), 1, 0)
    elif rule == "us":
        summer = at(_sunday(year, 3, 2), 2, standard) <= utc < at(_sunday(year, 11, 1), 2, standard + 1)
    elif rule == "eg":
        start = _last_weekday(year, 4, 4)  # last Friday of April
        end = _last_weekday(year, 10, 3) + timedelta(days=1)  # midnight ending the last Thursday of October
        summer = at(start, 0, standard) <= utc < at(end, 0, standard + 1)
    else:  # southern hemisphere: summer spans the new year
        start = _sunday(year, 10, 1) if rule == "au" else _sunday(year, 9, -1)
        summer = utc >= at(start, 2, standard) or utc < at(_sunday(year, 4, 1), 3, standard + 1)
    return standard + 1 if summer else standard


# --- clipboard -----------------------------------------------------------------------------------------------------

_UNICODE_TEXT = 13
_PRIVATE_FORMATS = ("ExcludeClipboardContentFromMonitorProcessing", "CanIncludeInClipboardHistory",
                    "CanUploadToCloudClipboard")


def _win32():
    from ctypes import wintypes as w
    user, kernel = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    signatures = (
        (user.OpenClipboard, w.BOOL, [w.HWND]), (user.CloseClipboard, w.BOOL, []),
        (user.EmptyClipboard, w.BOOL, []), (user.GetClipboardData, w.HANDLE, [w.UINT]),
        (user.SetClipboardData, w.HANDLE, [w.UINT, w.HANDLE]),
        (user.RegisterClipboardFormatW, w.UINT, [w.LPCWSTR]),
        (user.CreateWindowExW, w.HWND, [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int,
                                        ctypes.c_int, ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]),
        (user.DestroyWindow, w.BOOL, [w.HWND]), (kernel.GlobalAlloc, w.HGLOBAL, [w.UINT, ctypes.c_size_t]),
        (kernel.GlobalLock, w.LPVOID, [w.HGLOBAL]), (kernel.GlobalUnlock, w.BOOL, [w.HGLOBAL]),
        (kernel.GlobalFree, w.HGLOBAL, [w.HGLOBAL]),
    )
    for function, result, arguments in signatures:
        function.restype, function.argtypes = result, arguments
    return user, kernel


def _open(user, window):
    for _ in range(20):  # another program may hold the clipboard for a moment
        if user.OpenClipboard(window):
            return
        time.sleep(0.02)
    raise RuntimeError("The clipboard is busy")


def read_clipboard() -> str:
    """The whole clipboard text, or "" when it holds something else such as a picture or files."""
    user, kernel = _win32()
    _open(user, None)
    try:
        handle = user.GetClipboardData(_UNICODE_TEXT)
        pointer = kernel.GlobalLock(handle) if handle else None
        if not pointer:
            return ""
        try:
            return ctypes.wstring_at(pointer)
        finally:
            kernel.GlobalUnlock(handle)
    finally:
        user.CloseClipboard()


def write_clipboard(text: str, private: bool = False) -> None:
    """Replace the clipboard text. ``private`` keeps it out of Windows clipboard history and cloud sync."""
    user, kernel = _win32()

    def put(kind, data: bytes):
        handle = kernel.GlobalAlloc(0x0002, len(data))  # movable memory, which the clipboard takes over
        pointer = kernel.GlobalLock(handle) if handle else None
        if not pointer:
            raise RuntimeError("Out of memory for the clipboard")
        ctypes.memmove(pointer, data, len(data))
        kernel.GlobalUnlock(handle)
        if not user.SetClipboardData(kind, handle):
            kernel.GlobalFree(handle)
            raise RuntimeError("Windows refused the clipboard text")

    # A message-only window owns the clipboard; without an owner Windows may refuse the data.
    window = user.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, ctypes.c_void_p(-3), None, None, None)
    try:
        _open(user, window)
        try:
            user.EmptyClipboard()
            if private:
                for name in _PRIVATE_FORMATS:
                    put(user.RegisterClipboardFormatW(name), bytes(4))
            put(_UNICODE_TEXT, text.encode("utf-16-le", "replace") + b"\0\0")
        finally:
            user.CloseClipboard()
    finally:
        if window:
            user.DestroyWindow(window)


def _lines_joined(lines):
    return "\r\n".join(lines)


def _title(text):
    return re.sub(r"[^\W\d_]+(?:['’][^\W\d_]+)*", lambda m: m[0][0].upper() + m[0][1:].lower(), text)


# --- skills --------------------------------------------------------------------------------------------------------

_SYMBOLS = "!#$%&*+-=?@^_"
TRANSFORMS = {
    "upper": (str.upper, "Made the clipboard text upper case."),
    "lower": (str.lower, "Made the clipboard text lower case."),
    "title": (_title, "Made the clipboard text title case."),
    "sort": (lambda t: _lines_joined(sorted(t.splitlines(), key=str.casefold)), "Sorted the lines on the clipboard."),
    "dedupe": (lambda t: _lines_joined(dict.fromkeys(t.splitlines())), "Removed duplicate lines from the clipboard."),
}


class BrainSkills:
    ACTIONS = frozenset({"make_password", "clipboard_transform"})

    def __init__(self, clock=None, clipboard_get=None, clipboard_set=None, secret_set=None, rng=None):
        """``clock()`` returns the current time; a naive result is taken as local time."""
        self._clock = clock or (lambda: datetime.now().astimezone())
        self._get = clipboard_get or read_clipboard
        self._set = clipboard_set or write_clipboard
        self._secret_set = secret_set or clipboard_set or (lambda text: write_clipboard(text, private=True))
        self._rng = rng or random.SystemRandom()

    def _today(self) -> date:
        return self._clock().date()

    def calculate(self, expression: str):
        parsed = spoken_to_expression(expression)
        if parsed is None:
            return _done("I could not read that as a sum.", False)
        try:
            value = _evaluate(ast.parse(parsed, mode="eval").body)
        except ZeroDivisionError:
            return _done("I can't divide by zero.", False)
        except OverflowError:
            return _done("That number is too large for me.", False)
        except (ValueError, RecursionError):
            return _done("That has no real number answer.", False)
        return _done(f"The answer is {_number(value)}.")

    def convert_units(self, value: str, from_unit: str, to_unit: str):
        pair = unit_pair(from_unit, to_unit)
        try:
            amount = float(value.replace(",", ""))
        except ValueError:
            amount = math.nan
        if not pair or not math.isfinite(amount) or abs(amount) > LIMIT:
            return _done("I can't convert that.", False)
        (kind, source, source_label), (_, target, target_label) = pair
        if kind == "temperature":
            celsius = {"c": amount, "f": (amount - 32) * 5 / 9, "k": amount - 273.15}[source]
            result = {"c": celsius, "f": celsius * 9 / 5 + 32, "k": celsius + 273.15}[target]
            result = round(result, 2)
        else:
            result = amount * source / target
        note = " (counting 1024 per step)" if kind == "data" else ""
        return _done(f"{_number(amount)} {source_label} is {_number(result)} {target_label}{note}.")

    def days_until(self, date: str, since: bool = False):
        today = self._today()
        day = parse_date(date, today, "past" if since else "future")
        if not day:
            return _done("I did not understand that date.", False)
        gap = (day - today).days
        if gap == 0:
            return _done(f"{_long(day)} is today.")
        span = _plural(abs(gap), "day")
        return _done(f"{_long(day)} is {span} away." if gap > 0 else f"It has been {span} since {_long(day)}.")

    def day_of_week(self, date: str):
        day = parse_date(date, self._today())
        return _done(f"That is {_long(day)}.") if day else _done("I did not understand that date.", False)

    def date_offset(self, amount: int, unit: str, start: str = "today"):
        first = parse_date(start, self._today())
        unit = unit.lower().rstrip("s")
        if not first or unit not in ("day", "week", "month", "year"):
            return _done("I did not understand that date.", False)
        try:
            if unit in ("day", "week"):
                day = first + timedelta(days=amount * (7 if unit == "week" else 1))
            else:
                year, month = divmod(first.year * 12 + first.month - 1 + amount * (12 if unit == "year" else 1), 12)
                day = first.replace(year=year, month=month + 1, day=1)
                last = (day.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
                day = day.replace(day=min(first.day, last.day))
        except (ValueError, OverflowError):
            return _done("That date is out of range.", False)
        return _done(f"{_plural(abs(amount), unit)} {'after' if amount >= 0 else 'before'} "
                     f"{'today' if start == 'today' else _long(first)} is {_long(day)}.")

    def days_between(self, start: str, end: str):
        today = self._today()
        first = parse_date(start, today)
        second = parse_date(end, first) if first else None  # an end without a year follows the start
        if not second:
            return _done("I did not understand those dates.", False)
        return _done(f"There are {_plural(abs((second - first).days), 'day')} between {_long(first)} "
                     f"and {_long(second)}.")

    def world_time(self, city: str):
        key = city.lower().strip()
        if key not in CITIES:
            return _done("I don't know the time zone for that city.", False)
        name, standard, rule = CITIES[key]
        now = self._clock().astimezone(UTC)
        note = ""
        try:
            there = now.astimezone(ZoneInfo(name))
        except (ZoneInfoNotFoundError, ValueError, OSError):
            there = now + timedelta(hours=_offset_hours(now, standard, rule))
            note = " This uses my built-in offsets, as no time zone database is installed."
        return _done(f"It is {there:%H:%M} on {there:%A} in {key.title()}.{note}")

    def split_bill(self, amount: str, people: int = 1, tip_percent: str = "0"):
        try:
            bill, tip_rate = Decimal(amount.replace(",", "")), Decimal(tip_percent)
            if not (bill.is_finite() and tip_rate.is_finite() and 0 <= bill <= 10**12 and 0 <= tip_rate <= 1000
                    and 1 <= people <= 1000):
                raise InvalidOperation
        except InvalidOperation:
            return _done("I need a bill amount and between 1 and 1000 people.", False)
        cent = Decimal("0.01")
        tip = (bill * tip_rate / 100).quantize(cent, ROUND_HALF_UP)
        total = bill + tip

        def money(value):
            value = value.quantize(cent, ROUND_HALF_UP)
            return str(int(value)) if value == value.to_integral_value() else str(value)

        parts = [f"The tip is {money(tip)} and the total is {money(total)}."] if tip_rate else []
        if people > 1:
            share = (total / people).quantize(cent, ROUND_CEILING)
            rounded = " (rounded up)" if share * people != total else ""
            parts.append(f"Each of the {people} people pays {money(share)}{rounded}.")
        return _done(" ".join(parts) or f"The total is {money(total)}.")

    def flip_coin(self):
        return _done(f"{self._rng.choice(['Heads', 'Tails'])}.")

    def roll_dice(self, count: int = 1, sides: int = 6):
        if not (1 <= count <= 20 and 2 <= sides <= 1000):
            return _done("I can roll 1 to 20 dice with 2 to 1000 sides.", False)
        rolls = [self._rng.randint(1, sides) for _ in range(count)]
        if count == 1:
            return _done(f"You rolled {rolls[0]}.")
        return _done(f"You rolled {', '.join(map(str, rolls))}, a total of {sum(rolls)}.")

    def pick_option(self, options: str):
        choices = [c.strip() for c in re.split(r",\s*(?:or |and )?|\s+(?:or|and)\s+", options) if c.strip()]
        if len(choices) < 2:
            return _done("Give me at least two options.", False)
        return _done(f"I pick {self._rng.choice(choices)}.")

    def random_number(self, low: int = 1, high: int = 100):
        low, high = sorted((low, high))
        return _done(f"Your number is {self._rng.randint(low, high)}.")

    def make_password(self, length: int = 20, symbols: bool = True):
        # At least 16 characters, so Jarvis's own clipboard history recognises it as a secret and skips it.
        length = max(16, min(128, length))
        groups = [string.ascii_lowercase, string.ascii_uppercase, string.digits] + ([_SYMBOLS] if symbols else [])
        alphabet = "".join(groups)
        while True:
            password = "".join(secrets.choice(alphabet) for _ in range(length))
            if all(set(password) & set(group) for group in groups):
                break
        try:
            self._secret_set(password)
            verified = self._get() == password
        except Exception:  # the error is dropped so the password cannot travel inside it
            return _done("I could not put a password on the clipboard.", False)
        if not verified:
            return _done("I could not confirm the password reached the clipboard.", False)
        return _done(f"A {length} character password is on the clipboard. I won't read it out. I don't clear it "
                     "for you, so it stays there until you copy something else or clear the clipboard.")

    def clipboard_word_count(self):
        text = self._get()
        if not text.strip():
            return _done("There is no text on the clipboard.", False)
        return _done(f"The clipboard has {_plural(len(text.split()), 'word')}, "
                     f"{_plural(len(text), 'character')} and {_plural(len(text.splitlines()), 'line')}.")

    def clipboard_transform(self, action: str):
        if action not in TRANSFORMS:
            return _done("I can make text upper, lower or title case, sort lines or remove duplicates.", False)
        text = self._get()
        if not text.strip():
            return _done("There is no text on the clipboard.", False)
        if len(text) > MAX_CLIPBOARD:
            return _done("The clipboard text is too large for me to change.", False)
        change, message = TRANSFORMS[action]
        result = change(text)
        self._set(result)
        return _done(message, self._get() == result)

    def tools(self):
        s, i, b = "string", "integer", "boolean"
        return {
            "calculate": Tool("Work out a spoken sum.", self.calculate, {"expression": s}, ("expression",)),
            "convert_units": Tool("Convert length, weight, temperature, volume, data size or speed.",
                                  self.convert_units, {"value": s, "from_unit": s, "to_unit": s},
                                  ("value", "from_unit", "to_unit")),
            "days_until": Tool("Days until a date, or since it.", self.days_until, {"date": s, "since": b}, ("date",)),
            "day_of_week": Tool("Say which weekday a date falls on.", self.day_of_week, {"date": s}, ("date",)),
            "date_offset": Tool("The date some days, weeks, months or years from a start date (negative for before).",
                                self.date_offset, {"amount": i, "unit": s, "start": s}, ("amount", "unit")),
            "days_between": Tool("Days between two dates.", self.days_between, {"start": s, "end": s},
                                 ("start", "end")),
            "world_time": Tool("The time in a major city.", self.world_time, {"city": s}, ("city",)),
            "split_bill": Tool("Work out a tip and split a bill.", self.split_bill,
                               {"amount": s, "people": i, "tip_percent": s}, ("amount",)),
            "flip_coin": Tool("Flip a coin.", self.flip_coin, {}),
            "roll_dice": Tool("Roll dice.", self.roll_dice, {"count": i, "sides": i}),
            "pick_option": Tool("Pick one of several options.", self.pick_option, {"options": s}, ("options",)),
            "random_number": Tool("Pick a random whole number in a range.", self.random_number,
                                  {"low": i, "high": i}),
            "make_password": Tool("Put a new strong password on the clipboard without showing it.",
                                  self.make_password, {"length": i, "symbols": b}, (), True),
            "clipboard_word_count": Tool("Count the words and lines on the clipboard.", self.clipboard_word_count, {}),
            "clipboard_transform": Tool("Change clipboard text: upper, lower, title, sort or dedupe.",
                                        self.clipboard_transform, {"action": s}, ("action",), True),
        }
