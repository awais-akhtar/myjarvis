"""Several orders said in one breath: "open notepad and write hello then give two line space and save it".

A sentence is taken apart only when every piece is an order by itself, so "write salt and pepper" stays whole.
"""
import re

from ..models.types import Call

MAX_ORDERS = 12
_BREAK = re.compile(r"(\s*[,.;](?=\s|$)\s*(?:(?:and )?then |and )?|\s+(?:and then|then|and|after that)\s+)", re.I)
_QUOTED = re.compile(r"(?<!\w)'[^']*'(?!\w)|\"[^\"]*\"")  # an apostrophe inside a word is no quote
_STRONG = re.compile(r"then|after that", re.I)
_DICTATES = {"write_text", "write_line", "compose_text"}
# The only orders that may follow dictated words after a bare "and" or comma, which are usually part of the words.
_AFTER_WORDS = {"save_file", "new_line", "blank_lines", "press_tab"}


def _carries_words(call, piece: str) -> bool:
    """Whether what follows a bare "and" may still belong to this order's own words."""
    if call.name in _DICTATES or (call.name == "file_task" and call.arguments.get("action") == "append"):
        return True
    searching = call.name == "find_files" or (call.name == "open_url" and "=" in call.arguments.get("url", ""))
    return searching and len(piece.split()) == 1  # "search for undo and redo"


def split_orders(request: str, match, loose=None) -> list[str] | None:
    """The orders in ``request``, or None when it is one order. ``match(text)`` returns a Call or None.

    After an explicit "then", a piece no rule knows still counts when ``loose(piece)`` says it sounds like an
    order: the model is then asked about that piece alone, which it handles far better than a whole sentence.
    """
    if (whole := match(request)) and whole.name in {"press_key", "steer_scroll"}:
        return None  # one order with a join inside it: "find and replace", "not so fast, just a little bit"
    masked = _QUOTED.sub(lambda m: "§" * len(m.group()), request)
    cuts = [m.span() for m in _BREAK.finditer(masked)]
    if not cuts:
        return None
    starts = [0] + [end for _, end in cuts]
    ends = [start for start, _ in cuts] + [len(request)]
    orders, spans = [], []
    for index, (start, end) in enumerate(zip(starts, ends, strict=True)):
        piece = request[start:end].strip()
        if not piece:
            continue
        counted = _TIMES.fullmatch(piece.strip(" .!"))  # "scroll down 3 times" is judged by "scroll down"
        call = Call("direct", "wait", {}) if wait_seconds(piece) else match(counted[1] if counted else piece)
        dictating = bool(orders) and orders[-1] is not None and _carries_words(orders[-1], piece)
        separator = request[ends[index - 1]:start] if index else ""
        if call and (not dictating or _STRONG.search(separator) or call.name in _AFTER_WORDS):
            orders.append(call)
            spans.append([start, end])
        elif dictating:
            spans[-1][1] = end  # "write bread and butter": the rest belongs to the words
            orders[-1] = match(request[spans[-1][0]:end].strip()) or orders[-1]
        elif orders and loose and _STRONG.search(separator) and loose(piece):
            orders.append(None)
            spans.append([start, end])
            continue
        else:
            return None
    if not 2 <= len(orders) <= MAX_ORDERS:
        return None
    return [request[start:end].strip() for start, end in spans]


MAX_WAIT = 60
MAX_STEPS = 24
_WORDS = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]
_NUMBERS = {word: n for n, word in enumerate(_WORDS, 1)} | {"twice": 2, "thrice": 3, "a": 1}
_COUNT = r"(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|a)"
_TIMES = re.compile(rf"(.+?)[ ,]+(?:(twice|thrice)|{_COUNT} times)", re.I)
_WAIT = re.compile(rf"(?:wait|pause|hold on)(?: for)? {_COUNT}(?: more)? (second|seconds|minute)", re.I)
# Said on its own, this repeats whatever was last carried out.
AGAIN = re.compile(r"(?:(?:ok(?:ay)?|and|now)[, ]+)?"
                   r"(?:do (?:that|it)(?: (?:one )?more time| again)|repeat (?:that|it|the last (?:one|order|command))|"
                   r"same again|one more time|once more|again)(?: please)?", re.I)


def _number(word: str) -> int:
    return int(word) if word.isdecimal() else _NUMBERS.get(word.lower(), 1)


def wait_seconds(order: str) -> int:
    """How long "wait five seconds" asks for, or 0 when the order is not a wait."""
    found = _WAIT.fullmatch(order.strip(" .!"))
    if not found:
        return 0
    return min(_number(found[1]) * (60 if found[2].lower() == "minute" else 1), MAX_WAIT)


def repeat_orders(orders: list[str], match) -> list[str]:
    """"scroll down three times" becomes three orders. Dictated words are left exactly as said."""
    steps = []
    for order in orders:
        if back := re.fullmatch(rf"go back {_COUNT} (?:pages?|steps?)", order.strip(" .!"), re.I):
            steps += ["go back"] * min(_number(back[1]), 10)
            continue
        found = _TIMES.fullmatch(order.strip(" .!"))
        call = match(found[1]) if found else None
        if found and call and call.name not in _DICTATES:
            steps += [found[1]] * min(_number(found[2] or found[3]), 10)
        else:
            steps.append(order)
    return steps[:MAX_STEPS]

