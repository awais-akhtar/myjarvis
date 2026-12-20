"""Spoken commands for the life skills, read by rules.

Every pattern is anchored and names its skill ("stopwatch", "habit", "shopping list", "journal", ...), so
ordinary sentences fall through. "create/start a shopping list, journal or habit tracker" is left to the file
routines, and days until a calendar date or a built-in holiday is left to ``personal``.
"""
import re
from datetime import datetime

from ..models.types import Call
from .personal import days_until

_LIST = r"(?:my |the )?(?:shopping|grocery) list"
_AMOUNT = r"(?:rs\.? ?|\$|£|€)?(\d[\d,]*(?:\.\d{1,2})?)(?: ?(?:rupees|dollars|pounds|euros|bucks))?"
_PERIOD = r"(today|this week|this month|in total)"
_PERIODS = {"today": "today", "this week": "week", "this month": "month", "in total": "all"}
# "copy my ..." means something else for these.
_NOT_SNIPPET = re.compile(r"\b(?:clipboard|path|file|files|folder|screen|selection|text|link|url|download|"
                          r"last|this|that|to|into|onto|from)\b|\.", re.I)
_NOT_EVENT = re.compile(r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|weekend|tomorrow|today|"
                        r"january|february|march|april|may|june|july|august|september|october|november|december|"
                        r"next|end of)\b|\d", re.I)


def _fixed(tool):
    return tool, lambda m: {}


def _named(tool, key):
    return tool, lambda m: {key: next(g for g in m.groups() if g).strip(" \"'")}


