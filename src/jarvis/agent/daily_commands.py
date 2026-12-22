"""Spoken requests for the everyday skill packs: sums and money, dates, text jobs, trackers, choices, the machine.

Every tool of those packs has at least one natural phrase. The phrases live in one table, ``CATALOG``: the tool, a
pattern whose named groups are the tool's field names, an example sentence, and sometimes a small fix-up for units
("2 glasses" is 500 ml, "hex" is base 16). Groups that start with an underscore are only read by the fix-up, and a
field named twice in one pattern is merged. Numbers reach the tools as strings, as the packs expect.
Each pattern must match the whole sentence, and phrases the older rules already own are left to them.
"""
import re
from datetime import date
from typing import NamedTuple

from ..models.types import Call

_ONE_WORDS = "one two three four five six seven eight nine"
_TEEN_WORDS = "ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen"
_TEN_WORDS = "twenty thirty forty fifty sixty seventy eighty ninety"
_ONES, _TEENS, _TENS = _ONE_WORDS.split(), _TEEN_WORDS.split(), _TEN_WORDS.split()
_VALUES = {word: number for number, word in enumerate(["zero", *_ONES, *_TEENS])}
_VALUES |= {word: (index + 2) * 10 for index, word in enumerate(_TENS)}
_WORD = (rf"(?:a hundred|(?:{'|'.join(_ONES)}) hundred|(?:{'|'.join(_TENS)})(?:[ -](?:{'|'.join(_ONES)}))?"
         rf"|(?:{'|'.join(['zero', *_TEENS, *_ONES][::-1])})(?: and a half)?|half)")
_NUMBER = rf"(?:-?\d[\d,]*(?:\.\d+)?|-?\.\d+|{_WORD})"
_CURRENCY = r"(?:dollars?|bucks|pounds|euros?|rupees|quid)"
_MONEY = rf"(?:[$£€]|rs\.? ?)?{_NUMBER}"
_LIST = rf"{_NUMBER}(?:(?:\s*,\s*(?:and\s+)?|\s+and\s+|\s+plus\s+|\s+){_NUMBER})+"
_MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|"
          r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
_DATE = (rf"(?:\d{{1,2}}(?:st|nd|rd|th)? (?:of )?{_MONTH}(?:,? \d{{4}})?|{_MONTH} \d{{1,2}}(?:st|nd|rd|th)?"
         rf"(?:,? \d{{4}})?|\d{{4}}-\d{{1,2}}-\d{{1,2}}|\d{{1,2}}/\d{{1,2}}/\d{{4}}|today|tomorrow|yesterday)")
_CLOCK = r"(?:\d{1,2}(?::\d{2})? ?(?:am|pm|a\.m\.|p\.m\.)|\d{1,2}:\d{2}|noon|midnight)"
_PATH = (r"(?:\"[^\"]+\"|'[^']+'|[A-Za-z]:[\\/][^\"]*?|~[\\/][^\"]*?|\.{1,2}[\\/][^\"]*?|[\w.-]+(?:[\\/][\w .-]+)*)")
_FILE = r"(?:\"[^\"]+\"|'[^']+'|[A-Za-z]:[\\/][^\"]*?\.\w{1,5}|~[\\/][^\"]*?\.\w{1,5}|[\w .\\/-]*\w\.\w{1,5})"
# What "this" means for the text tools: the words said, or else whatever is on the clipboard.
_THIS = (r"(?:this|that|it|these|those)(?: (?:text|lines|list|paragraph|sentence|selection))?"
         r"|(?:the|my) (?:clipboard|copied text|selected text|text|lines|list|selection)|what i copied")
_TEXT_THIS = (r"(?:this|that|these|those) (?:text|lines|list|paragraph|sentence|selection)|"
              r"(?:the|my) (?:clipboard|copied text|selected text|text|lines|list|selection)|what i copied")
_INLINE = r"(?:[:,] ?(?P<text>.+))?"
_WHEN = (r"(?: (?P<_span>today|this week|this month|last week|(?:in|over|for) the (?:last|past) (?:week|month)|"
         r"(?:in|over|for) the (?:last|past) [days:N] days))?")
_AHEAD = (r"(?: (?P<_span>soon|today|this week|this month|(?:in|within) the next [days:N] days|in [days:N] days))?")
_UNIT_NAMES = (r"teaspoons?|tsp|tablespoons?|tbsp|cups?|pints?|quarts?|gallons?|fluid ounces?|fl oz|ml|millilitres?|"
               r"milliliters?|litres?|liters?|grams?|kilograms?|ounces?|pounds?|oz|lbs?|g|kg")
_CONSTANTS = {"THIS": _THIS, "TEXTTHIS": _TEXT_THIS, "INLINE": _INLINE, "WHEN": _WHEN, "AHEAD": _AHEAD,
              "UNITS": _UNIT_NAMES}
_SLOT = re.compile(r"\[(\w+):(\w+)\]")
_NAMED = re.compile(r"<([A-Z]+)>")
_GROUP = re.compile(r"\(\?P<(\w+)>")
_KINDS = {
    "N": _NUMBER, "L": _LIST, "D": _DATE, "C": _CLOCK, "T": r".+", "t": r".+?", "P": _PATH, "F": _FILE,
    "W": r"[\w'.-]+", "w": r"[\w'-]+(?: [\w'-]+)?",
}
# Fields that hold words, not numbers; every other value that is a spoken number is turned into digits.
_WORD_FIELDS = {
    "text", "query", "name", "items", "options", "names", "item", "who", "what", "match", "note", "detail", "first",
    "second", "kind", "meal", "choice", "folder", "path", "question", "color", "email", "url", "place", "direction",
    "date", "birthdate", "expires", "start", "end", "day", "case", "order", "algorithm", "sex", "period", "from_unit",
    "to_unit", "from_base", "to_base", "dose", "numbers_text",
}


class Entry(NamedTuple):
    tool: str
    pattern: "re.Pattern[str]"
    example: str
    fix: object = None


def _expand(template: str) -> str:
    def slot(found):
        name, kind = found[1], found[2]
        if kind == "M":
            return f"(?P<{name}>{_MONEY})(?: ?{_CURRENCY})?"
        return f"(?P<{name}>{_KINDS[kind]})"

    text = _SLOT.sub(slot, _NAMED.sub(lambda m: _CONSTANTS[m[1]], template))
    seen: dict[str, int] = {}

    def unique(found):
        seen[found[1]] = seen.get(found[1], 0) + 1
        return found[0] if seen[found[1]] == 1 else f"(?P<{found[1]}__{seen[found[1]]}>"

    return _GROUP.sub(unique, text)


def rule(tool: str, template: str, example: str, fix=None) -> Entry:
    return Entry(tool, re.compile(_expand(template), re.I), example, fix)


def spoken_number(text: str) -> str:
    """"twenty five" is 25, "a hundred" is 100, "half" is 0.5; anything else is returned as it was said."""
    said = text.strip().lower().replace("-", " ")
    half = said.endswith(" and a half")
    said = said.removesuffix(" and a half")
    words = said.split()
    total = None
    if said == "half":
        return "0.5"
    if said == "a hundred":
        total = 100
    elif len(words) == 2 and words[1] == "hundred" and words[0] in _VALUES:
        total = _VALUES[words[0]] * 100
    elif len(words) == 1 and words[0] in _VALUES:
        total = _VALUES[words[0]]
    elif len(words) == 2 and words[0] in _TENS and words[1] in _ONES:
        total = _VALUES[words[0]] + _VALUES[words[1]]
    if total is None:
        return text
    return str(total + 0.5) if half else str(total)


def _digits(text: str) -> str:
    """"1,200" is 1200; lists such as "3, 5" are left alone."""
    return text.replace(",", "") if re.fullmatch(r"-?\d{1,3}(?:,\d{3})+(?:\.\d+)?", text) else text


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip(" \"'.,;:")


def _plain(value: str) -> float:
    return float(spoken_number(value).replace(",", ""))


def _shown(value: float) -> str:
    return f"{value:.10g}"


# ---- fix-ups: each gets the cleaned groups and returns the tool's arguments, or None when it is not this tool
def _span(arguments: dict):
    span = arguments.pop("_span", "").lower()
    if span and "days" not in arguments:
        days = {"today": "1", "this month": "30"}.get(span)
        if "month" in span:
            days = "30"
        if "week" in span:
            days = "7"
        if days:
            arguments["days"] = days
    return arguments


def _water(arguments: dict):
    count, unit = arguments.get("_count", ""), arguments.get("_unit", "").lower()
    if not count and not unit:
        return {}
    amount = 1.0 if count.lower() in {"", "a", "an", "another", "one"} else _plain(count)
    per = 1
    for start, size in ((("l", "li"), 1000), (("glass", "cup"), 250), (("bottle",), 500)):
        if unit.startswith(start):
            per = size
            break
    return {"value": _shown(amount * per)}


