"""Spoken timers, alarms and reminders at a clock time, read by rules.

"remind me to X in N minutes" is left to the stored reminders in ``personal``.
"""
import re

from ..models.types import Call

_UNITS = {"s": 1, "m": 60, "h": 3600}
_PART = r"(\d{1,5}) ?(seconds?|secs?|minutes?|mins?|hours?|hrs?)"
_SPAN = rf"{_PART}(?:(?:,| and| )+{_PART})?"
_CLOCK = r"(\d{1,2})(?:[:.](\d{2}))? ?(a\.?m\.?|p\.?m\.?)?"
_SET = r"(?:(?:set|start|create|put on) )?(?:a |an |the )?"
_TIMER = re.compile(rf"{_SET}timer (?:for|of) {_SPAN}(?: (?:for|to|called) (.+))?|"
                    rf"{_SET}{_SPAN} timer(?: (?:for|to|called) (.+))?", re.I)
_ALARM = re.compile(rf"(?:{_SET}alarm (?:for|at)|wake me(?: up)? at) {_CLOCK}(?: (?:for|to|called) (.+))?", re.I)
_REMIND_BEFORE = re.compile(rf"remind me at {_CLOCK} (?:to|about) (.+)", re.I)
_REMIND_AFTER = re.compile(rf"remind me (?:to|about) (.+?) at {_CLOCK}", re.I)
_LIST = re.compile(r"(?:what|which) (?:timers?|alarms?) (?:are|is) (?:running|set)|"
                   r"(?:list|show)(?: me)?(?: my| the| all)? (?:timers|alarms)|"
                   r"how long (?:is )?left on (?:the|my) timer", re.I)
_CANCEL = re.compile(r"(?:cancel|stop|delete|clear|remove|turn off) (?:(all)(?: my| the| of the)? (?:timers|alarms)|"
                     r"(?:the |my )?(?:timer|alarm)(?: (?:number )?(\d{1,3}))?)", re.I)


def _seconds(parts) -> int:
    return sum(int(amount) * _UNITS[unit[0].lower()] for amount, unit in (parts[:2], parts[2:]) if amount)


def _clock(hour: str, minute: str | None, half: str | None) -> str | None:
    """A 24-hour HH:MM, or None when the words do not name one clearly."""
    hours, minutes = int(hour), int(minute or 0)
    if half:
        if not 1 <= hours <= 12:
            return None
        hours = hours % 12 + (12 if half[0].lower() == "p" else 0)
    elif minute is None:  # "at 5" could mean morning or evening
        return None
    return f"{hours:02d}:{minutes:02d}" if hours <= 23 and minutes <= 59 else None


def match_timer(text: str) -> Call | None:
    text = re.sub(r"(?<![ap]\.m)[.?!]+$", "", text.strip())
    if found := _TIMER.fullmatch(text):
        first = found.groups()[:5]
        groups = first if first[0] else found.groups()[5:]
        return Call("direct", "set_timer", {"seconds": _seconds(groups[:4]), "label": groups[4] or ""})
    if found := _ALARM.fullmatch(text):
        when, label = _clock(*found.groups()[:3]), found[4] or ""
    elif found := _REMIND_BEFORE.fullmatch(text):
        when, label = _clock(*found.groups()[:3]), found[4]
    elif found := _REMIND_AFTER.fullmatch(text):
        when, label = _clock(*found.groups()[1:]), found[1]
    else:
        if _LIST.fullmatch(text):
            return Call("direct", "list_timers", {})
        if found := _CANCEL.fullmatch(text):
            return Call("direct", "cancel_timer", {"number": -1 if found[1] else int(found[2] or 0)})
        return None
    return Call("direct", "set_alarm", {"time": when, "label": label}) if when else None
