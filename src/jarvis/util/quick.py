"""Instant answers that need no model: maths helpers, dates, text tricks, chance, jokes and world clocks.

Each rule is a pattern and a function; the first pattern that matches the whole sentence answers it.
"""
import math
import random
import re
import secrets
from calendar import isleap, monthrange
from datetime import datetime, timedelta, timezone

_RANDOM = random.SystemRandom()
NUMBER = r"(-?\d+(?:\.\d+)?)"
MAX_ITEMS = 30
MAX_TEXT = 300

JOKES = (
    "Why do programmers prefer dark mode? Because light attracts bugs.",
    "I told my computer I needed a break, and it said no problem, it would go to sleep.",
    "Why was the computer cold? It left its Windows open.",
    "There are 10 kinds of people: those who understand binary and those who do not.",
    "Why did the developer go broke? He used up all his cache.",
    "A SQL query walks into a bar, goes up to two tables and asks: can I join you?",
    "Why did the scarecrow win an award? He was outstanding in his field.",
    "I would tell you a UDP joke, but you might not get it.",
    "Why do Java developers wear glasses? Because they do not C sharp.",
    "My password is the last four digits of pi. Nobody has ever guessed it.",
)
FACTS = (
    "Honey never spoils; edible honey has been found in ancient Egyptian tombs.",
    "A day on Venus is longer than its year.",
    "Octopuses have three hearts and blue blood.",
    "Bananas are berries, but strawberries are not.",
    "The Eiffel Tower grows by up to 15 centimetres in summer as the iron expands.",
    "There are more possible chess games than atoms in the observable universe.",
    "Sharks are older than trees.",
    "A group of flamingos is called a flamboyance.",
    "Light from the Sun takes about 8 minutes and 20 seconds to reach Earth.",
    "The first computer bug was a real moth, found in a relay in 1947.",
)
QUOTES = (
    "The best way to predict the future is to invent it. Alan Kay.",
    "Simplicity is the soul of efficiency. Austin Freeman.",
    "Well begun is half done. Aristotle.",
    "What we think, we become. The Buddha.",
    "It always seems impossible until it is done. Nelson Mandela.",
    "Stay hungry, stay foolish. Stewart Brand.",
)
BALL = ("It is certain.", "Without a doubt.", "Yes, definitely.", "Most likely.", "Ask again later.",
        "Cannot predict now.", "Do not count on it.", "My sources say no.", "Very doubtful.")
# Cities without daylight saving time, so a fixed offset is right all year. Others are left to the model.
CITIES = {"tokyo": 9, "seoul": 9, "beijing": 8, "shanghai": 8, "hong kong": 8, "singapore": 8, "manila": 8,
          "kuala lumpur": 8, "bangkok": 7, "jakarta": 7, "dhaka": 6, "karachi": 5, "lahore": 5, "islamabad": 5,
          "delhi": 5.5, "mumbai": 5.5, "dubai": 4, "doha": 3, "riyadh": 3, "nairobi": 3, "lagos": 1, "utc": 0}
ROMAN = ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"),
         (9, "IX"), (5, "V"), (4, "IV"), (1, "I"))


def _num(text: str) -> float:
    value = float(text)
    return int(value) if value.is_integer() else value


def _fmt(value: float) -> str:
    return f"{value:.10g}"


def _items(text: str) -> list[str]:
    parts = re.split(r",| or | and ", text, flags=re.I)
    return [p.strip(" '\"") for p in parts if p.strip(" '\"")][:MAX_ITEMS]


def _numbers(text: str) -> list[float]:
    found = re.findall(r"-?\d+(?:\.\d+)?", text)
    return [float(n) for n in found][:MAX_ITEMS]


def _roman(n: int) -> str:
    out = ""
    for value, letters in ROMAN:
        while n >= value:
            out, n = out + letters, n - value
    return out


def _prime(n: int) -> bool:
    return n > 1 and all(n % d for d in range(2, math.isqrt(n) + 1))


def _city_time(city: str, now: datetime) -> str | None:
    offset = CITIES.get(city.lower().strip())
    if offset is None:
        return None
    there = now.astimezone(timezone(timedelta(hours=offset)))
    return f"It is {there:%H:%M} on {there:%A} in {city.strip().title()}."


def _date_after(amount: str, unit: str, sign: int, now: datetime) -> str:
    days = int(amount) * {"day": 1, "week": 7}[unit.lower()]
    return f"{now + timedelta(days=sign * days):%A, %d %B %Y}."


def _weekday_of(day: str, month: str, year: str | None, now: datetime) -> str | None:
    try:
        when = datetime.strptime(f"{day} {month} {year or now.year}", "%d %B %Y")
    except ValueError:
        try:
            when = datetime.strptime(f"{day} {month[:3]} {year or now.year}", "%d %b %Y")
        except ValueError:
            return None
    return f"{when:%d %B %Y} is a {when:%A}."


