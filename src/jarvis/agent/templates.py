"""File contents for document workflows. Each builder turns a short spoken phrase into the finished text.

Fields in a phrase are separated by semicolons and list items by commas, because people say
"subject; body" and "milk, eggs, tea". Builders never fail on odd input; they return what they can
and the caller refuses an empty result.
"""
import json
from datetime import datetime

MAX_LINES = 20


def _fields(text: str, count: int) -> list[str]:
    parts = [part.strip() for part in text.split(";")]
    return (parts + [""] * count)[:count]


def _items(text: str) -> list[str]:
    return [item.strip() for item in text.replace(";", ",").split(",") if item.strip()][:MAX_LINES]


def csv_table(text: str, now: datetime) -> str:
    rows = [row.strip() for row in text.split(";") if row.strip()]
    return "\n".join(rows[:MAX_LINES * 2])


def checklist(text: str, now: datetime) -> str:
    return "\n".join(f"- [ ] {item}" for item in _items(text))


def bullets(text: str, now: datetime) -> str:
    return "\n".join(f"- {item}" for item in _items(text))


def numbered(text: str, now: datetime) -> str:
    return "\n".join(f"{number}. {item}" for number, item in enumerate(_items(text), 1))


def markdown_table(text: str, now: datetime) -> str:
    rows = [[cell.strip() for cell in row.split(",")] for row in text.split(";") if row.strip()][:MAX_LINES]
    if len(rows) < 2:
        return ""
    width = len(rows[0])
    lines = ["| " + " | ".join(rows[0]) + " |", "|" + " --- |" * width]
    lines += ["| " + " | ".join((row + [""] * width)[:width]) + " |" for row in rows[1:]]
    return "\n".join(lines)


def meeting_notes(text: str, now: datetime) -> str:
    topic = text.strip()
    return (f"# Meeting notes: {topic}\n\nDate: {now:%d %B %Y}\n\n## Attendees\n\n## Agenda\n\n## Decisions\n\n"
            "## Action items\n- [ ] ") if topic else ""


def journal_entry(text: str, now: datetime) -> str:
    return f"# {now:%A, %d %B %Y}\n\n{text.strip()}" if text.strip() else ""


def email_draft(text: str, now: datetime) -> str:
    subject, body = _fields(text, 2)
    return f"Subject: {subject}\n\n{body}\n" if subject and body else ""


def readme(text: str, now: datetime) -> str:
    name, description = _fields(text, 2)
    return f"# {name}\n\n{description}\n\n## Usage\n\n## License\n" if name and description else ""


def html_page(text: str, now: datetime) -> str:
    title, paragraph = _fields(text, 2)
    if not (title and paragraph) or any(ch in title + paragraph for ch in "<>&"):
        return ""
    return (f"<!DOCTYPE html>\n<html>\n<head><meta charset=\"utf-8\"><title>{title}</title></head>\n"
            f"<body>\n<h1>{title}</h1>\n<p>{paragraph}</p>\n</body>\n</html>")


def json_file(text: str, now: datetime) -> str:
    pairs = [item.split("=", 1) for item in _items(text) if "=" in item]
    return json.dumps({key.strip(): value.strip() for key, value in pairs}, indent=2) if pairs else ""


def invoice(text: str, now: datetime) -> str:
    client, amount, description = _fields(text, 3)
    if not (client and amount and description):
        return ""
    return (f"# Invoice\n\nDate: {now:%d %B %Y}\n\nBill to: {client}\n\nDescription: {description}\n\n"
            f"Amount due: {amount}\n")


def letter(text: str, now: datetime) -> str:
    recipient, body, sender = _fields(text, 3)
    if not (recipient and body):
        return ""
    return f"Dear {recipient},\n\n{body}\n\nSincerely,\n{sender}".rstrip()