def _case(arguments: dict):
    word = re.sub(r"[ -]", "", arguments["case"].lower())
    arguments["case"] = ({"allcaps": "upper", "capitalletters": "upper", "capitals": "upper", "swapped": "swap",
                          "inverted": "swap", "opposite": "swap"}.get(word) or word.removesuffix("case"))
    return arguments


def _sort(arguments: dict):
    if re.search(r"z to a|reverse|descending|backwards", arguments.pop("_how", ""), re.I):
        arguments["order"] = "z-a"
    return arguments


def _direction(arguments: dict):
    word = arguments.pop("_dir", "") or arguments.pop("_word", "")
    if word.lower().startswith(("de", "read")):
        arguments["direction"] = "decode"
    return arguments


def _decode(arguments: dict):
    arguments["direction"] = "decode"
    return arguments


def _algorithm(arguments: dict):
    arguments["algorithm"] = (arguments.get("algorithm") or "sha256").lower().replace("-", "")
    return arguments


_BASES = {"hex": "16", "hexadecimal": "16", "binary": "2", "octal": "8", "decimal": "10"}


def _bases(arguments: dict):
    for key in ("from_base", "to_base"):
        word = arguments.get(key, "").lower()
        if word:
            arguments[key] = _BASES.get(word) or word.removeprefix("base ").strip()
    arguments.setdefault("from_base", "10")
    return arguments


_FOLDERS = {"downloads": "~/Downloads", "documents": "~/Documents", "desktop": "~/Desktop", "pictures": "~/Pictures",
            "music": "~/Music", "videos": "~/Videos", "home": "~"}


def _folder(arguments: dict):
    name = re.sub(r"^(?:my|the) ", "", arguments["folder"].lower()).removesuffix(" folder").strip()
    arguments["folder"] = _FOLDERS.get(name, arguments["folder"])
    return arguments


def _date_text(arguments: dict):
    for key in ("birthdate", "date", "expires", "start", "end", "day"):
        if key in arguments:
            arguments[key] = re.sub(r"\bof ", "", arguments[key])
    return arguments


def _height(arguments: dict):
    unit = arguments.pop("_hunit", "cm").lower()
    if unit.startswith("m") and unit != "mm":
        arguments["height_cm"] = _shown(_plain(arguments["height_cm"]) * 100)
    return arguments


def _bmr(arguments: dict):
    arguments = _height(arguments)
    arguments["sex"] = "male" if arguments["sex"].lower() in {"man", "male", "guy", "boy"} else "female"
    return arguments


def _weight(arguments: dict):
    if arguments.pop("_unit", "").lower().startswith(("lb", "pound")):
        arguments["value"] = f"{_plain(arguments['value']) * 0.45359237:.1f}"
    return arguments


def _sleep(arguments: dict):
    if arguments.pop("_half", ""):
        arguments["value"] = _shown(_plain(arguments["value"]) + 0.5)
    return arguments


def _exercise(arguments: dict):
    if arguments.pop("_unit", "").lower().startswith("h"):
        arguments["value"] = _shown(_plain(arguments["value"]) * 60)
    if verb := arguments.pop("_verb", ""):
        arguments["note"] = verb.lower()
    return arguments


def _wind_chill(arguments: dict):
    arguments["temperature_c"] = re.sub(r"^minus ", "-", arguments["temperature_c"], flags=re.I)
    return arguments


def _add_time(arguments: dict):
    arguments["start"] = arguments["start"].replace(".", "")
    return arguments if arguments.get("hours") or arguments.get("minutes") else None


def _business(arguments: dict):
    arguments.setdefault("start", "today")
    return _date_text(arguments)


def _easter(arguments: dict):
    if "year" not in arguments:
        arguments["year"] = str(date.today().year + (1 if arguments.pop("_when", "").lower() == "next year" else 0))
    return arguments


def _interest(arguments: dict):
    per_year = {"daily": "365", "weekly": "52", "monthly": "12", "quarterly": "4", "yearly": "1", "annually": "1"}
    if found := per_year.get(arguments.pop("_how", "").lower()):
        arguments["per_year"] = found
    return arguments


def _lend(direction: str):
    return lambda arguments: {**arguments, "direction": direction}


def _returned(arguments: dict):
    return {"match": _clean(f"{arguments['_who']} {arguments['_what']}")}


def _kind(arguments: dict):
    word = arguments["kind"].lower()
    arguments["kind"] = {"warranties": "warranty", "gratitude entry": "gratitude", "car entry": "car"}.get(
        word, word.removesuffix("s"))
    return None if arguments["match"].lower() in {"it", "this", "that", "them", "everything", "all"} else arguments


def _inventory(arguments: dict):
    if re.match(r"(?:this|that|these|those|it|them)\b", arguments["item"], re.I):
        return None
    if re.search(r"\b(?:mind|silent|vibrate|touch|track|hand|focus)\b", arguments["place"], re.I):
        return None
    return arguments


def _person(key: str):
    def check(arguments: dict):
        words = {"my", "the", "this", "that", "your", "his", "her", "our", "their", "it", "who", "a", "an", "me"}
        return None if arguments[key].lower() in words else arguments

    return check


def _birthday(arguments: dict):
    return _date_text(arguments) if arguments["name"].lower() not in {"my", "your", "the", "his", "her"} else None


def _query(arguments: dict):
    if "query" in arguments:
        arguments["query"] = re.sub(r"^(?:my|the|a|an) ", "", arguments["query"], flags=re.I)
    return arguments


def _meal(arguments: dict):
    word = arguments.pop("_tonight", "") and "dinner"
    meal = arguments.get("meal", "").lower().replace("supper", "dinner")
    arguments["meal"] = meal or word or ""
    return arguments


def _workout(arguments: dict):
    word = arguments.get("kind", "").lower()
    arguments["kind"] = "stretch" if word.startswith("stretch") else "walk" if word.startswith("walk") else "short"
    return arguments


def _breathing(arguments: dict):
    word = arguments.get("kind", "").lower()
    arguments["kind"] = {"box": "box", "4-7-8": "478", "478": "478"}.get(word, "calm" if word else "")
    return arguments


def _calm(arguments: dict):
    return {"kind": "calm"}


def _plant(arguments: dict):
    name = re.sub(r"^(?:my|the|our|all my|all the) ", "", arguments.get("name", ""), flags=re.I)
    arguments["name"] = "" if name.lower() in {"plants", "plant", "all plants"} else name
    return arguments


def _csv(arguments: dict):
    return arguments if re.search(r"\.csv$", arguments["path"].strip("\"'"), re.I) else None


def _rps(arguments: dict):
    arguments["choice"] = arguments["choice"].lower()
    return arguments


