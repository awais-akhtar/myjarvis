"""Named routines: one phrase that expands into several ordinary steps, with no model involved.

A routine only chains commands Jarvis already has, so every step still goes through the same approval and
verification. File names come from the request or from the date, and nothing is overwritten or deleted.
"""
import re
from datetime import datetime

from . import templates
from .workflows import quoted

NAME = r"['\"]?([\w./-]+\.\w{2,5})['\"]?"
FOLDER = r"['\"]?([\w -]{1,40}?)['\"]?"


def _backup(m, now):
    return ["create a folder backups", f"copy {m[1] or m[2]} to backups"]


def _archive(m, now):
    return ["create a folder archive", f"move {m[1]} to archive"]


def _journal(m, now):
    name = f"journal-{now:%Y-%m-%d-%H%M}.md"
    return [f"create a note {name} saying '# {now:%A, %d %B %Y}'", f"open {name}"]


def _review(m, now):
    name = f"review-{now:%Y}-W{now.isocalendar().week:02d}.md"
    body = r"# Weekly review\n\n## Wins\n\n## Lessons\n\n## Next week\n- [ ] "
    return [f"create a note {name} saying '{body}'", f"open {name}"]


def _project(m, now):
    name = m[1].strip().replace(" ", "-")
    return [f"create a folder {name}", f"create a folder {name}/docs", f"create a folder {name}/src",
            f"create a note {name}/README.md saying '# {m[1].strip()}'"]


def _course(m, now):
    name = m[1].strip().replace(" ", "-")
    return [f"create a folder {name}", f"create a note {name}/notes.md saying '# {m[1].strip()} notes'"]


def _file_and_open(name: str, content: str) -> list[str]:
    """Create a new text file and open it; line breaks are written as the two characters \\n."""
    return [f"create a note {name} saying {quoted(content.replace(chr(10), chr(92) + 'n'))}", f"open {name}"]


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:30] or "untitled"


def _meeting(m, now):
    topic = m[1].strip()
    return _file_and_open(f"meeting-{now:%Y-%m-%d}-{_slug(topic)}.md", templates.meeting_notes(topic, now))


def _dated(prefix: str, body: str):
    """A routine that opens today's file for ``prefix`` with a heading and one empty item."""
    return lambda m, now: _file_and_open(f"{prefix}-{now:%Y-%m-%d}.md", f"# {body}, {now:%A %d %B %Y}\n\n- [ ] ")


def _standup(m, now):
    body = f"# Stand-up {now:%d %B %Y}\n\n## Yesterday\n\n## Today\n\n## Blockers\n"
    return _file_and_open(f"standup-{now:%Y-%m-%d}.md", body)


def _gratitude(m, now):
    return _file_and_open(f"gratitude-{now:%Y-%m-%d}.md", f"# Gratitude, {now:%A %d %B %Y}\n\n1. ")


def _reading_list(m, now):
    return _file_and_open(f"reading-list-{now:%Y-%m}.md", "# Reading list\n\n- [ ] ")


def _rename_open(m, now):
    return [f"rename {m[1]} to {m[2]}", f"open {m[2]}"]


# Blank documents with a heading: (phrase naming the topic, file prefix, extension, body with {t} topic and {d} date).
_BLANKS = (
    (r"(?:start|create|open) (?:an? |my )?(?:new )?bug report (?:for|about|on) (.{2,60})", "bug", ".md",
     "# Bug: {t}\n\nDate: {d}\n\n## Steps\n1. \n\n## Expected\n\n## Actual\n"),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?recipe (?:for|called) (.{2,60})", "recipe", ".md",
     "# {t}\n\n## Ingredients\n- \n\n## Steps\n1. "),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?study notes (?:for|on|about) (.{2,60})", "study", ".md",
     "# Study notes: {t}\n\n## Key points\n- \n\n## Questions\n- "),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?project plan (?:for|called) (.{2,60})", "plan", ".md",
     "# Project plan: {t}\n\nDate: {d}\n\n## Goals\n- \n\n## Milestones\n- [ ] "),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?release notes (?:for|version) (.{1,30})", "release", ".md",
     "# Release {t}\n\nDate: {d}\n\n## Added\n- \n\n## Fixed\n- "),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?blog post (?:called|about|on) (.{2,60})", "post", ".md",
     "---\ntitle: {t}\ndate: {d}\n---\n\n"),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?essay outline (?:for|on|about) (.{2,60})", "essay", ".md",
     "# Essay: {t}\n\n## Introduction\n\n## Argument\n1. \n\n## Conclusion"),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?book notes (?:for|on) (.{2,60})", "book", ".md",
     "# {t}\n\n## Summary\n\n## Quotes\n\n## Thoughts"),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?retrospective", "retro", ".md",
     "# Retrospective {d}\n\n## Went well\n- \n\n## Did not go well\n- \n\n## Actions\n- [ ] "),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?okrs? (?:for|on) (.{2,60})", "okr", ".md",
     "# OKRs: {t}\n\n## Objective\n\n## Key results\n- [ ] "),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?decision (?:log|record) (?:for|about) (.{2,60})", "decision", ".md",
     "# Decision: {t}\n\nDate: {d}\n\n## Options\n\n## Decision\n\n## Reason"),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?timeline (?:for|of) (.{2,60})", "timeline", ".md",
     "# Timeline: {t}\n\n- "),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?faq (?:for|about) (.{2,60})", "faq", ".md",
     "# FAQ: {t}\n\n## Question\n\nAnswer"),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?glossary (?:for|of) (.{2,60})", "glossary", ".md",
     "# Glossary: {t}\n\n- **Term**: "),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?workout log", "workout", ".md",
     "# Workout {d}\n\n| Exercise | Sets | Reps |\n| --- | --- | --- |\n|  |  |  |"),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?expense log", "expenses", ".csv", "Date,Item,Amount"),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?contacts? (?:file|list)", "contacts", ".csv", "Name,Email,Phone"),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?habit tracker", "habits", ".md",
     "# Habits, week of {d}\n\n| Habit | Mon | Tue | Wed | Thu | Fri | Sat | Sun |\n| --- | --- | --- | --- | --- | "
     "--- | --- | --- |\n|  | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |"),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?weekly plan", "week", ".md",
     "# Week of {d}\n\n" + "\n\n".join(f"## {day}\n- [ ] " for day in
                                         ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday",
                                          "Sunday"))),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?(?:daily )?log", "log", ".md", "# Log {d}\n\n- "),
)