def pros_and_cons(text: str, now: datetime) -> str:
    topic, pros, cons = _fields(text, 3)
    if not (topic and (pros or cons)):
        return ""
    lines = [f"# {topic}", "", "## Pros"] + [f"- {item}" for item in _items(pros)]
    return "\n".join(lines + ["", "## Cons"] + [f"- {item}" for item in _items(cons)])


def standup(text: str, now: datetime) -> str:
    yesterday, today, blockers = _fields(text, 3)
    if not (yesterday or today):
        return ""
    return (f"# Stand-up {now:%d %B %Y}\n\n## Yesterday\n{yesterday}\n\n## Today\n{today}\n\n"
            f"## Blockers\n{blockers or 'None'}")


def lines_of(text: str, now: datetime) -> list[str]:
    """Typed line by line into an application: one line per semicolon."""
    return [line.strip() for line in text.split(";") if line.strip()][:MAX_LINES]


def letter_lines(text: str, now: datetime) -> list[str]:
    return letter(text, now).split("\n")


def _list(items: list[str], marker: str = "-") -> str:
    return "\n".join(f"{marker} {item}" for item in items)


def recipe(text: str, now: datetime) -> str:
    title, ingredients, steps = _fields(text, 3)
    if not (title and ingredients and steps):
        return ""
    return f"# {title}\n\n## Ingredients\n{_list(_items(ingredients))}\n\n## Steps\n{numbered(steps, now)}"


def _letter(opening: str, body: str, closing: str, sender: str) -> str:
    return f"{opening}\n\n{body}\n\n{closing}\n{sender}"


def cover_letter(text: str, now: datetime) -> str:
    company, role, name = _fields(text, 3)
    if not (company and role and name):
        return ""
    return _letter(f"Dear Hiring Manager at {company},",
                   f"I am writing to apply for the {role} position. I would welcome the chance to discuss how my "
                   "experience fits the role.", "Sincerely,", name)


def thank_you(text: str, now: datetime) -> str:
    recipient, reason, sender = _fields(text, 3)
    return _letter(f"Dear {recipient},", f"Thank you for {reason}. It meant a great deal to me.", "Warm regards,",
                   sender) if recipient and reason and sender else ""


def apology(text: str, now: datetime) -> str:
    recipient, reason, sender = _fields(text, 3)
    return _letter(f"Dear {recipient},", f"I am sorry for {reason}. I will make it right.", "Sincerely,",
                   sender) if recipient and reason and sender else ""


def birthday(text: str, now: datetime) -> str:
    name, sender = _fields(text, 2)
    return f"Happy birthday, {name}!\n\nWishing you a wonderful day and a great year ahead.\n\n{sender}" \
        if name and sender else ""


def invitation(text: str, now: datetime) -> str:
    event, date, place, host = _fields(text, 4)
    if not (event and date and place and host):
        return ""
    return (f"You are invited to {event}\n\nWhen: {date}\nWhere: {place}\n\n"
            f"Hosted by {host}. Please let us know if you can come.")


def project_plan(text: str, now: datetime) -> str:
    project, goals, milestones = _fields(text, 3)
    if not (project and goals):
        return ""
    return (f"# Project plan: {project}\n\nDate: {now:%d %B %Y}\n\n## Goals\n{_list(_items(goals))}\n\n"
            f"## Milestones\n{checklist(milestones, now)}")


def contacts_csv(text: str, now: datetime) -> str:
    rows = csv_table(text, now)
    return "Name,Email,Phone\n" + rows if rows else ""


def expense_csv(text: str, now: datetime) -> str:
    rows = csv_table(text, now)
    return "Date,Item,Amount\n" + rows if rows else ""


def study_notes(text: str, now: datetime) -> str:
    subject, topic, points = _fields(text, 3)
    return f"# {subject}: {topic}\n\n## Key points\n{_list(_items(points))}\n\n## Questions\n- " \
        if subject and topic and points else ""


