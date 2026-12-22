"""Everyday sums: percentages, tips, loans, savings, health numbers, cooking, dates and small reference answers.

Pure arithmetic on what was said; nothing is read from or changed on the computer, and nothing is sent anywhere.
Numbers arrive as text so "$1,200" and "15%" are fine, and every answer states what it assumed.
"""

from __future__ import annotations

import calendar
import colorsys
import functools
import math
import re
from datetime import date, datetime, timedelta

from .base import Tool
from .daily_common import (
    clock_text,
    fmt,
    money,
    no,
    num,
    numbers,
    parse_clock,
    parse_date,
    plural,
    reply,
    shorten,
    units,
)

S = "string"
VOLUME_ML = {
    "tsp": 4.92892,
    "teaspoon": 4.92892,
    "tbsp": 14.7868,
    "tablespoon": 14.7868,
    "cup": 236.588,
    "ml": 1.0,
    "milliliter": 1.0,
    "millilitre": 1.0,
    "l": 1000.0,
    "liter": 1000.0,
    "litre": 1000.0,
    "floz": 29.5735,
    "pint": 473.176,
    "quart": 946.353,
    "gallon": 3785.41,
}
WEIGHT_G = {
    "g": 1.0,
    "gram": 1.0,
    "kg": 1000.0,
    "kilogram": 1000.0,
    "oz": 28.3495,
    "ounce": 28.3495,
    "lb": 453.592,
    "pound": 453.592,
}
PAPER_MM = {
    "a0": (841, 1189),
    "a1": (594, 841),
    "a2": (420, 594),
    "a3": (297, 420),
    "a4": (210, 297),
    "a5": (148, 210),
    "a6": (105, 148),
    "letter": (216, 279),
    "legal": (216, 356),
    "tabloid": (279, 432),
}
COLOURS = {
    "red": (255, 0, 0),
    "green": (0, 128, 0),
    "blue": (0, 0, 255),
    "black": (0, 0, 0),
    "white": (255, 255, 255),
    "yellow": (255, 255, 0),
    "orange": (255, 165, 0),
    "purple": (128, 0, 128),
    "pink": (255, 192, 203),
    "gray": (128, 128, 128),
    "grey": (128, 128, 128),
    "brown": (165, 42, 42),
    "cyan": (0, 255, 255),
    "magenta": (255, 0, 255),
}
ZODIAC = [  # the last day of each sign, as (month, day)
    (1, 19, "Capricorn"),
    (2, 18, "Aquarius"),
    (3, 20, "Pisces"),
    (4, 19, "Aries"),
    (5, 20, "Taurus"),
    (6, 20, "Gemini"),
    (7, 22, "Cancer"),
    (8, 22, "Leo"),
    (9, 22, "Virgo"),
    (10, 22, "Libra"),
    (11, 21, "Scorpio"),
    (12, 21, "Sagittarius"),
]
CHINESE = ["Rat", "Ox", "Tiger", "Rabbit", "Dragon", "Snake", "Horse", "Goat", "Monkey", "Rooster", "Dog", "Pig"]
PHASES = [
    "new moon",
    "waxing crescent",
    "first quarter",
    "waxing gibbous",
    "full moon",
    "waning gibbous",
    "last quarter",
    "waning crescent",
]
_ONES = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_ROMAN = [
    (1000, "M"),
    (900, "CM"),
    (500, "D"),
    (400, "CD"),
    (100, "C"),
    (90, "XC"),
    (50, "L"),
    (40, "XL"),
    (10, "X"),
    (9, "IX"),
    (5, "V"),
    (4, "IV"),
    (1, "I"),
]
MAX_FACTORIAL, MAX_PRIME, MAX_BUSINESS_DAYS = 170, 10**12, 100_000


def _words(n: int) -> str:
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + (f"-{_ONES[n % 10]}" if n % 10 else "")
    for size, name in ((10**9, "billion"), (10**6, "million"), (1000, "thousand"), (100, "hundred")):
        if n >= size:
            rest = n % size
            return f"{_words(n // size)} {name}" + (f" {_words(rest)}" if rest else "")
    return ""


def _on_year(year: int, born: date) -> date:
    """The birthday in a year; 29 February falls on the 28th in years that have no 29th."""
    return date(year, born.month, min(born.day, calendar.monthrange(year, born.month)[1]))


def _positive(value: float, what: str) -> float:
    if value <= 0:
        raise ValueError(f"{what} must be more than zero")
    return value


