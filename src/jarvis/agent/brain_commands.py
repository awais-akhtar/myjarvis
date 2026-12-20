"""Spoken commands for the thinking skills, read by rules. Every pattern must match the whole sentence."""
import re

from ..models.types import Call
from ..tools.skills_brain import CITIES, parse_date, spoken_to_expression, unit_pair

_ASK = r"(?:what(?:'s| is)|how much is|calculate|compute|work out)"
_VALUE = r"(-?\d[\d,]*(?:\.\d+)?|a|an|one)"
_UNIT = r"([a-z][a-z/ ]{0,24}?)"
_MONEY = r"(?:[$£€] ?|rs\.? ?)?(\d[\d,]*(?:\.\d{1,2})?)(?: (?:dollars|pounds|euros|rupees))?"
_PERCENT = r"(\d{1,3}(?:\.\d+)?) ?(?:%|percent)"
_COUNTS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
           "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
_COUNT = r"(\d{1,4}|" + "|".join(_COUNTS) + ")"
_CLIP = r"(?:(?:my |the )?clipboard(?: text)?|(?:the )?(?:copied text|text (?:on|in) (?:my |the )?clipboard))"
_PEOPLE = rf"(?:(?:between|among|by|for) {_COUNT}(?: (?:people|persons|of us|ways|friends))?|{_COUNT} ways)"
# Only used to check that a phrase is a date at all; the real "today" is applied when the command runs.
_PROBE = __import__("datetime").date(2000, 1, 1)


def _count(word):
    return _COUNTS.get(word.lower()) or int(word)


def _call(name, **arguments):
    return Call("direct", name, arguments)


def _is_date(text):
    return parse_date(text, _PROBE) is not None


def _convert(value, source, target):
    if not unit_pair(source, target):
        return None
    value = "1" if value.lower() in ("a", "an", "one") else value
    return _call("convert_units", value=value, from_unit=source.lower().strip(), to_unit=target.lower().strip())


def _units(text):
    if found := re.fullmatch(rf"(?:convert |what(?:'s| is) |how much is )?{_VALUE} ?{_UNIT} (?:in|to|into|in to) "
                             rf"{_UNIT}", text, re.I):
        return _convert(found[1], found[2], found[3])
    if found := re.fullmatch(rf"how many {_UNIT} (?:are |is )?(?:there )?(?:in|make) {_VALUE} ?{_UNIT}", text, re.I):
        return _convert(found[2], found[3], found[1])
    return None


def _dates(text):
    if found := re.fullmatch(r"how (?:many days|long)(?: is it| are there| are left| left)? "
                             r"(until|till|to|before|since) (.+)", text, re.I):
        if not _is_date(found[2]):
            return None
        return _call("days_until", date=found[2], **({"since": True} if found[1].lower() == "since" else {}))
    if found := re.fullmatch(r"how many days(?: are there)? (?:between (.+?) and|from (.+?) (?:to|until)) (.+)",
                             text, re.I):
        start = found[1] or found[2]
        return _call("days_between", start=start, end=found[3]) if _is_date(start) and _is_date(found[3]) else None
    if found := re.fullmatch(r"(?:what|which) day(?: of the week)? (?:is|was|will|falls on)(?: it on)? (.+?)(?: be)?",
                             text, re.I):
        day = re.sub(r"^on ", "", found[1], flags=re.I)
        relative = day.lower() in ("today", "tomorrow", "yesterday")
        return _call("day_of_week", date=day) if _is_date(day) and not relative else None
    lead = r"(?:(?:what(?:'s| is| will be| was) )?(?:the )?date (?:is it )?(?:in )?|what day (?:is|was) it (?:in )?)"
    amount = rf"{_COUNT} (day|week|month|year)s?"
    if found := re.fullmatch(rf"{lead}{amount} (from|after|before) (.+)", text, re.I):
        if not _is_date(found[4]):
            return None
        sign = -1 if found[3].lower() == "before" else 1
        start = "today" if found[4].lower() in ("today", "now") else found[4]
        return _call("date_offset", amount=sign * _count(found[1]), unit=found[2].lower(),
                     **({} if start == "today" else {"start": start}))
    if found := re.fullmatch(rf"{lead}{amount}(?: (ago|from now|later))?", text, re.I):
        # Without "ago" or "from now" the sentence needs "in": "date in 3 weeks".
        if not found[3] and not re.search(r"\bin \S+ \w+$", text, re.I):
            return None
        sign = -1 if (found[3] or "").lower() == "ago" else 1
        return _call("date_offset", amount=sign * _count(found[1]), unit=found[2].lower())
    return None


def _clock(text):
    cities = "|".join(sorted(CITIES, key=len, reverse=True))
    found = re.fullmatch(rf"(?:(?:what(?:'s| is) (?:the )?(?:current |local )?time|what time is it|"
                         rf"(?:tell me )?the time|time|current time)(?: right now| now)? in ({cities})|"
                         rf"what time is it (?:over )?in ({cities}))(?: right now| now)?", text, re.I)
    return _call("world_time", city=(found[1] or found[2]).lower()) if found else None