def bug_report(text: str, now: datetime) -> str:
    title, steps, expected, actual = _fields(text, 4)
    if not (title and steps and expected and actual):
        return ""
    return (f"# Bug: {title}\n\nDate: {now:%d %B %Y}\n\n## Steps\n{numbered(steps, now)}\n\n"
            f"## Expected\n{expected}\n\n## Actual\n{actual}")


def release_notes(text: str, now: datetime) -> str:
    version, changes = _fields(text, 2)
    return f"# Release {version}\n\nDate: {now:%d %B %Y}\n\n## Changes\n{_list(_items(changes))}" \
        if version and changes else ""


def faq(text: str, now: datetime) -> str:
    question, answer = _fields(text, 2)
    return f"# FAQ\n\n## {question}\n\n{answer}" if question and answer else ""


def glossary(text: str, now: datetime) -> str:
    pairs = [item.split("=", 1) for item in _items(text) if "=" in item]
    return "\n".join(f"- **{term.strip()}**: {meaning.strip()}" for term, meaning in pairs)


def reading_notes(text: str, now: datetime) -> str:
    book, author, notes = _fields(text, 3)
    return f"# {book}\n\nAuthor: {author}\n\n## Notes\n{_list(_items(notes))}" if book and author and notes else ""


def workout(text: str, now: datetime) -> str:
    pairs = [item.split("=", 1) for item in _items(text) if "=" in item]
    if not pairs:
        return ""
    rows = [f"| {day.strip()} | {exercise.strip()} |" for day, exercise in pairs]
    return "\n".join(["| Day | Exercise |", "| --- | --- |", *rows])


def habit_tracker(text: str, now: datetime) -> str:
    habits = _items(text)
    if not habits:
        return ""
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    rows = [f"| {habit} |" + " [ ] |" * 7 for habit in habits]
    return "\n".join(["| Habit | " + " | ".join(days) + " |", "|" + " --- |" * 8, *rows])


def yaml_file(text: str, now: datetime) -> str:
    pairs = [item.split("=", 1) for item in _items(text) if "=" in item]
    return "\n".join(f"{key.strip()}: {value.strip()}" for key, value in pairs)


def ini_file(text: str, now: datetime) -> str:
    section, pairs = _fields(text, 2)
    items = [item.split("=", 1) for item in _items(pairs) if "=" in item]
    return f"[{section}]\n" + "\n".join(f"{key.strip()} = {value.strip()}" for key, value in items) \
        if section and items else ""


def timeline(text: str, now: datetime) -> str:
    pairs = [item.split("=", 1) for item in _items(text) if "=" in item]
    return "# Timeline\n\n" + "\n".join(f"- **{when.strip()}**: {event.strip()}" for when, event in pairs) \
        if pairs else ""


def decision_log(text: str, now: datetime) -> str:
    decision, reasons = _fields(text, 2)
    return f"# Decision: {decision}\n\nDate: {now:%d %B %Y}\n\n## Reasons\n{_list(_items(reasons))}" \
        if decision and reasons else ""


def retrospective(text: str, now: datetime) -> str:
    well, poorly, actions = _fields(text, 3)
    if not (well and poorly and actions):
        return ""
    return (f"# Retrospective {now:%d %B %Y}\n\n## Went well\n{_list(_items(well))}\n\n"
            f"## Did not go well\n{_list(_items(poorly))}\n\n## Actions\n{checklist(actions, now)}")


def okr(text: str, now: datetime) -> str:
    objective, results = _fields(text, 2)
    return f"# Objective: {objective}\n\n## Key results\n{checklist(results, now)}" if objective and results else ""


def blog_post(text: str, now: datetime) -> str:
    title, body = _fields(text, 2)
    return f"---\ntitle: {title}\ndate: {now:%Y-%m-%d}\n---\n\n{body}" if title and body else ""


def essay_outline(text: str, now: datetime) -> str:
    topic, points = _fields(text, 2)
    if not (topic and points):
        return ""
    return f"# Essay: {topic}\n\n## Introduction\n\n## Argument\n{numbered(points, now)}\n\n## Conclusion"