def _blank(prefix: str, extension: str, body: str):
    def build(m, now):
        topic = (m.group(1) if m.re.groups else "").strip()
        stamp = f"{now:%Y-%m-%d}-{_slug(topic)}" if topic else f"{now:%Y-%m-%d}"
        return _file_and_open(f"{prefix}-{stamp}{extension}", body.format(t=topic, d=f"{now:%d %B %Y}"))
    return build


# Modes: one spoken name that sets the screen and sound and opens what that kind of work needs.
# Every step is an ordinary command, so each still goes through the usual approval.
_MODES = {
    "night": ["set brightness to 25 percent", "turn the volume down"],
    "movie": ["set brightness to 80 percent", "turn the volume up", "open youtube"],
    "presentation": ["set brightness to 100 percent", "mute volume", "minimize all windows"],
    "reading": ["set brightness to 40 percent", "mute volume"],
    "meeting": ["mute volume", "open google meet"],
    "study": ["set brightness to 60 percent", "mute volume", "open notepad"],
    "music": ["turn the volume up", "open youtube"],
    "morning": ["set brightness to 70 percent", "open gmail", "open google calendar", "open weather"],
    "quiet": ["mute volume"],
    "bright": ["set brightness to 100 percent"],
    "dim": ["set brightness to 30 percent"],
    "tidy": ["minimize all windows", "clear the clipboard"],
    "work": ["open notepad", "open calculator", "open google calendar"],
    "research": ["open google", "open wikipedia", "open notepad"],
    "news": ["open news", "open weather"],
    "coding": ["open github", "open stack overflow", "open notepad"],
    "shopping": ["open amazon", "open notepad"],
    "travel": ["open google maps", "open weather", "open google calendar"],
    "writing": ["set brightness to 50 percent", "mute volume", "open notepad", "press ctrl+n"],
    "budget": ["open calculator", "open google sheets"],
    "wrap up": ["take a screenshot", "clear the clipboard", "minimize all windows"],
}


def _mode(m, now):
    return list(_MODES[m[1].lower()])


def _capture_note(m, now):
    return ["take a screenshot", f"add to my notes: screenshot taken at {now:%H:%M}"]


ROUTINES = (
    (rf"(?:make|create) a backup of {NAME}|back up {NAME}", _backup),
    (rf"archive {NAME}", _archive),
    (r"(?:start|open|begin|create) (?:an? |my )?(?:new )?(?:daily )?journal(?: entry)?", _journal),
    (r"(?:start|create|begin) (?:an? |my )?(?:new )?weekly review", _review),
    (rf"(?:start|create|set up|make) (?:a )?new project (?:called |named |folder )?{FOLDER}", _project),
    (rf"(?:set up|create|start) (?:notes|a notes folder) for (?:the )?(?:course |class |subject )?{FOLDER}", _course),
    (r"(?:start|create|open) (?:a )?(?:new )?meeting notes (?:for|about|on) (.{2,60})", _meeting),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?reading list", _reading_list),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?(?:daily )?to-?do list", _dated("todo", "To-do")),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?shopping list", _dated("shopping", "Shopping list")),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?stand-?up notes", _standup),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?gratitude (?:list|journal)", _gratitude),
    (r"(?:start|create|open) (?:an? |my )?(?:new )?(?:daily )?goals? list", _dated("goals", "Goals")),
    (rf"rename {NAME} to {NAME} and open it", _rename_open),
    *((pattern, _blank(prefix, extension, body)) for pattern, prefix, extension, body in _BLANKS),
    (rf"(?:(?:start|turn on|enable|enter|activate|switch to) )?(?:the )?({'|'.join(_MODES)}) mode", _mode),
    (r"show me my day", lambda m, now: ["open google calendar", "open weather", "open news"]),
    (r"(?:open|start) (?:an? |my )?scratch ?pad", lambda m, now: ["open notepad", "press ctrl+n"]),
    (r"paste (?:my |the )?clipboard into (?:a new )?notepad",
     lambda m, now: ["open notepad", "press ctrl+n", "press ctrl+v"]),
    (r"(?:take a )?screenshot and (?:note|log) it", _capture_note),
    (r"(?:clean slate|clear my screen and clipboard)", lambda m, now: ["clear the clipboard", "show desktop"]),
    (r"(?:focus mode|start focus mode)", lambda m, now: ["minimize all windows", "open notepad", "press ctrl+n"]),
    (r"(?:i'm|i am) leaving my desk|lock up|leave my desk",
     lambda m, now: ["clear the clipboard", "lock the computer"]),
)
_COMPILED = tuple((re.compile(pattern, re.I), function) for pattern, function in ROUTINES)


def routine_steps(request: str, now: datetime | None = None) -> list[str] | None:
    """The steps a named routine expands to, or None when the request is not one."""
    text = request.strip().rstrip(".")
    now = now or datetime.now().astimezone()
    for pattern, function in _COMPILED:
        match = pattern.fullmatch(text)
        if match:
            return function(match, now)
    return None