def _bill(text):
    tip_of = rf"(?:(?:what(?:'s| is)|calculate|work out) )?(?:a |the )?{_PERCENT} tip (?:on|for|of) {_MONEY}"
    if found := re.fullmatch(tip_of, text, re.I):
        return _call("split_bill", amount=found[2], tip_percent=found[1])
    if found := re.fullmatch(rf"tip {_PERCENT} on {_MONEY}", text, re.I):
        return _call("split_bill", amount=found[2], tip_percent=found[1])
    split = (rf"split (?:(?:a |the )?(?:bill|check) (?:of )?)?{_MONEY}(?: (?:bill|check))?"
             rf"(?: (?:with|plus) (?:a )?{_PERCENT} tip)? {_PEOPLE}(?: (?:with|plus) (?:a )?{_PERCENT} tip)?")
    if found := re.fullmatch(split, text, re.I):
        extra = {"tip_percent": found[2] or found[5]} if found[2] or found[5] else {}
        return _call("split_bill", amount=found[1], people=_count(found[3] or found[4]), **extra)
    return None


def _chance(text):
    if re.fullmatch(r"(?:flip|toss) (?:a |the )?coin(?: for me)?|heads or tails", text, re.I):
        return _call("flip_coin")
    if found := re.fullmatch(rf"(?:roll|throw) (?:{_COUNT} )?(?:dice|die|d(\d{{1,4}}))", text, re.I):
        arguments = {"count": _count(found[1])} if found[1] and _count(found[1]) != 1 else {}
        return _call("roll_dice", **arguments, **({"sides": int(found[2])} if found[2] else {}))
    if found := re.fullmatch(r"(?:pick|choose|decide)(?: one)? (?:between|from) (.+? (?:or|and) .+)", text, re.I):
        return _call("pick_option", options=found[1])
    number = (r"(?:(?:give me|pick|choose|generate|tell me) )?(?:a )?random number"
              r"(?: (?:between|from) (-?\d{1,9}) (?:and|to) (-?\d{1,9}))?")
    if found := re.fullmatch(number, text, re.I):
        return _call("random_number", **({"low": int(found[1]), "high": int(found[2])} if found[1] else {}))
    return None


def _password(text):
    found = re.fullmatch(r"(?:generate|create|make)(?: me)?(?: a| an)?(?: new| strong| secure| random)*"
                         r"(?: (\d{1,3})[ -]character)?"
                         r"(?: strong| secure| random)* password(?: (?:of|with) (\d{1,3}) characters)?"
                         r"( without symbols)?(?: (?:to|on) (?:my |the )?clipboard)?", text, re.I)
    if not found:
        return None
    length = found[1] or found[2]
    arguments = {"length": int(length)} if length else {}
    if found[3]:
        arguments["symbols"] = False
    return _call("make_password", **arguments)


_TEXT_RULES = (
    (rf"count (?:the )?words (?:on|in) {_CLIP}|how many words (?:are )?(?:on|in) {_CLIP}|"
     rf"word count (?:of|for|on) {_CLIP}|{_CLIP} word count", None),
    (rf"(?:make|convert|change|turn) {_CLIP} (?:to |into )?(upper ?case|lower ?case|title ?case|capitals)", "case"),
    (rf"(upper ?case|lower ?case|title ?case) {_CLIP}", "case"),
    (rf"sort (?:the )?lines (?:on|in|of) {_CLIP}|sort {_CLIP}(?: lines)?", "sort"),
    (rf"(?:remove|delete) (?:the )?duplicate lines (?:from|on|in|of) {_CLIP}|"
     rf"(?:dedupe|deduplicate) {_CLIP}", "dedupe"),
)


def _clipboard_text(text):
    for pattern, action in _TEXT_RULES:
        if found := re.fullmatch(pattern, text, re.I):
            if action is None:
                return _call("clipboard_word_count")
            if action == "case":
                word = found[1].lower()
                action = next((a for a in ("lower", "title") if word.startswith(a)), "upper")
            return _call("clipboard_transform", action=action)
    return None


def _maths(text):
    asked = re.fullmatch(rf"{_ASK} (.+)", text, re.I)
    body = asked[1] if asked else text
    if spoken_to_expression(body) is None:
        return None
    # Without "what is", only spoken operator words count, so dates, ranges and phone numbers are left alone.
    if not asked and not re.search(r"\b(?:plus|minus|times|multiplied by|divided by|squared|cubed|percent of|"
                                   r"square root|cube root|to the power)\b|% of\b", body, re.I):
        return None
    return _call("calculate", expression=body)


def match_brain(text: str) -> Call | None:
    text = re.sub(r"\s+", " ", text.strip().rstrip(".!?").strip()).replace("’", "'")
    if not text or len(text) > 250:
        return None
    for matcher in (_clipboard_text, _password, _chance, _bill, _clock, _dates, _units, _maths):
        if call := matcher(text):
            return call
    return None