_RULES = (
    # stopwatch
    (r"(?:start|resume|begin) (?:the |a |my )?stopwatch", _fixed("stopwatch_start")),
    (r"(?:stopwatch )?lap|(?:record|mark|take) (?:a )?lap", _fixed("stopwatch_lap")),
    (r"(?:stop|pause) (?:the |my )?stopwatch", _fixed("stopwatch_stop")),
    (r"(?:reset|clear) (?:the |my )?stopwatch", _fixed("stopwatch_reset")),
    (r"(?:check|read|show) (?:the |my )?stopwatch|stopwatch (?:time|status)|show (?:my |the )?laps",
     _fixed("stopwatch_status")),
    # pomodoro
    (r"(?:start|begin) (?:a |the |my )?pomodoro(?: timer| session)?(?: (?:for|with) (\d) cycles?)?|"
     r"(?:start|begin) (\d) pomodoros?",
     ("pomodoro_start", lambda m: {"cycles": int(m[1] or m[2])} if m[1] or m[2] else {})),
    (r"(?:stop|end|cancel) (?:the |my )?pomodoro(?: timer| session)?", _fixed("pomodoro_stop")),
    # habits
    (r"(?:add|track)(?: a| the)?(?: new)? habit(?: called| of)? (.+)", _named("habit_add", "name")),
    (r"(?:check|tick) off (?:the |my )?habit (.+)|(?:check|tick) off (?:the |my )?(.+?) habit|habit (.+?) done",
     _named("habit_done", "name")),
    (r"(?:show|list|read)(?: me)? (?:my |the )?habits(?: streaks?)?|(?:what are )?my habit streaks?",
     _fixed("habit_list")),
    (r"(?:delete|remove) (?:the |my )?habit (.+)", _named("habit_delete", "name")),
    # expenses
    (rf"(?:add|log|record)(?: an?)? expense(?: of)? {_AMOUNT}(?: (?:for|on) (.+))?|"
     rf"i (?:just )?spent {_AMOUNT} (?:on|for) (.+)",
     ("expense_add", lambda m: {"amount": m[1] or m[3], **({"category": m[2] or m[4]} if m[2] or m[4] else {})})),
    (rf"(?:how much (?:did i spend|have i spent)|(?:what(?:'s| is| are) )?(?:show )?"
     rf"my (?:total )?(?:expenses|spending))"
     rf"(?: on (?!{_PERIOD}$)(.+?))?(?: (?:for )?{_PERIOD})?",
     # groups: 1 is the lookahead's, 2 the category, 3 the period
     ("expense_total", lambda m: {"period": _PERIODS[(m[3] or "today").lower()],
                                  **({"category": m[2]} if m[2] else {})})),
    (r"(?:delete|remove|undo) (?:the |my )?last expense", _fixed("expense_delete_last")),
    (r"(?:clear|delete) (?:all )?(?:my |the )?expenses", _fixed("expense_clear")),
    # countdowns
    (r"(?:save|add)(?: a| the)? countdown(?: to| for| called)? (.+?) (?:on|as|is) (.+)",
     ("countdown_save", lambda m: {"name": m[1], "date": m[2]})),
    (r"(?:list|show|read)(?: me)? (?:my |the )?countdowns", _fixed("countdown_list")),
    (r"(?:delete|remove) (?:the |my )?countdown(?: to| for| called)? (.+)", _named("countdown_delete", "name")),
    # journal
    (r"(?:add to|write in|write to) (?:my |the )?(?:journal|diary)(?: that)?[:, ]+(.+)|"
     r"(?:journal|dear diary)(?: that\b|[:,]) *(.+)", _named("journal_add", "text")),
    (r"(?:read|show)(?: me)? (?:today's|todays) (?:journal|diary)|(?:read|show)(?: me)? (?:my )?(?:journal|diary)"
     r"(?: for| from)? today|what did i (?:write|journal) today", _fixed("journal_today")),
    (r"(?:search|look in|look through) (?:my |the )?(?:journal|diary) for (.+)", _named("journal_search", "query")),
    # shopping list
    (rf"(?:add|put) (.+?) (?:to|on) {_LIST}", _named("shopping_add", "item")),
    (rf"(?:remove|delete|take) (.+?) (?:from|off) {_LIST}", _named("shopping_remove", "item")),
    (rf"(?:read|show)(?: me)? {_LIST}|what(?:'s| is) on {_LIST}", _fixed("shopping_read")),
    (rf"(?:clear|empty|delete) {_LIST}", _fixed("shopping_clear")),
    # snippets
    (r"save(?: a)? snippet(?: called| named)? (.+?) as[: ]+(.+)",
     ("snippet_save", lambda m: {"name": m[1], "text": m[2]})),
    (r"(?:list|show|read)(?: me)? (?:my |the )?(?:saved )?snippets", _fixed("snippet_list")),
    (r"(?:delete|remove|forget) (?:the |my )?snippet(?: called| named)? (.+)", _named("snippet_delete", "name")),
)
_COMPILED = tuple((re.compile(pattern, re.I), tool, build) for pattern, (tool, build) in _RULES)
_COPY = re.compile(r"copy (?:my snippet|(?:the )?snippet|my) (.{1,60})", re.I)
_UNTIL = re.compile(r"(?:how many days (?:are (?:there |left )?)?(?:until|till|to)|how long (?:until|till)|"
                    r"days (?:until|till|to)|countdown (?:to|for)) (.{2,60})", re.I)


def match_life(text: str) -> Call | None:
    # Saved text keeps its punctuation; only the command's own closing mark is dropped.
    text = text.strip()
    if not re.match(r"(?:save|journal|dear diary|add to|write)\b", text, re.I):
        text = re.sub(r"[.?!]+$", "", text)
    for pattern, tool, build in _COMPILED:
        if found := pattern.fullmatch(text):
            return Call("direct", tool, build(found))
    if (found := _COPY.fullmatch(text)) and not _NOT_SNIPPET.search(found[1]):
        return Call("direct", "snippet_copy", {"name": found[1]})
    if found := _UNTIL.fullmatch(text):
        name = found[1].strip()
        if not _NOT_EVENT.search(name) and days_until(name, datetime.now()) is None:
            return Call("direct", "countdown_days", {"name": name})
    return None