CATALOG: tuple[Entry, ...] = (
    # ---- percentages and money. "what is 15 percent of 80", tips and splits are answered by the older rules.
    rule("percent_of", r"(?:find|figure out|take|get|work out for me) [percent:N] ?(?:percent|%) of [number:N]",
         "find 15 percent of 80"),
    rule("percent_of", r"[percent:N] ?(?:percent|%) of [number:N] is (?:what|how much)",
         "15 percent of 80 is how much"),
    rule("percent_change", r"(?:what(?:'s| is) )?(?:the )?(?:percent(?:age)? (?:change|increase|decrease|difference)|"
         r"how many percent (?:up|down)) (?:from|between) [old:N] (?:to|and) [new:N]",
         "what is the percentage change from 50 to 75"),
    rule("percent_change", r"(?:by )?what percent(?:age)? did (?:it|something|this) (?:go up|go down|rise|fall|change|"
         r"increase|decrease) from [old:N] to [new:N]", "by what percent did it go up from 50 to 75"),
    rule("add_percent", r"add [percent:N] ?(?:percent|%)(?: (?:vat|tax|gst|markup|interest))? to [number:M]",
         "add 15 percent to 80"),
    rule("add_percent", r"[number:M] (?:plus|with) [percent:N] ?(?:percent|%) (?:vat|tax|gst|markup)",
         "100 plus 20 percent tax"),
    rule("discount_price", r"(?:what(?:'s| is) )?(?:the )?(?:price|cost) of [price:M] with [percent:N] ?(?:percent|%) "
         r"off", "what is the price of 50 with 20 percent off"),
    rule("discount_price", r"(?:what(?:'s| is) )?(?:the price of )?[percent:N] ?(?:percent|%) (?:off|discount) "
    r"(?:on |of |from )?(?:a )?(?:price of )?[price:M]",
         "20 percent off 50"),
    rule("discount_price", r"(?:what(?:'s| is) )?(?:the )?(?:sale|discounted) price of [price:M] (?:at|with|after) "
         r"[percent:N] ?(?:percent|%)(?: off| discount)?", "sale price of 50 at 20 percent off"),
    rule("tip_amount", r"how much (?:should|do) i (?:tip|leave)(?: as a tip)? (?:on|for) (?:a )?(?:bill of )?[bill:M]"
         r"(?: (?:at|with) (?:a )?[percent:N] ?(?:percent|%))?", "how much should i tip on 84.50"),
    rule("tip_amount", r"what tip (?:should|do) i (?:leave|give|pay) (?:on|for) (?:a )?(?:bill of )?[bill:M]"
         r"(?: (?:at|with) (?:a )?[percent:N] ?(?:percent|%))?", "what tip should i leave on 84.50 at 18 percent"),
    rule("tip_amount", r"(?:what(?:'s| is) |work out )?(?:the |a )?tip on (?:a )?(?:bill of )?[bill:M]"
         r"(?: (?:at|with) (?:a )?[percent:N] ?(?:percent|%))?", "what is the tip on 84.50"),
    rule("loan_payment", r"(?:what(?:'s| is) )?(?:the |my )?(?:monthly )?(?:loan |mortgage )?payment (?:on|for) "
         r"(?:a )?[principal:M](?: loan| mortgage)? at [rate:N] ?(?:percent|%)(?: interest)? (?:for|over) "
         r"[years:N] years?", "monthly payment on a 20000 loan at 5 percent for 4 years"),
    rule("loan_payment", r"how much (?:is|would|will) (?:the |my )?(?:monthly )?(?:loan |mortgage )?payment (?:be )?"
         r"(?:on|for) (?:a )?[principal:M](?: loan| mortgage)? at [rate:N] ?(?:percent|%)(?: interest)? "
         r"(?:for|over) [years:N] years?", "how much is the monthly payment on a 250000 mortgage at 6.5 percent over "
         "30 years"),
    rule("compound_interest", r"(?:what(?:'s| is) )?(?:the )?compound interest (?:on|for|of) [principal:M] at "
         r"[rate:N] ?(?:percent|%)(?: interest)?(?: compounded (?P<_how>daily|weekly|monthly|quarterly|yearly|"
         r"annually))? (?:for|over) [years:N] years?(?: compounded (?P<_how>daily|weekly|monthly|quarterly|yearly|"
         r"annually))?", "compound interest on 5000 at 4 percent for 10 years", _interest),
    rule("simple_interest", r"(?:what(?:'s| is) )?(?:the )?simple interest (?:on|for|of) [principal:M] at [rate:N] ?"
         r"(?:percent|%)(?: interest)? (?:for|over) [years:N] years?",
         "simple interest on 5000 at 4 percent for 3 years"),
    rule("savings_goal", r"how much (?:do i need to|should i|must i) save (?:each|per|a|every) month to (?:reach|get|"
         r"hit|have) [target:M] in [months:N] months?(?: (?:if|when|with) i (?:have )?(?:already )?(?:saved|got) "
         r"[saved:M])?", "how much should i save a month to reach 5000 in 10 months"),
    rule("hourly_to_salary", r"(?:what(?:'s| is) )?[hourly:M] (?:an|a|per) hour (?:is|comes to|works out to|equals) "
         r"(?:how much )?(?:a|per|in a|as a) (?:year|yearly salary|salary)"
         r"(?: (?:at|with|for) [hours_per_week:N] hours? (?:a|per) week)?", "25 an hour is how much a year"),
    rule("hourly_to_salary", r"(?:convert|turn|change) [hourly:M] (?:an|a|per) hour (?:to|into) (?:a )?(?:yearly )?"
         r"(?:annual )?salary(?: (?:at|with|for) [hours_per_week:N] hours? (?:a|per) week)?",
         "convert 25 dollars an hour to a yearly salary"),
    rule("salary_to_hourly", r"(?:what(?:'s| is) )?[salary:M] (?:a|per) year (?:is|comes to|works out to|equals) "
         r"(?:how much )?(?:an|a|per) hour(?: (?:at|with|for) [hours_per_week:N] hours? (?:a|per) week)?",
         "60000 a year is how much an hour"),
    rule("salary_to_hourly", r"(?:convert|turn|change) (?:a |my )?[salary:M] (?:salary|a year|per year|yearly) (?:to|"
         r"into) (?:an )?(?:hourly|hourly rate|hourly pay|per hour)(?: (?:at|with|for) [hours_per_week:N] hours? "
         r"(?:a|per) week)?", "convert a 60000 salary to hourly"),
    rule("fuel_cost", r"(?:how much (?:will|would|does) )?(?:the )?(?:fuel|petrol|gas|diesel)(?: cost| costs)?(?: "
    r"for)? "
         r"(?:a )?[distance_km:N] ?(?:km|kilomet(?:re|er)s?)(?: trip)?(?: at| with| using)? "
         r"[litres_per_100km:N] (?:litres?|liters?) (?:per|a|every) (?:100|hundred)(?: ?km| kilomet(?:re|er)s?)?"
         r"(?: and| at|,| with)? [price_per_litre:M](?: per| a| /) (?:litre|liter)",
         "fuel cost for 300 km at 7 litres per 100 km and 1.5 per litre"),
    rule("grade_needed", r"what (?:grade |score |mark )?do i need (?:on|in) (?:the |my )?(?:final|exam|test)(?: exam)? "
         r"(?:worth|that(?:'s| is) worth|which is worth) [weight:N] ?(?:percent|%) to (?:get|reach|finish with|end "
         r"with|pass with) (?:an? )?[target:N](?: ?percent| ?%)? (?:if|when|since) (?:i have|i am at|i'm at|my "
         r"(?:current )?grade is|i currently have) [current:N](?: ?percent| ?%)?",
         "what do i need on the final worth 40 percent to get 80 if my current grade is 70"),
    # ---- numbers
    rule("sum_numbers", r"(?:add up|total up|what(?:'s| is) (?:the )?(?:sum|total) of|(?:the )?(?:sum|total) of) "
         r"[numbers_text:L]", "add up 3, 5 and 10"),
    rule("average_numbers", r"(?:what(?:'s| is) )?(?:the )?(?:average|mean) of [numbers_text:L]",
         "what is the average of 4, 8 and 15"),
    rule("median_numbers", r"(?:what(?:'s| is) )?(?:the )?median of [numbers_text:L]", "median of 4, 8, 15 and 16"),
    rule("min_max_numbers", r"(?:what(?:'s| is) )?(?:the )?(?:smallest|largest|biggest|lowest|highest|min(?:imum)?|"
         r"max(?:imum)?)(?: and (?:the )?(?:smallest|largest|biggest|lowest|highest|min(?:imum)?|max(?:imum)?))?"
         r"(?: number)? (?:of|in|from|among) [numbers_text:L]", "smallest and largest of 4, 8 and 15"),
    rule("gcd_lcm", r"(?:what(?:'s| is) )?(?:the )?(?:gcd|lcm|greatest common (?:divisor|factor)|highest common "
         r"factor|least common multiple|lowest common multiple)(?: and (?:the )?(?:gcd|lcm))? of [a:N] and [b:N]",
         "what is the gcd of 12 and 18"),
    rule("prime_check", r"is [number:N] (?:a )?prime(?: number)?", "is 97 a prime number"),
    rule("factorial", r"(?:what(?:'s| is) )?(?:the )?factorial of [number:N]", "what is the factorial of 6"),
    rule("factorial", r"(?:what(?:'s| is) )?[number:N] factorial", "what is 5 factorial"),
    rule("number_to_words", r"(?:spell out|say|spell) (?:the number )?[number:N](?: out)? in words|"
         r"(?:what(?:'s| is) )?(?:the number )?[number:N] in words", "what is 1234 in words"),
    rule("roman_numeral", r"(?:what(?:'s| is) )?(?:the )?[value:N] in roman numerals?|(?:convert|turn|change) "
         r"[value:N] (?:to|into) roman numerals?|(?:what(?:'s| is) )?(?:the )?roman numerals? (?:for|of) [value:N]",
         "what is 2024 in roman numerals"),
    rule("roman_numeral", r"(?:what(?:'s| is)|convert) (?:the )?(?P<value>[ivxlcdm]+) (?:in|from) roman(?: numerals?)?",
         "convert xiv from roman numerals"),
    rule("base_convert", r"(?:what(?:'s| is)|convert|express|write) (?:the number )?[number:N] "
         r"(?:in|to|into|as) (?P<to_base>hex(?:adecimal)?|binary|octal)", "what is 255 in hex", _bases),
    rule("base_convert", r"(?:what(?:'s| is)|convert) (?P<number>[0-9a-f]+) from (?P<from_base>hex(?:adecimal)?|binary|"
         r"octal|decimal|base \d{1,2}) (?:to|into|in) (?P<to_base>hex(?:adecimal)?|binary|octal|decimal|base \d{1,2})",
         "convert ff from hex to decimal", _bases),
    rule("color_convert", r"(?:convert|what(?:'s| is)|show me|tell me about) (?:the )?colou?r (?:code |value )?"
         r"(?P<color>#?[0-9a-f]{6}|[a-z]+|\d{1,3}(?:[ ,]+\d{1,3}){2})(?: (?:in|to|as) (?:hex|rgb|hsv|codes?))?",
         "convert the colour ff8800"),
    rule("color_convert", r"what(?:'s| is) the (?:hex|rgb) (?:code |value )?(?:of|for) (?:the )?(?:colou?r )?"
         r"(?P<color>#?[0-9a-f]{6}|[a-z]+)", "what is the hex code for orange"),
    rule("paper_size", r"(?:how big|what size|how large) is (?:an? )?(?P<name>a[0-6]|letter|legal|tabloid)"
         r"(?: paper| sized paper| size)?|(?:what are )?(?:the )?(?:dimensions|size) of (?:an? )?"
         r"(?P<name>a[0-6]|letter|legal|tabloid)(?: paper)?|(?P<name>a[0-6]|letter|legal|tabloid) paper "
         r"(?:size|dimensions)", "how big is a4 paper"),
    # ---- health, food and sport
    rule("bmi", r"(?:(?:what(?:'s| is)|calculate|work out|tell me) )?(?:my )?(?:bmi|body mass index)"
         r"(?: (?:at|for|with|if i (?:am|weigh)|when i weigh))? [weight_kg:N] ?(?:kg|kilos?|kilograms?)"
         r"(?:,? (?:and|at|with|is|i am|i'm|tall))? [height_cm:N] ?(?P<_hunit>cm|centimet(?:re|er)s?|m|met(?:re|er)s?)"
         r"(?: tall)?", "what's my bmi at 70 kilos and 175 centimetres", _height),
    rule("bmr", r"(?:what(?:'s| is)|calculate|work out) my bmr(?: for| if i(?: am|'m)?)?(?: an?)? [age:N][ -]years?[ -]"
         r"old (?P<sex>man|woman|male|female|guy|girl)(?: at| who weighs| weighing| with)? [weight_kg:N] ?"
         r"(?:kg|kilos?|kilograms?)(?:,? (?:and|at|with))? [height_cm:N] ?(?P<_hunit>cm|centimet(?:re|er)s?|m|"
         r"met(?:re|er)s?)(?: tall)?", "what is my bmr for a 30 year old man at 70 kg and 175 cm", _bmr),
    rule("heart_rate_zones", r"(?:what(?:'s| is| are) )?(?:my |the )?heart rate zones? (?:at|for)(?: (?:age|a))? "
         r"[age:N](?: years?[ -]old)?", "what are my heart rate zones at age 30"),
    rule("pace_calculator", r"(?:what(?:'s| is) )?(?:my )?pace (?:if|when) i (?:ran|run|jogged|walked) "
         r"[distance_km:N] ?(?:km|kilomet(?:re|er)s?) in [minutes:N] ?(?:minutes?|mins?)",
         "what is my pace if i ran 5 km in 28 minutes"),
    rule("pace_calculator", r"i (?:ran|jogged|walked|cycled) [distance_km:N] ?(?:km|kilomet(?:re|er)s?) in "
         r"[minutes:N] ?(?:minutes?|mins?),? (?:what(?:'s| is)|work out|calculate) my pace",
         "i ran 10 km in 55 minutes what is my pace"),
    rule("wind_chill", r"(?:what(?:'s| is) )?(?:the )?wind ?chill (?:at|for|when it is) (?P<temperature_c>(?:-|minus )?"
         r"\d+(?:\.\d+)?)(?: degrees?(?: celsius| c)?)?,? (?:with|and|in) (?:a )?(?:wind of )?[wind_kmh:N] ?"
         r"(?:km/h|kmh|kph|kilomet(?:re|er)s? an hour|kilomet(?:re|er)s? per hour)(?: wind)?",
         "what is the wind chill at minus 5 degrees with 20 km/h wind", _wind_chill),
    rule("recipe_scale", r"(?:scale|adjust|convert|change) [amount:N](?: [a-z]+)?(?: of [a-z ]+?)? from "
         r"[from_servings:N](?: servings?| people|portions?)? to [to_servings:N](?: servings?| people|portions?)?",
         "scale 200 grams of flour from 4 servings to 6"),
    rule("cooking_convert", r"(?:convert|change) [amount:N] (?P<from_unit><UNITS>) (?:to|into|in) (?P<to_unit><UNITS>)",
         "convert 2 cups to grams"),
    rule("cooking_convert", r"how many (?P<to_unit><UNITS>) (?:are )?(?:there )?in [amount:N] (?P<from_unit><UNITS>)",
         "how many grams are in 3 cups"),
    # ---- dates and times
    rule("add_time", r"add (?:[hours:N] hours?)?(?: ?(?:and )?[minutes:N] (?:minutes?|mins?))? to [start:C]",
         "add 3 hours and 20 minutes to 2:30 pm", _add_time),
    rule("add_time", r"what(?:'s| is) [start:C] plus (?:[hours:N] hours?)?(?: ?(?:and )?[minutes:N] "
         r"(?:minutes?|mins?))?", "what is 2:30 pm plus 3 hours", _add_time),
    rule("time_difference", r"(?:how many hours|how much time|how long|what(?:'s| is) the time difference)(?: is it)? "
         r"(?:between|from) [start:C] (?:and|to) [end:C]", "how many hours between 9 am and 5:30 pm"),
    rule("age_from_birthdate", r"how old (?:is someone|am i|is a person|would someone be)(?: if| who| that)?"
         r"(?: (?:i was|was|they were))? born (?:on )?[birthdate:D]", "how old am i if i was born on 14 march 1990",
         _date_text),
    rule("week_number", r"(?:what|which) week(?: number)?(?: of the year)? (?:is it|are we in)(?: now| today)?|"
         r"what(?:'s| is) the (?:current )?week number", "what week number is it"),
    rule("week_number", r"(?:what|which) week(?: number)?(?: of the year)? is [day:D]", "what week number is 14 march",
         _date_text),
    rule("leap_year", r"is [year:N] (?:a )?leap year", "is 2028 a leap year"),
    rule("business_days_between", r"how many (?:business|working) days (?:are there )?(?:between|from) [start:D] "
         r"(?:and|to) [end:D]", "how many business days between 1 march and 31 march", _date_text),
    rule("add_business_days", r"(?:what(?:'s| is) )?(?:the )?(?:date |day )?[days:N] (?:business|working) days "
         r"(?:from|after) [start:D]", "what is 10 working days from 3 march", _business),
    rule("add_business_days", r"add [days:N] (?:business|working) days to [start:D]", "add 10 business days to 3 march",
         _date_text),
    rule("easter_date", r"(?:when|what date) is easter(?: (?:in|for|of) (?P<year>\d{4}))?(?: (?P<_when>this year|next "
         r"year))?", "when is easter in 2027", _easter),
    rule("moon_phase", r"(?:what(?:'s| is) )?(?:the )?moon phase(?: is it)?(?: (?:on|for) [day:D])?|what moon phase "
    r"is it|"
         r"what phase is the moon"
         r"(?: (?:on|for) [day:D])?|what(?:'s| is) the moon like tonight", "what is the moon phase"),
    rule("zodiac_sign", r"(?:what(?:'s| is)|which) (?:my )?(?:zodiac|star) sign (?:if i was born on|for|is|"
         r"when born on) [day:D]|what(?:'s| is) the (?:zodiac|star) sign (?:for|of) [day:D]",
         "what is my star sign if i was born on 14 march", _date_text),
    rule("zodiac_sign", r"what (?:zodiac|star) sign is [day:D]", "what zodiac sign is 14 march", _date_text),
    rule("chinese_zodiac", r"(?:what(?:'s| is) )?(?:the )?chinese zodiac(?: animal| sign)?(?: for| of| in)? [year:N]|"
         r"what chinese zodiac (?:animal )?is [year:N]", "what chinese zodiac is 1990"),
    rule("unix_timestamp", r"(?:what(?:'s| is) )?(?:the )?unix (?:timestamp|time|epoch)(?: (?:for|of|at))?(?: "
    r"[day:D])?|"
         r"epoch (?:time|timestamp)(?: (?:for|of))?(?: [day:D])?", "what is the unix timestamp for 14 march 2026",
         lambda a: _date_text({"day": "today", **a})),
    # ---- text jobs, on the words said or on the clipboard
    rule("change_case", r"(?:make|convert|change|turn)(?: (?:this|it|that|the text|the selection|my text))?"
         r"(?: (?:in)?to)? (?P<case>upper|lower|title|sentence)[ -]?case<INLINE>", "make title case", _case),
    rule("change_case", r"(?:make|convert|change|turn)(?: (?:this|it|that|the text|the selection|my text))?"
         r"(?: (?:in)?to)? (?P<case>uppercase|lowercase|all caps|capital letters|capitals)<INLINE>",
         "make this uppercase", _case),
    rule("change_case", r"(?:make|convert|change|turn) (?:this|it|that|the text) (?:in)?to "
         r"(?P<case>swapped|swap|inverted|opposite)[ -]?case", "turn it into swap case", _case),
    rule("reverse_text", r"reverse (?:the |this |that |my )?(?:text|string|words|letters|clipboard)"
         r"(?: (?:in|on|from) (?:my |the )?clipboard)?<INLINE>",
         "reverse this text"),
    rule("slugify", r"(?:slugify (?:this|that|the clipboard|my clipboard|the text)|(?:turn|make|convert) "
    r"(?:this|that|it|"
         r"the text) (?:into|to) (?:a |an )?(?:url )?slug|(?:make|create) (?:a |an )?(?:url )?slug (?:from|of|out of) "
         r"(?:this|that|the clipboard|the text))<INLINE>", "slugify this"),
    rule("acronym_of", r"(?:make|create|give me|what(?:'s| is)) (?:an? |the )?acronym (?:of|for|from) "
         r"(?:this|that|the clipboard|the text)<INLINE>|(?:what are )?the initials (?:of|from) "
         r"(?:this|that|the clipboard|the text)<INLINE>", "make an acronym of this"),
    rule("sort_lines", r"sort (?:<TEXTTHIS>)(?: (?:in |from )?(?P<_how>z to a|reverse(?: alphabetical)?(?: order)?|"
         r"descending|backwards|alphabetically|a to z|alphabetical order|in order|ascending))?",
         "sort these lines from z to a", _sort),
    rule("dedupe_lines", r"(?:remove|delete|strip)(?: the)? duplicate lines(?: (?:from|in|of) (?:<TEXTTHIS>))?|"
         r"(?:remove duplicates|dedupe|deduplicate|remove repeated lines)(?: (?:from|in|of))? (?:<TEXTTHIS>)",
         "remove duplicate lines"),
    rule("number_lines", r"(?:number|add line numbers to|add numbers to) (?:<TEXTTHIS>)|add line numbers|number the "
         r"lines(?: (?:in|of) (?:<TEXTTHIS>))?", "number these lines"),
    rule("extract_emails", r"(?:extract|pull out|list|find|get)(?: me)?(?: all)?(?: the)? (?:e-?mail addresses|emails)"
         r" (?:from|in) (?:<TEXTTHIS>)", "extract the emails from this text"),
    rule("extract_urls", r"(?:extract|pull out|list|find|get)(?: me)?(?: all)?(?: the)? (?:urls|web addresses|links)"
         r" (?:from|in) (?:<TEXTTHIS>)", "extract the urls from the clipboard"),
    rule("extract_numbers", r"(?:extract|pull out|list|find|get)(?: me)?(?: all)?(?: the)? numbers (?:from|in) "
         r"(?:<TEXTTHIS>)", "extract the numbers from this text"),
    rule("word_frequency", r"(?:what are )?(?:the )?(?:top [top:N] )?(?:most common|most used|most frequent) words "
         r"(?:in|of|from) (?:<THIS>)|(?:the )?top [top:N] words (?:in|of|from) (?:<THIS>)|word frequency "
         r"(?:of|in|for) (?:<THIS>)", "what are the most common words in this text"),
    rule("palindrome_check", r"is (?:<THIS>) a palindrome", "is this a palindrome"),
    rule("palindrome_check", r"is [text:t] a palindrome", "is racecar a palindrome"),
    rule("anagram_check", r"is [first:W] an anagram of [second:W]|are [first:W] and [second:W] anagrams"
         r"(?: of each other)?", "is listen an anagram of silent"),
    rule("reading_time", r"how long (?:will|does|would) it take (?:me )?to read (?:<THIS>)|how many words are "
    r"(?:in|on) "
         r"(?:<TEXTTHIS>)|(?:the )?reading time (?:of|for) (?:<THIS>)", "how long will it take to read this text"),
    rule("text_diff", r"compare (?:the )?texts? [first:t] (?:and|with|to|against) [second:T]",
         "compare the texts hello world and hello there"),
    rule("json_check", r"is (?:<THIS>) (?:valid )?json|is the json in (?:<THIS>) valid|(?:check|validate|verify) "
         r"(?:<THIS>|the )?json(?: (?:in|on|from) (?:<THIS>))?|(?:check|validate|verify) (?:<THIS>) (?:is |as )?json",
         "is this valid json"),
    rule("nato_spell", r"(?:spell|say)(?: out)? (?:<THIS>|[text:t]) (?:in|using|with) (?:the )?(?:nato|phonetic)"
         r"(?: phonetic)?(?: alphabet)?|(?:nato|phonetic) alphabet (?:for|of) (?:<THIS>|[text:t])",
         "spell hello using the phonetic alphabet"),
    rule("morse_code", r"(?:what(?:'s| is) )?(?:the )?morse(?: code)? (?:for|of) [text:t]|what(?:'s| is) [text:t] "
    r"in morse"
         r"(?: code)?", "what is hello in morse code"),
    rule("morse_code", r"(?:convert|translate|turn|change|put) (?:<THIS>|[text:t]) (?:to|into|in) morse(?: code)?",
         "convert hello to morse code"),
    rule("morse_code", r"(?:decode|decipher) (?:this |the |my )?morse(?: code)?<INLINE>", "decode this morse code",
         _decode),
    rule("base64_text", r"base ?64 (?P<_dir>encode|decode) (?:<THIS>)|(?P<_dir>encode|decode) (?:<THIS>|[text:t]) "
         r"(?:in|to|into|from|as|with) base ?64", "base64 encode this", _direction),
    rule("url_encode_text", r"(?:url|percent) (?P<_dir>encode|decode) (?:<THIS>)|(?P<_dir>encode|decode) (?:<THIS>) "
         r"(?:for|as|to|from) (?:a )?(?:url|web address)", "url encode this", _direction),
    rule("hash_text", r"(?:what(?:'s| is) )?(?:the )?(?P<algorithm>md5|sha-?1|sha-?256|sha-?512) (?:of|for) "
         r"(?:<TEXTTHIS>)|(?:hash|checksum) (?:<TEXTTHIS>)(?: (?:with|using|as) (?P<algorithm>md5|sha-?1|sha-?256|"
         r"sha-?512))?", "what is the md5 of this text", _algorithm),
    rule("lorem_ipsum", r"(?:give me|generate|make|write|create)(?: me)?(?: [words:N] words? of| some)? lorem ipsum"
         r"(?: text)?|lorem ipsum(?: [words:N] words)?", "give me 50 words of lorem ipsum"),
    # ---- things to remember
    rule("note_add", r"(?:make a note|take a note|add a note|note down|jot down|jot this down)(?: that)?[:, ]+"
         r"(?!as\b|(?:of )?(?:this|that|it)$)[text:T]", "make a note that the dentist is on monday"),
    rule("note_add", r"note(?: that|:)[ ]*[text:T]", "note that the dentist is on monday"),
    rule("note_add", r"(?:save|record|write down|put down)(?: a| my| this)? note(?: that|:)?[:, ]+[text:T]",
         "save a note that the wifi code is on the fridge"),
    rule("note_find", r"(?:what did i note(?: down)? about|search my notes for|find (?:my )?notes? (?:about|on|for)|"
         r"look up my notes? (?:about|on)|what notes do i have (?:about|on)) [query:T]",
         "what did i note about the dentist", _query),
    rule("note_find", r"what notes do i have|show me my notes|read my latest notes|list my quick notes|"
         r"what(?:'s| is) in my notes", "what notes do i have"),
    rule("contact_add", r"(?:add|save|create|new) (?:a )?(?:new )?contact(?: called| named| for)? [name:t]"
         r"(?: (?:with )?(?:phone|number|mobile)(?: number)? (?P<phone>[\d +()-]{5,}?))?"
         r"(?: (?:and |with )?e-?mail (?P<email>\S+@\S+))?",
         "add a contact called John Smith with phone 555 1234", _person("name")),
    rule("contact_add", r"(?:save|add|remember) [name:w]'s (?:phone |mobile |cell )?(?:number|phone)(?: is)? "
         r"(?P<phone>[\d +()-]{5,})", "save sam's phone number 555 123 4567", _person("name")),
    rule("contact_find", r"(?:find|look up|search for)(?: the)? contact [query:T]", "look up the contact john"),
    rule("contact_find", r"what(?:'s| is) [query:w]'s (?:phone |mobile |cell )?(?:number|e-?mail(?: address)?|phone)|"
         r"what(?:'s| is) the (?:phone |mobile )?number (?:for|of) [query:w]", "what is john's phone number",
         _person("query")),
    rule("birthday_add", r"(?:add|save|note)(?: a)? birthday (?:for|of) [name:t] (?:on|is|as|is on) [date:D]|"
         r"remember(?: that)? [name:t]'s birthday is(?: on)? [date:D]|[name:t]'s birthday is(?: on)? [date:D]",
         "john's birthday is on 14 march", _birthday),
    rule("birthday_find", r"when is [query:t]'s birthday|(?:find|look up) [query:t]'s birthday",
         "when is mom's birthday", _person("query")),
    rule("birthday_next", r"(?:whose|who's) birthday is (?:next|coming up(?: next)?)|(?:what are )?(?:my )?upcoming "
         r"birthdays|who has a birthday soon|(?:show|tell) me the next [count:N] birthdays", "whose birthday is next"),
    rule("subscription_add", r"(?:add|save|track)(?: a)? subscription(?: for| to| called)? [name:t] (?:at |for "
    r"|costing )?"
         r"[amount:M] (?:a|per|every|each) (?P<period>week|month|year)", "add a subscription netflix 15 a month"),
    rule("subscription_add", r"i pay [amount:M] (?:a|per|every|each) (?P<period>week|month|year) for [name:T]",
         "i pay 15 dollars a month for netflix"),
    rule("subscription_find", r"(?:what|which) subscriptions do i have|(?:find|show|list|look up)(?: my)? "
         r"subscriptions?(?: [query:T])?", "what subscriptions do i have", _query),
    rule("subscription_total", r"how much (?:do|are) my subscriptions (?:cost|costing)(?: me)?|(?:what(?:'s| is) )?"
         r"(?:the )?total (?:of|for) my subscriptions|what do i pay in subscriptions(?: (?:a|per) month)?",
         "how much do my subscriptions cost"),
    rule("bill_add", r"(?:add|save|track)(?: a)? bill(?: for| called)? [name:t] (?:of |for |at )?[amount:M] due "
    r"(?:on )?"
         r"(?:the )?[due_day:N](?:st|nd|rd|th)?(?: of (?:the|every|each) month)?",
         "add a bill electricity 80 due on the 15th"),
    rule("bill_add", r"my [name:t] bill (?:of |is )?[amount:M] is due on the [due_day:N](?:st|nd|rd|th)?"
         r"(?: of (?:the|every|each) month)?", "my rent bill of 900 is due on the 1st"),
    rule("bill_find", r"when is my [query:t] bill due|(?:find|show|look up) (?:the |my )?bill (?:for |called "
    r")?[query:T]",
         "when is my electricity bill due"),
    rule("bill_due", r"(?:what|which) bills are due<AHEAD>|(?:any )?bills due<AHEAD>", "which bills are due this week",
         _span),
    rule("warranty_add", r"(?:add|save)(?: a)? warranty (?:for|on) (?:my |the )?[item:t] (?:that "
    r")?(?:expires|ends|runs "
         r"out)(?: on)? [expires:D]|the warranty (?:for|on) (?:my |the )?[item:t] (?:expires|ends|runs out)(?: on)? "
         r"[expires:D]", "add a warranty for my laptop that expires on 12 march 2027", _date_text),
    rule("warranty_find", r"when does the warranty (?:on|for) (?:my |the )?[query:t] (?:end|expire|run out)|"
         r"(?:find|look up|show) (?:the )?warranty (?:on |for )?[query:T]", "when does the warranty on my laptop end"),
    rule("warranty_expiring", r"(?:which|what) warranties are (?:expiring|ending|about to end|running out)<AHEAD>|"
         r"(?:any )?warranties (?:expiring|ending)<AHEAD>", "which warranties are expiring soon", _span),
    rule("inventory_add", r"(?:add|log|record) (?:[quantity:N] )?[item:t] (?:stored |kept )?(?:in|at|on|under) "
         r"(?:the |my )?[place:t] to (?:my |the )?(?:home )?inventory",
         "add 3 batteries in the garage drawer to my inventory", _inventory),
    rule("inventory_add", r"i (?:keep|store|stored|kept) (?:[quantity:N] )?(?:the |my |some )?[item:t] "
    r"(?:in|at|on|under|"
         r"inside) (?:the |my )?[place:t]", "i keep 3 batteries in the garage drawer", _inventory),
    rule("inventory_find", r"where (?:did i (?:put|keep|store|leave)|do i keep) (?:the |my |some )?[query:t]",
         "where did i put the spare keys"),
    rule("bookmark_add", r"(?:add|save|make)(?: a)? bookmark(?: called| named| for)? [name:t] "
    r"(?:as|at|for|url|link|to) "
         r"(?P<url>\S+\.\S+)|bookmark (?P<url>\S+\.\S+) as [name:t]",
         "save a bookmark called recipes at example.com/recipes"),
    rule("bookmark_add", r"(?:save|add|make)(?: a)? bookmark (?:for|of|to) (?P<url>\S+\.\S+)",
         "save a bookmark for example.com", lambda a: {"name": a["url"].split("/")[0], "url": a["url"]}),
    rule("bookmark_find", r"(?:find|search|look up|show)(?: me)? my (?:saved )?(?:bookmarks?|links)(?: "
    r"(?:about|for|on) "
         r"[query:T])?|what bookmarks do i have", "find my saved bookmarks about recipes", _query),
    rule("gratitude_add", r"(?:today )?i(?: am|'m) (?:so )?(?:grateful|thankful) for [text:T]|gratitude[:,] [text:T]",
         "i am grateful for my family"),
    rule("gratitude_find", r"what (?:was|am|have) i (?:been )?(?:grateful|thankful) for(?: lately| recently)?|show my "
         r"gratitude (?:entries|list|journal)", "what was i grateful for"),
    rule("car_add", r"(?:log|add|record) (?:a )?(?:car|vehicle) [text:t](?: at [odometer:N] ?(?:km|kilomet(?:re|er)s?|"
         r"miles|mi))?", "log a car service oil change at 45000 km"),
    rule("car_add", r"my car (?:had|got|needed) [text:t] at [odometer:N] ?(?:km|kilomet(?:re|er)s?|miles|mi)",
         "my car got new tyres at 45000 km"),
    rule("car_find", r"(?:show|find|what(?:'s| is)) my car (?:service )?(?:history|log|records?)(?: (?:about|for) "
         r"[query:T])?|when was my last car service", "show my car service history", _query),
    rule("lend_add", r"i lent [what:t] to [who:T]", "i lent my drill to john", _lend("lent to")),
    rule("lend_add", r"i borrowed [what:t] from [who:T]", "i borrowed a book from sarah", _lend("borrowed from")),
    rule("lend_find", r"who do i owe(?: money| anything| something)?(?: to)?|who owes me(?: money| anything)?|"
         r"what do i owe(?: anyone)?", "who do i owe money to"),
    rule("lend_find", r"what have i (?:lent|lent out|borrowed|loaned out)|what did i lend(?: out)?(?: to [query:T])?|"
         r"who has my (?:stuff|things)", "what have i lent out", _query),
    rule("lend_return", r"mark (?:the |my )?[match:t] as returned|i (?:got|have) (?:my |the )?[match:t] back"
         r"(?: from \w+)?", "mark the drill as returned"),
    rule("lend_return", r"(?P<_who>[a-z]+) (?:returned|gave back|brought back) my (?P<_what>.+)",
         "john returned my drill", _returned),
    # ---- numbers kept over time
    rule("water_log", r"(?:i (?:just )?(?:drank|had|finished|downed)|log|add|record) (?:(?P<_count>a|an|another|one|"
         r"\d+(?:\.\d+)?|two|three|four|five|six) ?)?(?P<_unit>glass(?:es)?|cups?|bottles?|litres?|liters?|ml|"
         r"millilitres?|milliliters?) of water(?: to my log)?", "i drank a glass of water", _water),
    rule("water_log", r"log (?P<_count>\d+(?:\.\d+)?) ?(?P<_unit>ml|millilitres?|milliliters?) of water",
         "log 500 ml of water", _water),
    rule("water_log", r"i (?:just )?drank (?:some )?water|(?:log|add|record) (?:some )?water", "i drank some water",
         lambda a: {}),
    rule("water_today", r"how much water(?: have i (?:had|drunk|drank)| did i (?:have|drink))?(?: so far)?<WHEN>|how "
         r"much (?:have i|did i) (?:drunk|drink|drank)<WHEN>", "how much water today", _span),
    rule("sleep_log", r"i slept(?: for)? [value:N](?P<_half> and a half)? ?hours?(?: last night| tonight)?|"
         r"(?:log|record|add) [value:N](?P<_half> and a half)? hours? of sleep|i got [value:N](?P<_half> and a "
         r"half)? hours? of sleep(?: last night)?", "i slept 7 hours", _sleep),
    rule("sleep_average", r"how (?:well|much) (?:have i been sleeping|did i sleep|sleep did i "
    r"get)<WHEN>|(?:what(?:'s| is) )?my "
         r"average sleep<WHEN>", "how well have i been sleeping", _span),
    rule("weight_log", r"i weigh [value:N] ?(?P<_unit>kg|kilos?|kilograms?|lbs?|pounds?)(?: today| this morning)?|"
         r"(?:log|record) my weight(?: as| at| is)? [value:N] ?(?P<_unit>kg|kilos?|kilograms?|lbs?|pounds?)?|my "
         r"weight (?:today )?is [value:N] ?(?P<_unit>kg|kilos?|kilograms?|lbs?|pounds?)?", "i weigh 72 kilos", _weight),
    rule("weight_log", r"(?:set|save|update|put) my weight (?:to|as|at) [value:N] ?"
         r"(?P<_unit>kg|kilos?|kilograms?|lbs?|pounds?)?", "set my weight to 72 kilos", _weight),
    rule("weight_trend", r"(?:how(?:'s| is) my weight (?:trending|going|changing)|(?:show|what(?:'s| is)) my weight "
         r"(?:trend|history|progress))<WHEN>", "how is my weight trending", _span),
    rule("steps_log", r"i (?:walked|did|took|logged) [value:N] steps(?: today)?|(?:log|add|record) [value:N] steps",
         "i walked 8000 steps"),
    rule("steps_week", r"how many steps(?: (?:have i|did i)(?: (?:walk|walked|take|taken|done|do|get))?)?<WHEN>|"
         r"steps (?P<_span>today|this week|this month)", "how many steps this week", _span),
    rule("mood_log", r"(?:my )?mood is [value:N](?: out of (?:10|ten)| /10)?|(?:log|record) my mood(?: as| at| is)? "
         r"[value:N](?: out of (?:10|ten))?|i(?:'m| am)? feel(?:ing)? [value:N] out of (?:10|ten)(?: "
         r"today)?", "my mood is 7 out of 10"),
    rule("mood_log", r"(?:set|save|update|put) (?:my )?mood (?:to|as|at) [value:N](?: out of (?:10|ten)| /10)?",
         "set my mood to 6"),
    rule("mood_summary", r"how (?:has|have) my mood (?:been|changed)<WHEN>|(?:average |overall )?mood (?:summary|trend|"
         r"report)<WHEN>", "how has my mood been", _span),
    rule("calorie_log", r"i (?:ate|had|consumed) [value:N] ?(?:calories|kcal|cals)(?: (?:for|at) "
    r"(?P<note>breakfast|lunch|"
         r"dinner|a snack|snack|supper))?", "i ate 600 calories"),
    rule("calorie_log", r"(?:log|add|record) [value:N] ?(?:calories|kcal|cals)(?: (?:for|at|of) (?P<note>.+))?",
         "log 450 calories for lunch"),
    rule("calorie_today", r"how many calories (?:have i|did i)(?: (?:had|eaten|ate|consumed|eat|have))?<WHEN>|"
         r"calories (?:eaten|consumed)<WHEN>", "how many calories have i had today", _span),
    rule("exercise_log", r"i (?:exercised|worked out|trained)(?: for)? [value:N] ?(?P<_unit>minutes?|mins?|hours?)",
         "i exercised for 30 minutes", _exercise),
    rule("exercise_log", r"i (?:exercised|worked out|trained)(?: for)? (?P<_span>half an hour|an hour|a hour)",
         "i worked out for half an hour",
         lambda a: {"value": "30" if a["_span"].startswith("half") else "60"}),
    rule("exercise_log", r"i (?P<_verb>ran|jogged|cycled|swam|walked) for [value:N] ?(?P<_unit>minutes?|mins?|hours?)",
         "i swam for 45 minutes", _exercise),
    rule("exercise_log", r"(?:log|add|record) [value:N] ?(?P<_unit>minutes?|mins?|hours?) of (?:exercise|working out|"
         r"training|a workout|workout)", "log 30 minutes of exercise", _exercise),
    rule("exercise_week", r"how (?:much|many minutes of) (?:exercise|working out|workouts?)(?: have i (?:done|had)| "
    r"did i "
         r"(?:do|get))?<WHEN>|how many minutes (?:have i|did i) (?:exercised?|worked out|trained)<WHEN>",
         "how much exercise this week", _span),
    # ---- plants, medicine, checklists, removing
    rule("plant_water", r"i (?:just )?watered (?:the |my )?[name:t](?: today| this morning| just now)?|log that i "
         r"watered (?:the |my )?[name:t]", "i watered the ficus", _plant),
    rule("plant_status", r"when did i (?:last )?water (?:the |my )?[name:t]", "when did i last water the "
    "ficus", _plant),
    rule("plant_status", r"(?:which|what) plants need (?:water|watering)", "which plants need water"),
    rule("medication_log", r"(?:log|record|note)(?: that)? i (?:took|have taken|just took) (?:my |the |a |an |some )?"
         r"[name:t](?: (?P<dose>\d+(?:\.\d+)? ?(?:mg|mcg|g|ml|units?|tablets?|pills?|capsules?)))?",
         "log that i took ibuprofen 200 mg"),
    rule("medication_log", r"i (?:took|have taken|just took) (?:my |the |a |an |some )?(?P<name>(?:[a-z0-9]+ "
    r")?(?:vitamins?"
         r"(?: [a-z0-9])?|ibuprofen|paracetamol|aspirin|tylenol|advil|insulin|antibiotics?|medicine|medication|meds|"
         r"pills?|tablets?|supplements?|melatonin|probiotics?|antihistamines?))(?: (?P<dose>\d+(?:\.\d+)? ?(?:mg|mcg|g"
         r"|ml|units?|tablets?|pills?|capsules?)))?", "i took my vitamin d"),
    rule("medication_log", r"i (?:took|have taken|just took) (?:my |the |some )?(?P<dose>\d+(?:\.\d+)? "
    r"?(?:mg|mcg|g|ml|units?|"
         r"tablets?|pills?|capsules?|drops?)) of (?P<name>[a-z][a-z0-9 -]*)", "i took 2 tablets of paracetamol"),
    rule("medication_today", r"(?:what|which) (?:medication|medicine|meds|pills) (?:have i|did i) (?:taken|take)(?: "
    r"today)?|"
         r"did i take my (?:meds|medication|medicine|pills) today", "what medication have i taken today"),
    rule("checklist_make", r"(?:make|create|start|build)(?: me)? a checklist (?:called|named|for) [name:t] "
         r"(?:with|containing|of|including) [items:T]",
         "make a checklist called packing with passport, charger and toothbrush"),
    rule("checklist_next", r"what(?:'s| is) next on (?:the |my )?[name:t] checklist|next (?:item|step) on (?:the |my )?"
         r"[name:t] checklist", "what is next on the packing checklist"),
    rule("checklist_check", r"(?:check|tick|cross) off (?:the )?(?:next )?(?:item|step) (?:on|of|from) (?:the |my )?"
         r"[name:t] checklist|(?:mark|tick) (?:the )?next (?:item|step) (?:as )?done on (?:the |my )?[name:t] "
         r"checklist|(?:check|tick) off (?:the |my )?[name:t] checklist",
         "check off the next item on the packing checklist"),
    rule("remove_entry", r"(?:delete|remove|forget|erase) (?:the |my "
    r")?(?P<kind>note|contact|birthday|subscription|bill|"
         r"warranty|bookmark|gratitude entry|car entry)(?: (?:about|for|called|named|on|of|with|from))? [match:T]",
         "delete the note about the dentist", _kind),
    rule("remove_entry", r"(?:delete|remove|forget|erase) [match:t] from (?:my |the "
    r")?(?P<kind>notes|contacts|birthdays|"
         r"subscriptions|bills|warranties|bookmarks)", "remove john from my contacts", _kind),
    # ---- choices, games and small helps
    rule("decide_for_me", r"(?:pick|choose|decide)(?: one)? for me[:,]? (?:(?:from|between|out of) )?[options:t]"
         r"(?: or |, |,? and )[o:T]", "pick for me pizza or sushi",
         lambda a: {"options": f"{a['options']} or {a.pop('o')}"}),
    rule("decide_for_me", r"(?:pick|choose|decide) (?:between|from) [options:t], [o:T]",
         "decide between tea, coffee, juice", lambda a: {"options": f"{a['options']}, {a.pop('o')}"}),
    rule("decide_for_me", r"help me (?:decide|choose|pick)(?: between)? [options:t](?:, | or | and )[o:T]",
         "help me decide between red or blue", lambda a: {"options": f"{a['options']} or {a.pop('o')}"}),
    rule("decide_for_me", r"(?:select|pick|choose|draw)(?: me)? a random (?:name|one|item|option|person|thing) "
         r"(?:from|out of) [options:T]", "select a random name from alice bob carol",
         lambda a: {"options": a["options"] if re.search(r",|\bor\b|\band\b", a["options"])
                     else ", ".join(a["options"].split())}),
    rule("shuffle_list", r"(?:shuffle|randomi[sz]e|mix up) (?:the |these |my )?(?:list|names|items|order)(?: of)?[:, ]*"
         r"[items:T]", "shuffle the list apples, pears and plums"),
    rule("pick_teams", r"(?:split|divide|put) [names:t] into [teams:N] teams|(?:make|pick|create) [teams:N] teams "
         r"(?:from|out of|with) [names:T]", "split alice, bob, carol and dave into 2 teams"),
    rule("secret_santa", r"(?:do|run|draw|start|make)(?: a| the)? secret santa (?:for|with|between) [names:T]",
         "do a secret santa for alice, bob, carol and dave"),
    rule("magic_8_ball", r"(?:ask|shake)(?: the)? magic (?:8|eight) ball(?:[:,]? [question:T])?",
         "ask the magic 8 ball will i get the job"),
    rule("rock_paper_scissors", r"(?:(?:let's|lets) |i want to )?play rock,? paper,? scissors(?:[,. ]+(?:i |i'll )?"
         r"(?:choose|pick|play|throw|go with))? (?P<choice>rock|paper|scissors)|rock,? paper,? scissors,? "
         r"(?P<choice>rock|paper|scissors)", "play rock paper scissors i choose rock", _rps),
    rule("affirmation", r"(?:give me|tell me|say)(?: me)? (?:an? )?affirmation|say something (?:nice|kind|positive|"
         r"encouraging)(?: to me)?|encourage me|motivate me|i need (?:some )?(?:motivation|encouragement)",
         "give me an affirmation"),
    rule("proverb_of_day", r"(?:give me|tell me|say)(?: me)? (?:a |the )?proverb(?: of the day)?|proverb of the day|"
         r"(?:today's|todays) proverb", "proverb of the day"),
    rule("meal_idea", r"what should i (?:have|eat|cook|make)(?: for (?P<meal>breakfast|lunch|dinner|supper|snack))?"
         r"(?: (?P<_tonight>tonight|today))?", "what should i have for dinner", _meal),
    rule("meal_idea", r"(?:give me|i need|suggest|got any)(?: a| an)? (?P<meal>breakfast|lunch|dinner|snack) idea|"
         r"meal idea|(?P<meal>breakfast|lunch|dinner|snack) idea", "give me a lunch idea", _meal),
    rule("workout_idea", r"(?:give me|suggest|i need)(?: a| an)? "
    r"(?:(?P<kind>stretching|stretch|short|quick|walking|walk) )?"
         r"(?:workout|exercise|training)(?: idea| routine)?|workout idea", "give me a quick workout idea", _workout),
    rule("breathing_exercise", r"(?:guide me through|do|start|give me|let's do|lets do)(?: a| an| some)? "
         r"(?:(?P<kind>box|4-7-8|478|calm(?:ing)?) )?breathing(?: exercise)?|(?P<kind>box|4-7-8) breathing",
         "guide me through a breathing exercise", _breathing),
    rule("breathing_exercise", r"help me calm down|i need to calm down", "help me calm down", _calm),
    rule("stretch_break", r"(?:time for |i need |take |give me |start )(?:a |an )?(?:quick |desk )?stretch(?: break)?|"
         r"stretch break", "time for a stretch break"),
    # ---- this computer
    rule("cpu_info", r"(?:tell me about|show|give me)(?: me)? (?:my |the )?(?:cpu|processor) "
    r"(?:details|info|information)|"
         r"cpu details|how many (?:cpu )?cores does my (?:cpu|processor) have|how many cpu cores do i have",
         "how many cpu cores do i have"),
    rule("memory_info", r"(?:ram|memory) (?:details|modules|info|information)|how many (?:ram|memory) "
    r"(?:sticks|modules) "
         r"(?:do i have|are installed)|tell me about my installed (?:ram|memory)", "ram details"),
    rule("gpu_info", r"(?:gpu|graphics card|video card) (?:details|info|information|model)|what gpu model do i have",
         "graphics card details"),
    rule("list_printers", r"(?:printer|printers) (?:details|info|status)|which printer is (?:my )?default",
         "printer details"),
    rule("windows_updates", r"(?:check|look) for windows updates?|(?:are there|do i have) any(?: pending)? windows "
         r"updates?|(?:show|list) (?:my )?(?:windows )?update history|which (?:windows )?updates (?:are|have been) "
         r"installed", "are there any windows updates"),
    rule("scheduled_tasks", r"(?:list|show)(?: me)? (?:my )?windows scheduled tasks|what windows scheduled tasks "
         r"(?:are|do)(?: there| i have)?(?: on (?:my|this) (?:computer|pc|laptop))?|show the task scheduler",
         "list my windows scheduled tasks"),
    rule("usb_devices", r"(?:what|which) usb (?:devices|drives|sticks) are (?:connected|plugged in)|(?:list|show)"
         r"(?: me)?(?: my| the| all)?(?: connected)? usb (?:devices|drives)", "what usb devices are connected"),
    rule("env_variable", r"(?:what(?:'s| is)|show|read|tell me) (?:the )?(?:value of )?(?:my |the )?"
         r"(?P<name>[A-Za-z_]\w*) (?:environment )?variable|(?:what(?:'s| is)|show|read) the environment variable "
         r"(?P<name>[A-Za-z_]\w*)", "what is the path environment variable"),
    rule("folder_tree", r"(?:show|give me|draw|print)(?: me)? (?:a |the )?(?:folder )?tree(?: view)? (?:of|for) "
         r"(?:the )?(?:folder )?[folder:P](?: folder)?(?: (?:to|with) (?:a )?depth(?: of)? [depth:N])?",
         "show the folder tree of downloads", _folder),
    rule("file_preview", r"(?:preview|peek at|take a peek at|glance at) (?:the )?(?:file )?[path:F]|show (?:me )?the "
         r"first [lines:N] lines of (?:the )?(?:file )?[path:F]", "preview the file C:\\Users\\me\\notes.txt"),
    rule("csv_summary", r"(?:summari[sz]e|analy[sz]e|describe|give me a summary of) (?:the )?(?:csv )?(?:file )?"
         r"[path:F]", "summarize the csv file C:\\data\\sales.csv", _csv),
    rule("count_by_type", r"count (?:the )?files by type (?:in|inside|under) (?:the )?(?:folder )?[folder:P](?: "
    r"folder)?|"
         r"how many files of each type are (?:in|inside) (?:the )?(?:folder )?[folder:P](?: folder)?|what file types "
         r"are (?:in|inside) (?:the )?(?:folder )?[folder:P](?: folder)?", "count the files by type in downloads",
         _folder),
)
EXAMPLES: dict[str, str] = {}
for _entry in CATALOG:
    EXAMPLES.setdefault(_entry.tool, _entry.example)
