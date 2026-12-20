"""Speech recognition often writes numbers as words; turn them into digits where a command expects one."""
import re

UNITS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
         "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
# "a hundred" comes first, so "one hundred" is not read as "one" followed by a stray word.
_WORD = (rf"(?:a hundred|one hundred|(?:{'|'.join(TENS)})(?:[ -](?:{'|'.join(UNITS[1:10])}))?"
         rf"|(?:{'|'.join(UNITS)})\b)")
# Only next to a word that asks for a quantity, so ordinary sentences and names are left as they are.
_BEFORE_UNIT = re.compile(rf"\b({_WORD})(?=[ -](?:percent|seconds?|minutes?|hours?|slides?|times)\b)", re.I)
_AFTER_CUE = re.compile(rf"(\b(?:volume|brightness)(?: (?:to|at))? |\b(?:number|tab) )({_WORD})\b", re.I)


def _value(words: str) -> str:
    words = words.lower().replace("-", " ")
    if words.endswith("hundred"):
        return "100"
    total = 0
    for word in words.split():
        total += UNITS.index(word) if word in UNITS else (TENS.index(word) + 2) * 10
    return str(total)


_OFFICE_NUMBER = re.compile(rf"(\b(?:slide|position|number|[a-z]|with|and|size to) )({_WORD})\b", re.I)


def office_digits(text: str) -> str:
    """Normalize quantities only for numeric Office patterns, leaving names and dictated text intact."""
    return _OFFICE_NUMBER.sub(lambda match: match[1] + _value(match[2]), text)


def as_digits(text: str) -> str:
    if "'" in text or '"' in text:  # quoted words are to be written exactly as said
        return text
    text = _BEFORE_UNIT.sub(lambda m: _value(m[1]), text)
    return _AFTER_CUE.sub(lambda m: m[1] + _value(m[2]), text)