def _percent_change(a: str, b: str) -> str | None:
    old, new = float(a), float(b)
    if old == 0:
        return None
    change = (new - old) / abs(old) * 100
    return f"That is {'an increase' if change >= 0 else 'a decrease'} of {abs(change):.2f} percent."


def _tip(bill: str, percent: str) -> str:
    tip = float(bill) * float(percent) / 100
    return f"The tip is {tip:.2f}, for a total of {float(bill) + tip:.2f}."


def _split(total: str, people: str) -> str | None:
    return f"Each person pays {float(total) / int(people):.2f}." if int(people) > 0 else None


def _rps() -> str:
    mine, theirs = _RANDOM.choice(("rock", "paper", "scissors")), _RANDOM.choice(("rock", "paper", "scissors"))
    beats = {"rock": "scissors", "paper": "rock", "scissors": "paper"}
    outcome = "It is a draw." if mine == theirs else ("I win." if beats[mine] == theirs else "You win.")
    return f"I play {mine}, you play {theirs}. {outcome}"


def _palindrome(text: str) -> str:
    letters = re.sub(r"[^a-z0-9]", "", text.lower())
    is_one = bool(letters) and letters == letters[::-1]
    return f"Yes, {text} is a palindrome." if is_one else f"No, {text} is not a palindrome."


def _yes_no(question: bool, yes: str, no: str) -> str:
    return yes if question else no


def _stat(function, m):
    found = _numbers(m[1])
    return _fmt(function(found)) if found else None


def _month_days(name: str, now: datetime) -> str | None:
    for number in range(1, 13):
        if datetime(2000, number, 1).strftime("%B").lower() == name.lower():
            return f"{name.title()} has {monthrange(now.year, number)[1]} days."
    return None


def _fixed(function):
    """Adapt a no-argument answer to the (match, now) shape of the rule table."""
    return lambda m, now: function()


def _text_rule(function, limit=MAX_TEXT):
    return lambda m, now: function(m[1]) if len(m[1]) <= limit else None


def _either(m, now, convert):
    return convert(int(m[1] or m[2]))