_FILLER = re.compile(r"^(?:(?:hey |ok |okay )?jarvis[, ]+)?(?:(?:please|can you|could you|would you|will you)[, ]+)?",
                     re.I)
_TAIL = re.compile(r",? please$", re.I)


def _groups(found: re.Match) -> dict:
    merged: dict[str, str] = {}
    for name, value in found.groupdict().items():
        base = name.split("__")[0]
        if value and not merged.get(base):
            merged[base] = _clean(value)
    return merged


def match_daily(text: str) -> Call | None:
    if not isinstance(text, str) or not text.strip() or len(text) > 400:
        return None
    said = re.sub(r"\s+", " ", text.strip().rstrip(".?!").strip()).replace("\u2019", "'")
    said = _TAIL.sub("", _FILLER.sub("", said)).strip()
    for entry in CATALOG:
        if not (found := entry.pattern.fullmatch(said)):
            continue
        arguments = _groups(found)
        for name, value in arguments.items():
            if name not in _WORD_FIELDS and not name.startswith("_"):
                arguments[name] = _digits(spoken_number(value))
        if entry.fix and (arguments := entry.fix(arguments)) is None:
            continue
        return Call("direct", entry.tool,
                    {key: value for key, value in arguments.items() if not key.startswith("_") and value != ""})
    return None