class CalcSkills:
    ACTIONS: set[str] = set()

    def __init__(self, today=date.today, now=datetime.now):
        self._today, self._now = today, now

    # ---- percentages and money
    def percent_of(self, percent: str, number: str):
        p, n = num(percent, "the percentage"), num(number)
        return reply(f"{fmt(p)} percent of {fmt(n)} is {fmt(n * p / 100)}.")

    def percent_change(self, old: str, new: str):
        a, b = num(old, "the old value"), num(new, "the new value")
        if a == 0:
            return no("I cannot work out a percentage change from zero.")
        change = (b - a) / abs(a) * 100
        return reply(
            f"From {fmt(a)} to {fmt(b)} is {'an increase' if change >= 0 else 'a decrease'} of "
            f"{fmt(abs(change))} percent."
        )

    def add_percent(self, number: str, percent: str):
        n, p = num(number), num(percent, "the percentage")
        return reply(
            f"{fmt(n)} plus {fmt(p)} percent is {money(n * (1 + p / 100))}, which adds {money(n * p / 100)}."
        )

    def discount_price(self, price: str, percent: str):
        n, p = num(price, "the price"), num(percent, "the discount")
        if not 0 <= p <= 100:
            return no("A discount is between 0 and 100 percent.")
        return reply(
            f"{fmt(n)} with {fmt(p)} percent off is {money(n * (1 - p / 100))}. You save {money(n * p / 100)}."
        )

    def tip_amount(self, bill: str, percent: str = "15"):
        b, p = _positive(num(bill, "the bill"), "The bill"), num(percent or "15", "the tip percentage")
        tip = b * p / 100
        return reply(f"A {fmt(p)} percent tip on {money(b)} is {money(tip)}, so the total is {money(b + tip)}.")

    def loan_payment(self, principal: str, rate: str, years: str):
        p, r, y = (
            _positive(num(principal, "the amount"), "The amount"),
            num(rate, "the yearly rate"),
            num(years, "the years"),
        )
        if r < 0:
            raise ValueError("A loan rate cannot be below zero")
        months = max(1, round(_positive(y, "The term") * 12))
        monthly = r / 100 / 12
        pay = p / months if monthly == 0 else p * monthly / (1 - (1 + monthly) ** -months)
        return reply(
            f"Borrowing {money(p)} at {fmt(r)} percent over {units(y, 'year')} costs {money(pay)} a month, "
            f"{money(pay * months)} in total, of which {money(pay * months - p)} is interest."
        )

    def compound_interest(self, principal: str, rate: str, years: str, per_year: str = "12"):
        p, r, y = num(principal, "the amount"), num(rate, "the yearly rate"), num(years, "the years")
        n = max(int(num(per_year or "12", "the times a year")), 1)
        if r <= -100:
            raise ValueError("A yearly rate cannot be minus 100 percent or lower")
        total = p * (1 + r / 100 / n) ** (n * y)
        return reply(
            f"{money(p)} at {fmt(r)} percent for {units(y, 'year')}, compounded {units(n, 'time')} a year, grows to "
            f"{money(total)}, a gain of {money(total - p)}."
        )

    def simple_interest(self, principal: str, rate: str, years: str):
        p, r, y = num(principal, "the amount"), num(rate, "the yearly rate"), num(years, "the years")
        interest = p * r / 100 * y
        return reply(
            f"Simple interest on {money(p)} at {fmt(r)} percent for {units(y, 'year')} is {money(interest)}, "
            f"giving {money(p + interest)}."
        )

    def savings_goal(self, target: str, months: str, saved: str = "0"):
        t, m, s = num(target, "the goal"), _positive(num(months, "the months"), "The time"), num(saved or "0")
        if s >= t:
            return reply("You have already reached that goal.")
        return reply(
            f"To reach {money(t)} in {units(m, 'month')} from {money(s)}, put aside {money((t - s) / m)} a month."
        )

    def hourly_to_salary(self, hourly: str, hours_per_week: str = "40"):
        h, w = num(hourly, "the hourly pay"), num(hours_per_week or "40", "the hours")
        yearly = h * w * 52
        return reply(
            f"{money(h)} an hour at {units(w, 'hour')} a week is {money(yearly)} a year, {money(yearly / 12)} a month, "
            "before tax."
        )

    def salary_to_hourly(self, salary: str, hours_per_week: str = "40"):
        s, w = num(salary, "the yearly pay"), _positive(num(hours_per_week or "40", "the hours"), "The hours")
        return reply(f"{money(s)} a year at {units(w, 'hour')} a week is {money(s / (w * 52))} an hour, before tax.")

    def fuel_cost(self, distance_km: str, litres_per_100km: str, price_per_litre: str):
        d, e, p = (
            num(distance_km, "the distance"),
            num(litres_per_100km, "the fuel use"),
            num(price_per_litre, "the price"),
        )
        litres = d * e / 100
        return reply(
            f"{fmt(d)} km at {fmt(e)} litres per 100 km uses {units(litres, 'litre')} and costs {money(litres * p)}."
        )

    def grade_needed(self, current: str, weight: str, target: str):
        c, w, t = num(current, "the current grade"), num(weight, "the weight"), num(target, "the target")
        if not 0 < w <= 100:
            return no("The weight of the last piece is between 1 and 100 percent.")
        need = (t - c * (1 - w / 100)) / (w / 100)
        said = f"To end on {fmt(t)} with {fmt(c)} so far and {fmt(w)} percent still to come, you need {fmt(need)}"
        return reply(said + (" - more than 100, so it may not be reachable." if need > 100 else "."))

    # ---- lists of numbers
    def sum_numbers(self, numbers_text: str):
        values = self._values(numbers_text)
        return reply(f"The sum of {plural(len(values), 'number')} is {fmt(sum(values), 4)}.")

    def average_numbers(self, numbers_text: str):
        values = self._values(numbers_text)
        return reply(f"The average of {plural(len(values), 'number')} is {fmt(sum(values) / len(values), 4)}.")

    def median_numbers(self, numbers_text: str):
        values = sorted(self._values(numbers_text))
        middle = len(values) // 2
        median = values[middle] if len(values) % 2 else (values[middle - 1] + values[middle]) / 2
        return reply(f"The median is {fmt(median, 4)}.")

    def min_max_numbers(self, numbers_text: str):
        values = self._values(numbers_text)
        return reply(f"The smallest is {fmt(min(values), 4)} and the largest is {fmt(max(values), 4)}.")

    @staticmethod
    def _values(text: str) -> list[float]:
        values = numbers(text)
        if not values:
            raise ValueError("I need some numbers")
        return values

    # ---- number facts
    def gcd_lcm(self, a: str, b: str):
        x, y = int(num(a)), int(num(b))
        if x == 0 or y == 0:
            return no("Both numbers must be more than zero.")
        g = math.gcd(x, y)
        return reply(
            f"For {x} and {y}, the greatest common divisor is {g} and the least common multiple is {abs(x * y) // g}."
        )

    def prime_check(self, number: str):
        n = int(num(number))
        if n < 2:
            return reply(f"{n} is not a prime number.")
        if n > MAX_PRIME:
            return no("That number is too large for me to check.")
        for d in range(2, math.isqrt(n) + 1):
            if n % d == 0:
                return reply(f"{n} is not prime; it divides by {d}.")
        return reply(f"{n} is a prime number.")

    def factorial(self, number: str):
        n = int(num(number))
        if not 0 <= n <= MAX_FACTORIAL:
            return no(f"I can do factorials from 0 to {MAX_FACTORIAL}.")
        value = math.factorial(n)
        return reply(
            f"{n} factorial is {value}."
            if n <= 20
            else f"{n} factorial has {len(str(value))} digits and begins {str(value)[:12]}."
        )

    def number_to_words(self, number: str):
        n = int(num(number))
        if abs(n) >= 10**12:
            return no("That number is too large for me to spell out.")
        return reply(("minus " if n < 0 else "") + _words(abs(n)) + ".")

    def roman_numeral(self, value: str):
        text = str(value).strip().upper()
        if re.fullmatch(r"[IVXLCDM]+", text):
            total, previous = 0, 0
            for ch in reversed(text):
                v = dict(zip("IVXLCDM", (1, 5, 10, 50, 100, 500, 1000), strict=True))[ch]
                total, previous = (total - v if v < previous else total + v), max(previous, v)
            return reply(f"{shorten(text, 24)} is {total}.")
        n = int(num(value))
        if not 1 <= n <= 3999:
            return no("Roman numerals here run from 1 to 3999.")
        out = ""
        for size, letters in _ROMAN:
            while n >= size:
                out, n = out + letters, n - size
        return reply(f"{int(num(value))} is {out} in Roman numerals.")

    def base_convert(self, number: str, from_base: str = "10", to_base: str = "2"):
        a, b = int(num(from_base or "10")), int(num(to_base or "2"))
        if not (2 <= a <= 36 and 2 <= b <= 36):
            return no("Bases run from 2 to 36.")
        value = int(str(number).strip().replace(" ", ""), a)
        digits, n = "", abs(value)
        while n:
            n, r = divmod(n, b)
            digits = "0123456789abcdefghijklmnopqrstuvwxyz"[r] + digits
        said = ("-" if value < 0 else "") + (digits or "0")
        return reply(f"{shorten(str(number).strip(), 40)} in base {a} is {shorten(said, 120)} in base {b}.")

    def color_convert(self, color: str):
        text = str(color).strip().lower().lstrip("#")
        if text in COLOURS:
            r, g, b = COLOURS[text]
        elif re.fullmatch(r"[0-9a-f]{6}", text):
            r, g, b = (int(text[i : i + 2], 16) for i in (0, 2, 4))
        elif len(found := numbers(text)) == 3 and all(0 <= v <= 255 for v in found):
            r, g, b = (int(v) for v in found)
        else:
            return no("Give a colour as a name, a hex code like ff8800, or three numbers from 0 to 255.")
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        return reply(
            f"That colour is hex #{r:02x}{g:02x}{b:02x}, RGB {r}, {g}, {b}, hue {round(h * 360)} degrees, "
            f"saturation {round(s * 100)} percent, brightness {round(v * 100)} percent."
        )

    def paper_size(self, name: str):
        key = str(name).strip().lower().replace("paper", "").replace("size", "").strip()
        if key not in PAPER_MM:
            return no("I know A0 to A6, letter, legal and tabloid.")
        w, h = PAPER_MM[key]
        return reply(
            f"{key.upper() if key.startswith('a') else key.title()} is {w} by {h} millimetres, "
            f"{w / 25.4:.1f} by {h / 25.4:.1f} inches."
        )

    # ---- health and fitness
    def bmi(self, weight_kg: str, height_cm: str):
        w, h = (
            _positive(num(weight_kg, "the weight in kilograms"), "Weight"),
            _positive(num(height_cm, "the height in centimetres"), "Height"),
        )
        value = w / (h / 100) ** 2
        band = (
            "underweight"
            if value < 18.5
            else "in the healthy range"
            if value < 25
            else "overweight"
            if value < 30
            else "in the obese range"
        )
        return reply(f"Your BMI is {value:.1f}, which is {band}. It is a rough guide only.")

    def bmr(self, weight_kg: str, height_cm: str, age: str, sex: str = "female"):
        w, h, a = num(weight_kg, "the weight"), num(height_cm, "the height"), _positive(num(age, "the age"), "Age")
        said = str(sex or "").strip().lower()
        male = said.startswith("m")
        base = 10 * w + 6.25 * h - 5 * a + (5 if male else -161)
        assumed = "" if said.startswith(("m", "f")) else " I assumed female because no sex was given."
        return reply(
            f"For a {'man' if male else 'woman'}, resting energy use is about {round(base)} calories a day; with "
            f"light activity about {round(base * 1.375)}. It is an estimate, not medical advice.{assumed}"
        )

    def heart_rate_zones(self, age: str):
        top = 220 - _positive(num(age, "the age"), "Age")
        zones = [
            ("warm-up", 0.5, 0.6),
            ("fat burn", 0.6, 0.7),
            ("cardio", 0.7, 0.8),
            ("hard", 0.8, 0.9),
            ("maximum", 0.9, 1.0),
        ]
        return reply(
            f"Estimated maximum heart rate {round(top)}. "
            + "; ".join(f"{n} {round(top * a)} to {round(top * b)}" for n, a, b in zones)
            + "."
        )

    def pace_calculator(self, distance_km: str, minutes: str):
        d, m = (
            _positive(num(distance_km, "the distance"), "Distance"),
            _positive(num(minutes, "the time in minutes"), "Time"),
        )
        minutes_per_km, seconds_per_km = divmod(round(m / d * 60), 60)
        return reply(
            f"{fmt(d)} km in {units(m, 'minute')} is a pace of {minutes_per_km}:{seconds_per_km:02d} per km, "
            f"{fmt(d / (m / 60))} km an hour."
        )

    def wind_chill(self, temperature_c: str, wind_kmh: str):
        t, v = num(temperature_c, "the temperature"), num(wind_kmh, "the wind speed")
        if t > 10 or v <= 4.8:
            return reply("Wind chill only applies at 10 degrees or colder with wind above 5 kilometres an hour.")
        chill = 13.12 + 0.6215 * t - 11.37 * v**0.16 + 0.3965 * t * v**0.16
        return reply(f"It will feel like {chill:.0f} degrees Celsius.")

    # ---- cooking
    def recipe_scale(self, amount: str, from_servings: str, to_servings: str):
        a, f, t = (
            num(amount, "the amount"),
            _positive(num(from_servings, "the servings"), "Servings"),
            num(to_servings, "the new servings"),
        )
        return reply(f"{fmt(a)} for {units(f, 'serving')} becomes {fmt(a * t / f)} for {units(t, 'serving')}.")

    def cooking_convert(self, amount: str, from_unit: str, to_unit: str):
        a = num(amount)
        f, t = (
            re.sub(r"s$|\.|\s", "", str(u).lower().replace("fluid ounce", "floz").replace("fl oz", "floz"))
            for u in (from_unit, to_unit)
        )
        for table in (VOLUME_ML, WEIGHT_G):
            if f in table and t in table:
                return reply(f"{fmt(a)} {from_unit} is {fmt(a * table[f] / table[t], 3)} {to_unit}.")
        if (f in VOLUME_ML and t in WEIGHT_G) or (f in WEIGHT_G and t in VOLUME_ML):
            return no("That mixes volume and weight, which depends on the ingredient.")
        return no(
            "I know teaspoons, tablespoons, cups, fluid ounces, pints, quarts, gallons, millilitres, litres, "
            "grams, kilograms, ounces and pounds."
        )

    # ---- dates and times
    def add_time(self, start: str, hours: str = "0", minutes: str = "0"):
        h, m = parse_clock(start)
        moment = datetime(2000, 1, 1, h, m) + timedelta(hours=num(hours or "0"), minutes=num(minutes or "0"))
        days = (moment.date() - date(2000, 1, 1)).days
        return reply(
            f"That is {clock_text(moment)}"
            + (
                " the next day"
                if days == 1
                else f" {days} days later"
                if days > 1
                else " the day before"
                if days == -1
                else f" {-days} days earlier"
                if days < -1
                else ""
            )
            + "."
        )

    def time_difference(self, start: str, end: str):
        (h1, m1), (h2, m2) = parse_clock(start), parse_clock(end)
        minutes = (h2 * 60 + m2 - h1 * 60 - m1) % (24 * 60)
        return reply(f"From {start} to {end} is {units(minutes // 60, 'hour')} and {units(minutes % 60, 'minute')}.")

    def age_from_birthdate(self, birthdate: str):
        born, today = parse_date(birthdate, self._today()), self._today()
        if born > today:
            return no("That date is in the future.")
        years = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
        nxt = _on_year(today.year, born)
        if nxt <= today:
            nxt = _on_year(today.year + 1, born)
        left = (nxt - today).days
        on_the_day = _on_year(today.year, born) == today
        return reply(
            f"Born {born:%d %B %Y}, you are {units(years, 'year')} old, {units((today - born).days, 'day')}. "
            + ("Today is the birthday." if on_the_day else f"The next birthday is in {units(left, 'day')}.")
        )

    def week_number(self, day: str = "today"):
        d = parse_date(day or "today", self._today())
        return reply(
            f"{d:%A %d %B %Y} is in week {d.isocalendar()[1]} of {d.isocalendar()[0]}, "
            f"day {d.timetuple().tm_yday} of the year."
        )

    def leap_year(self, year: str):
        y = int(num(year, "the year"))
        leap = y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)
        return reply(f"{y} {'is' if leap else 'is not'} a leap year.")

    def business_days_between(self, start: str, end: str):
        a, b = parse_date(start, self._today()), parse_date(end, self._today())
        if b < a:
            a, b = b, a
        days = sum(1 for n in range((b - a).days) if (a + timedelta(days=n)).weekday() < 5)
        return reply(
            f"There {'is' if days == 1 else 'are'} {units(days, 'working day')} from {a:%d %B} to {b:%d %B %Y}, "
            "counting weekends off and no holidays."
        )

    def add_business_days(self, start: str, days: str):
        d, left = parse_date(start, self._today()), int(num(days, "the days"))
        if abs(left) > MAX_BUSINESS_DAYS:
            return no("That is too many days for me to count.")
        step = 1 if left >= 0 else -1
        while left:
            d += timedelta(days=step)
            if d.weekday() < 5:
                left -= step
        return reply(f"That lands on {d:%A %d %B %Y}, skipping weekends but not holidays.")

    def easter_date(self, year: str):
        y = int(num(year, "the year"))
        if y < 1583:
            return no("Easter dates by this calendar start in 1583.")
        a, b, c = y % 19, y // 100, y % 100
        d, e = b // 4, b % 4
        g = (8 * b + 13) // 25
        h = (19 * a + b - d - g + 15) % 30
        i, k = c // 4, c % 4
        L = (32 + 2 * e + 2 * i - h - k) % 7
        m = (a + 11 * h + 19 * L) // 433
        month, day = divmod(h + L - 7 * m + 114, 31)
        return reply(f"Easter Sunday in {y} is {date(y, month, day + 1):%A %d %B}.")

    def moon_phase(self, day: str = "today"):
        d = parse_date(day or "today", self._today())
        age = (d - date(2000, 1, 6)).days % 29.530588853
        name = PHASES[int((age / 29.530588853 * 8) + 0.5) % 8]
        return reply(f"On {d:%d %B %Y} the moon is a {name}, about {age:.0f} days into its cycle.")

    def zodiac_sign(self, day: str):
        d = parse_date(day, self._today())
        for month, last, sign in ZODIAC:
            if (d.month, d.day) <= (month, last):
                return reply(f"{d:%d %B} is {sign}.")
        return reply(f"{d:%d %B} is Capricorn.")

    def chinese_zodiac(self, year: str):
        y = int(num(year, "the year"))
        if y < 1:
            return no("Give me a year from 1 onwards.")
        return reply(
            f"{y} is the year of the {CHINESE[(y - 4) % 12]}, by the calendar year; the lunar new year can shift it "
            "for January and February births."
        )

    def unix_timestamp(self, day: str = "today"):
        d = parse_date(day or "today", self._today())
        try:
            stamp, zone = int(datetime(d.year, d.month, d.day).timestamp()), "your local time"
        except (OSError, OverflowError, ValueError):  # Windows cannot convert local times before 1970
            stamp, zone = (d - date(1970, 1, 1)).days * 86400, "UTC"
        return reply(f"Midnight at the start of {d:%d %B %Y}, {zone}, is Unix timestamp {stamp}.")

    def tools(self):
        spec = {
            "percent_of": ("What a percentage of a number is.", self.percent_of, ["percent", "number"]),
            "percent_change": ("Percentage change between two values.", self.percent_change, ["old", "new"]),
            "add_percent": (
                "Add a percentage such as tax or markup to a number.",
                self.add_percent,
                ["number", "percent"],
            ),
            "discount_price": ("Price after a percentage discount.", self.discount_price, ["price", "percent"]),
            "tip_amount": ("Tip and total for a bill.", self.tip_amount, ["bill", "percent"]),
            "loan_payment": (
                "Monthly payment on a loan; amount, yearly rate percent, years.",
                self.loan_payment,
                ["principal", "rate", "years"],
            ),
            "compound_interest": (
                "Growth with compound interest.",
                self.compound_interest,
                ["principal", "rate", "years", "per_year"],
            ),
            "simple_interest": ("Simple interest earned.", self.simple_interest, ["principal", "rate", "years"]),
            "savings_goal": (
                "Monthly saving needed to reach a goal.",
                self.savings_goal,
                ["target", "months", "saved"],
            ),
            "hourly_to_salary": (
                "Yearly pay from an hourly rate.",
                self.hourly_to_salary,
                ["hourly", "hours_per_week"],
            ),
            "salary_to_hourly": (
                "Hourly pay from a yearly salary.",
                self.salary_to_hourly,
                ["salary", "hours_per_week"],
            ),
            "fuel_cost": (
                "Cost of a trip from distance, litres per 100 km and price per litre.",
                self.fuel_cost,
                ["distance_km", "litres_per_100km", "price_per_litre"],
            ),
            "grade_needed": (
                "The score needed on the last piece to reach a target grade.",
                self.grade_needed,
                ["current", "weight", "target"],
            ),
            "sum_numbers": ("Add up the numbers in a sentence.", self.sum_numbers, ["numbers_text"]),
            "average_numbers": ("Average of the numbers in a sentence.", self.average_numbers, ["numbers_text"]),
            "median_numbers": ("Median of the numbers in a sentence.", self.median_numbers, ["numbers_text"]),
            "min_max_numbers": ("Smallest and largest of some numbers.", self.min_max_numbers, ["numbers_text"]),
            "gcd_lcm": ("Greatest common divisor and least common multiple.", self.gcd_lcm, ["a", "b"]),
            "prime_check": ("Whether a number is prime.", self.prime_check, ["number"]),
            "factorial": ("Factorial of a number.", self.factorial, ["number"]),
            "number_to_words": ("Spell a number in words.", self.number_to_words, ["number"]),
            "roman_numeral": ("Convert to or from Roman numerals.", self.roman_numeral, ["value"]),
            "base_convert": (
                "Convert a number between bases such as binary and hex.",
                self.base_convert,
                ["number", "from_base", "to_base"],
            ),
            "color_convert": (
                "A colour as hex, RGB and hue; by name, hex or three numbers.",
                self.color_convert,
                ["color"],
            ),
            "paper_size": ("Size of A4, letter and other paper.", self.paper_size, ["name"]),
            "bmi": ("Body mass index from kilograms and centimetres.", self.bmi, ["weight_kg", "height_cm"]),
            "bmr": ("Resting calories a day.", self.bmr, ["weight_kg", "height_cm", "age", "sex"]),
            "heart_rate_zones": ("Heart rate training zones for an age.", self.heart_rate_zones, ["age"]),
            "pace_calculator": (
                "Running pace and speed from distance and minutes.",
                self.pace_calculator,
                ["distance_km", "minutes"],
            ),
            "wind_chill": ("How cold it feels with wind.", self.wind_chill, ["temperature_c", "wind_kmh"]),
            "recipe_scale": (
                "Scale a recipe amount to a different number of servings.",
                self.recipe_scale,
                ["amount", "from_servings", "to_servings"],
            ),
            "cooking_convert": (
                "Convert cooking units: cups, spoons, millilitres, grams, ounces.",
                self.cooking_convert,
                ["amount", "from_unit", "to_unit"],
            ),
            "add_time": ("Clock time after adding hours and minutes.", self.add_time, ["start", "hours", "minutes"]),
            "time_difference": ("Hours and minutes between two clock times.", self.time_difference, ["start", "end"]),
            "age_from_birthdate": ("Age and days to the next birthday.", self.age_from_birthdate, ["birthdate"]),
            "week_number": ("Week and day of the year for a date.", self.week_number, ["day"]),
            "leap_year": ("Whether a year is a leap year.", self.leap_year, ["year"]),
            "business_days_between": (
                "Working days between two dates.",
                self.business_days_between,
                ["start", "end"],
            ),
            "add_business_days": ("The date some working days away.", self.add_business_days, ["start", "days"]),
            "easter_date": ("Date of Easter Sunday in a year.", self.easter_date, ["year"]),
            "moon_phase": ("The moon phase on a date.", self.moon_phase, ["day"]),
            "zodiac_sign": ("Star sign for a date.", self.zodiac_sign, ["day"]),
            "chinese_zodiac": ("Chinese zodiac animal for a year.", self.chinese_zodiac, ["year"]),
            "unix_timestamp": ("Unix timestamp for a date.", self.unix_timestamp, ["day"]),
        }
        return {
            name: Tool(text, _safely(function), {field: S for field in fields}, tuple(fields[: _required(name)]))
            for name, (text, function, fields) in spec.items()
        }


def _safely(function):
    """A sum that cannot be worked out (too big, divides by zero) is a spoken error, never a crash."""

    @functools.wraps(function)
    def run(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except (ZeroDivisionError, OverflowError) as error:
            raise ValueError("That sum does not work out; the numbers are too large or divide by zero") from error

    return run


# How many leading fields of each tool are required; the rest have defaults.
_OPTIONAL_FROM = {
    "tip_amount": 1,
    "compound_interest": 3,
    "savings_goal": 2,
    "hourly_to_salary": 1,
    "salary_to_hourly": 1,
    "bmr": 3,
    "base_convert": 1,
    "add_time": 1,
    "week_number": 0,
    "moon_phase": 0,
    "unix_timestamp": 0,
}


def _required(name: str) -> int:
    return _OPTIONAL_FROM.get(name, 99)