RULES = (
    (r"tell me a joke|(?:say|give me) a joke|joke", _fixed(lambda: _RANDOM.choice(JOKES))),
    (r"(?:tell me |give me )?(?:a |an )?(?:fun |random |interesting )?fact", _fixed(lambda: _RANDOM.choice(FACTS))),
    (r"(?:give me |tell me )?(?:a |an )?(?:inspirational |motivational )?quote(?: of the day)?",
     _fixed(lambda: _RANDOM.choice(QUOTES))),
    (r"(?:magic )?8[- ]?ball.*|shake the magic ball", _fixed(lambda: _RANDOM.choice(BALL))),
    (r"(?:play )?rock,? paper,? scissors", _fixed(_rps)),
    (r"(?:pick|choose|select) (?:one )?(?:of|between|from) (.+)",
     lambda m, now: f"I pick {_RANDOM.choice(_items(m[1]))}." if len(_items(m[1])) > 1 else None),
    (r"shuffle (?!(?:the |my |these |this )?(?:list|names|items|order|clipboard)\b)(.+)",
     lambda m, now: ", ".join(_RANDOM.sample(_items(m[1]), len(_items(m[1]))))),
    (r"(?:give me |pick )?a random number", _fixed(lambda: f"{_RANDOM.randint(1, 100)}.")),
    (r"(?:give me |pick )?a random letter", _fixed(lambda: _RANDOM.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ") + ".")),
    (r"(?:give me |pick )?a random colou?r", _fixed(lambda: "#" + secrets.token_hex(3).upper())),
    (rf"square root of {NUMBER}", lambda m, now: _fmt(math.sqrt(float(m[1]))) if float(m[1]) >= 0 else None),
    (rf"(?:what is |what's )?{NUMBER} squared", lambda m, now: _fmt(float(m[1]) ** 2)),
    (rf"(?:what is |what's )?{NUMBER} cubed", lambda m, now: _fmt(float(m[1]) ** 3)),
    (r"factorial of (\d+)", lambda m, now: str(math.factorial(int(m[1]))) if int(m[1]) <= 20 else None),
    (r"is (\d+) (?:a )?prime(?: number)?",
     lambda m, now: _yes_no(_prime(int(m[1])), f"Yes, {m[1]} is prime.", f"No, {m[1]} is not prime.")),
    (r"is (\d{1,4}) a leap year",
     lambda m, now: _yes_no(isleap(int(m[1])), f"Yes, {m[1]} is a leap year.", f"No, {m[1]} is not a leap year.")),
    (r"is (?:it|this year) a leap year",
     lambda m, now: _yes_no(isleap(now.year), "Yes, this year is a leap year.", "No, this year is not a leap year.")),
    (rf"(?:what is |what's )?(?:the )?percent(?:age)? change from {NUMBER} to {NUMBER}",
     lambda m, now: _percent_change(m[1], m[2])),
    (rf"(?:what is |what's )?(?:the )?tip on {NUMBER} at {NUMBER} ?(?:%|percent)", lambda m, now: _tip(m[1], m[2])),
    (rf"split {NUMBER} (?:among|between|by|into)\s*(\d+)(?: people| ways)?", lambda m, now: _split(m[1], m[2])),
    (r"(?:average|mean) of (.+)", lambda m, now: _stat(lambda v: sum(v) / len(v), m)),
    (r"(?:sum|total) of (.+)", lambda m, now: _stat(sum, m)),
    (r"(?:max|maximum|largest|biggest) of (.+)", lambda m, now: _stat(max, m)),
    (r"(?:min|minimum|smallest) of (.+)", lambda m, now: _stat(min, m)),
    (r"sort (?:the )?numbers (.+)",
     lambda m, now: ", ".join(_fmt(n) for n in sorted(_numbers(m[1]))) if _numbers(m[1]) else None),
    (r"(?:what is |what's )?(\d+) in binary|binary (?:of|for) (\d+)",
     lambda m, now: _either(m, now, lambda n: bin(n)[2:])),
    (r"(?:what is |what's )?(\d+) in hex(?:adecimal)?|hex(?:adecimal)? (?:of|for) (\d+)",
     lambda m, now: _either(m, now, lambda n: hex(n)[2:].upper())),
    (r"(?:what is |what's )?(?:binary )?([01]{2,32}) (?:in binary )?to decimal", lambda m, now: str(int(m[1], 2))),
    (r"(?:what is |what's )?(\d{1,4}) in roman numerals|roman numerals? (?:of|for) (\d{1,4})",
     lambda m, now: _either(m, now, lambda n: _roman(n) if 1 <= n <= 3999 else None)),
    (r"reverse (?!(?:this|that|these|those|it|the|my)\b)(.+)", _text_rule(lambda t: t[::-1])),
    (r"spell (?!.*\b(?:phonetic|nato)\b)(.+)", _text_rule(lambda t: " ".join(t.upper().replace(" ", "")), 40)),
    (r"(?:make |turn )?(?:this |the text )?(?:upper ?case|capitali[sz]e) (.+)", _text_rule(str.upper)),
    (r"(?:make |turn )?(?:this |the text )?lower ?case (.+)", _text_rule(str.lower)),
    (r"count (?:the )?(characters|letters|words) in ['\"](.+)['\"]",
     lambda m, now: str(len(m[2].split()) if m[1] == "words" else len(m[2]))),
    (r"is (?!(?:this|that|it|the|my)\b)['\"]?(.+?)['\"]? a palindrome", lambda m, now: _palindrome(m[1])),
    (r"what week (?:of the year )?is it|what is the week number|which week is it",
     lambda m, now: f"It is week {now.isocalendar().week} of {now.year}."),
    (r"what(?:'s| is) the date in (\d+) (day|week)s?", lambda m, now: _date_after(m[1], m[2], 1, now)),
    (r"what was the date (\d+) (day|week)s? ago", lambda m, now: _date_after(m[1], m[2], -1, now)),
    (r"what day (?:is|was|will) (?:it )?(?:be )?(?:on )?(\d{1,2})(?:st|nd|rd|th)? ([a-z]+)(?: (\d{4}))?",
     lambda m, now: _weekday_of(m[1], m[2], m[3], now)),
    (r"how many days (?:are )?in ([a-z]+)", lambda m, now: _month_days(m[1], now)),
    (r"what time is it in ([a-z ]+)|what(?:'s| is) the time in ([a-z ]+)|time in ([a-z ]+)",
     lambda m, now: _city_time(m[1] or m[2] or m[3], now)),
)
_COMPILED = tuple((re.compile(pattern, re.I), function) for pattern, function in RULES)


def quick_answer(text: str, now: datetime | None = None) -> str | None:
    """The instant answer to a short sentence, or None when no rule recognises it."""
    text = text.strip().rstrip(".?!")
    if not text or len(text) > MAX_TEXT + 40:
        return None
    now = now or datetime.now().astimezone()
    for pattern, function in _COMPILED:
        match = pattern.fullmatch(text)
        if match:
            try:
                answer = function(match, now)
            except (ValueError, ZeroDivisionError, OverflowError):
                return None
            if answer:
                return answer
    return None
