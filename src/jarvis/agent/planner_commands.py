"""Spoken planner commands (tasks, calendar, .ics, email drafts) read by rules.

Reminder and timer phrases ("remind me ...", "list reminders", "set a timer") are left to ``personal`` and
``timer_commands``; nothing here starts with those words. Every task phrase needs the word "task" (or "done"),
and every event phrase needs "event", "meeting", "appointment" or "schedule", so ordinary sentences fall through.
"""
import re
from datetime import date

from ..models.types import Call
from ..tools.planner_dates import _CLOCK, _DAY, parse_clock, parse_day

_EPOCH = date(2000, 1, 3)  # any date works: only asks whether words name a day
_DAYWORD = r"(today|tomorrow|(?:next |this |on )?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday))"
_ADD_TASK = re.compile(r"(?:add|create|new)(?: a| an)? (?:new )?task(?: to| called)? (.+?)(?: due (.+?))?"
                       r"(?: (high|low) priority)?", re.I)
_LIST_TASKS = re.compile(r"(?:what are|list|show)(?: me)?(?: all)?(?: my)?(?: open)? tasks|"
                         r"what(?:'s| is) on my (?:to-?do|task) list|what do i (?:still )?(?:have|need) to do", re.I)
_DONE = re.compile(r"(?:mark|set) (?:task )?(.+?) (?:as )?(?:done|complete|completed|finished)|"
                   r"(?:complete|finish) (?:the )?task (.+)", re.I)
_DELETE_TASK = re.compile(r"(?:delete|remove|drop) (?:the )?task (.+)", re.I)
_PRIORITY = re.compile(r"(?:make|set) (?:the )?task (.+?) (?:a )?(high|low|normal)(?: priority)?|"
                       r"prioriti[sz]e (?:the )?(?:task )?(.+)", re.I)
_AGENDA = re.compile(rf"(?:what(?:'s| is| do i have)|what do i have) (?:on|for|happening)(?: my (?:calendar|schedule))?"
                     rf"(?: on| for)? {_DAYWORD}|what(?:'s| is) my (?:schedule|agenda) (?:for |on )?{_DAYWORD}|"
                     rf"what(?:'s| is) on my (?:calendar|schedule|agenda)", re.I)
_NEXT = re.compile(r"(?:what(?:'s| is)|when(?:'s| is)) my next (?:meeting|event|appointment)", re.I)
_ADD_EVENT = re.compile(r"(?:(?:add|create|put|book)(?: an?)? (?:new )?(?:event|meeting|appointment)(?: called| for)?|"
                        r"schedule(?: an?)?(?: event| meeting| appointment)?) (.+)", re.I)
_FREE = re.compile(r"am i (?:free|busy|available)(?: on| at| for)? (.+)", re.I)
_IMPORT = re.compile(r"import (?:my |the )?calendar from (.+?\.ics)", re.I)
_EXPORT = re.compile(r"export (?:my |the )?calendar(?: to (.+?\.ics))?", re.I)
_WEEK = re.compile(r"summari[sz]e (?:this|my) week|what(?:'s| is) my week(?: like)?|weekly summary", re.I)
_EMAIL = re.compile(r"(?:draft|prepare)(?: an?)? email to (\S+@\S+?)(?: about (.+?))?(?: saying (.+))?", re.I)


def _split_event(rest: str) -> tuple[str, str] | None:
    """(title, time words): the title is what comes before the first day or clock word."""
    starts = [m.start() for m in (_DAY.search(rest), _CLOCK.search(rest)) if m]
    if not starts:
        return None
    cut = min(starts)
    title = re.sub(r"\s+(?:on|at|for|from)$", "", rest[:cut].strip(), flags=re.I).strip()
    return (title, rest[cut:]) if title else None


def match_planner(text: str) -> Call | None:
    text = re.sub(r"(?<![ap]\.m)[.?!]+$", "", text.strip())
    if found := _ADD_TASK.fullmatch(text):
        args = {"title": found[1], "due": found[2] or ""}
        return Call("direct", "add_task", args | ({"priority": found[3].lower()} if found[3] else {}))
    if _LIST_TASKS.fullmatch(text):
        return Call("direct", "list_tasks", {})
    if found := _DONE.fullmatch(text):
        return Call("direct", "complete_task", {"title": found[1] or found[2]})
    if found := _DELETE_TASK.fullmatch(text):
        return Call("direct", "delete_task", {"title": found[1]})
    if found := _PRIORITY.fullmatch(text):
        title, level = found[1] or found[3], (found[2] or "high").lower()
        return Call("direct", "prioritise_task", {"title": title, "priority": level})
    if found := _AGENDA.fullmatch(text):
        day = next((g for g in found.groups() if g), "today")
        return Call("direct", "agenda", {"day": day})
    if _NEXT.fullmatch(text):
        return Call("direct", "next_event", {})
    if found := _FREE.fullmatch(text):
        rest = found[1]
        if parse_clock(rest) is None:
            return None
        return Call("direct", "agenda", {"day": rest if parse_day(rest, _EPOCH) else "today", "at": rest})
    if found := _ADD_EVENT.fullmatch(text):
        if split := _split_event(found[1]):
            return Call("direct", "add_event", {"title": split[0], "when": split[1]})
        return None
    if found := _IMPORT.fullmatch(text):
        return Call("direct", "import_ics", {"path": found[1]})
    if found := _EXPORT.fullmatch(text):
        return Call("direct", "export_ics", {"path": found[1] or ""})
    if _WEEK.fullmatch(text):
        return Call("direct", "week_summary", {})
    if found := _EMAIL.fullmatch(text):
        return Call("direct", "draft_email", {"to": found[1], "subject": found[2] or "", "body": found[3] or ""})
    return None

