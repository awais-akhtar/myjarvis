"""Named multi-step workflows that a small model can select instead of planning step by step.

The model only picks a workflow and fills its slots through one constrained call: app, text and path. The slots
become ordinary steps, which then run through the task loop with observation, approval and verification. A
workflow is one table entry; the shared checks (one file path, safe destination, quotable text) apply to all.
"""
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlencode

from ..models.types import Call
from ..tools.desktop import SHAPES
from . import templates
from .commands import FILE_TYPES
from .planner import Step
from .prompts import WORKFLOW_PROMPT

MAX_TEXT_CHARS = 500
MAX_VALUES = 5  # values typed into an application, one step each
TOOL_NAME = "choose_workflow"
EXTENSIONS = rf"\.(?:{FILE_TYPES})\b"
SEARCH_URL = "https://duckduckgo.com/html/"
URL = re.compile(r"https?://[^\s'\"<>]+")


@dataclass(frozen=True)
class Workflow:
    description: str
    app: str | None  # None when the slot names no particular application
    extension: str | tuple
    steps: Callable[[str, list, str], list[str]]
    values: Callable[[str, datetime], list] | None = None  # the slot text turned into the values the steps use
    cue: str = ""  # a pattern in the request that picks this workflow over others that share its file type


def quoted(text: str) -> str:
    """The text wrapped in quotes the command parser accepts."""
    for quote in ("'", '"'):
        if quote not in text:
            return f"{quote}{text}{quote}"
    raise ValueError("Text holding both kinds of quote cannot be typed")


def _typed(app, lines, path):
    """Lines typed one after another, with Enter between them; an empty line is a blank line."""
    steps = [f"open {app}"]
    for line in lines:
        steps.append(f"type {quoted(line)}" if line else "press enter")
        steps.append("press enter")
    return [*steps[:-1], f"save it as {path}"]


def _document(app, values, path):
    return [f"open {app}", f"type {quoted(values[0])}", f"save it as {path}"]


def _spreadsheet(app, values, path):
    """One value per row of the first column, starting in A1."""
    rows = [step for value in values for step in (f"type {quoted(value)}", "press enter")]
    return [f"open {app}", *rows, f"save it as {path}"]


def _table(app, rows, path):
    """Cells joined by a tab inside each row: Tab moves right, and Enter returns to the first column."""
    steps = [f"open {app}"]
    for row in rows:
        for number, cell in enumerate(row.split("\t")):
            steps += (["press tab"] if number else []) + [f"type {quoted(cell)}"]
        steps.append("press enter")
    return [*steps, f"save it as {path}"]


def _total(app, values, path):
    count = len(values)
    return _spreadsheet(app, [*values, f"=SUM(A1:A{count})"], path)


def _slide(app, values, path):
    """Ctrl+Enter moves a new presentation's cursor into the title placeholder."""
    return [f"open {app}", "press ctrl+enter", f"type {quoted(values[0])}", "press escape", f"save it as {path}"]


def _report(app, values, path):
    """A bold title, a blank line, then the body."""
    title, body = (values + [""])[:2]
    return [f"open {app}", "press ctrl+b", f"type {quoted(title)}", "press ctrl+b", "press enter", "press enter",
            f"type {quoted(body)}", f"save it as {path}"]


def _notepad(app, values, path):
    """Notepad restores the last session's tabs, so a new tab keeps the text out of a document the user has open."""
    return [f"open {app}", "press ctrl+n", f"type {quoted(values[0])}", f"save it as {path}"]


def _drawing(app, shapes, path):
    return [f"open {app}", "draw " + " and ".join(f"a {shape}" for shape in shapes), f"save it as {path}"]


def _page_text(app, urls, path):
    return [f"save the text of {urls[0]} as {path}"]


def _page_pdf(app, urls, path):
    return [f"save {urls[0]} as {path}"]


def _search(app, values, path):
    return [f"save the text of {SEARCH_URL}?{urlencode({'q': values[0]})} as {path}"]


def _pdf(app, values, path):
    return [f"make a pdf {path} saying {quoted(values[0])}"]


def _file(app, values, path):
    """A text file with line breaks written as the two characters \\n, which the note command turns into new lines."""
    return [f"create a note {path} saying {quoted(values[0].replace(chr(10), chr(92) + 'n'))}"]


def _commas(limit):
    return lambda text, now: [part.strip() for part in text.split(",") if part.strip()][:limit]


def _one(text, now):
    return [text.strip()] if text.strip() else []


def _rows(text, now):
    """Rows separated by semicolons, cells by commas; each row becomes one tab-joined value."""
    rows = ["\t".join(cell.strip() for cell in row.split(",")) for row in text.split(";") if row.strip()]
    return rows[:templates.MAX_LINES]


def _title_body(text, now):
    parts = [part.strip() for part in text.split(";", 1)]
    return parts if parts[0] and len(parts) == 2 and parts[1] else []


def _urls(text, now):
    return [part.strip() for part in text.split(",") if URL.fullmatch(part.strip())][:1]


def _shapes(text, now):
    return [part.strip().lower() for part in text.split(",") if part.strip().lower() in SHAPES][:MAX_VALUES]


def _built(builder):
    """A values hook for workflows that write a finished text file."""
    return lambda text, now: [built] if (built := builder(text, now)) else []


def _file_flow(description, extension, builder, cue=""):
    names = extension if isinstance(extension, str) else " or ".join(extension)
    return Workflow(f"{description} No application is opened. Slots: app (File), text, "
                    f"path (a relative file name ending in {names}).", None, extension, _file, _built(builder), cue)


WORKFLOWS = {
    "write_in_notepad": Workflow(
        "Open Notepad, type text and save it as a text file. Use only when the request says Notepad. Slots: "
        "app (Notepad), text (the words to type), path (a relative file name ending in .txt).",
        "Notepad", ".txt", _notepad, _one, cue=r"\bnotepad\b"),
    "draw_in_paint": Workflow(
        "Open Paint, draw shapes and save the picture. Slots: app (Paint), text (shapes to draw, separated by "
        "commas, from line, square, rectangle, triangle, cross), path (a relative file name ending in .png).",
        "Paint", ".png", _drawing, _shapes),
    "save_page_pdf": Workflow(
        "Save a web page as a PDF file. Slots: app (Browser), text (the page address, copied exactly), "
        "path (a relative file name ending in .pdf).", None, ".pdf", _page_pdf, _urls, cue=r"https?://"),
    "make_pdf": Workflow(
        "Create a PDF file containing text. Slots: app (PDF), text (the words to put in it), "
        "path (a relative file name ending in .pdf).", None, ".pdf", _pdf, _one),
    "write_note": Workflow(
        "Write a short note into a plain text file, without opening any application. Slots: app (Notes), "
        "text (the words of the note), path (a relative file name ending in .txt or .md).",
        None, (".txt", ".md"), _file, _one),
    "write_document": Workflow(
        "Create a Word document containing text and save it. Slots: app (Word), text (the words to write), "
        "path (a relative file name ending in .docx).", "Word", ".docx", _document, _one),
    "write_letter_document": Workflow(
        "Create a Word letter. Slots: app (Word), text (recipient; body; sender), path (ending in .docx).",
        "Word", ".docx", _typed, lambda t, now: templates.letter_lines(t, now) if templates.letter(t, now) else [],
        cue=r"(?<!cover )\bletter\b"),
    "write_report_document": Workflow(
        "Create a Word report with a bold title. Slots: app (Word), text (title; body), path (ending in .docx).",
        "Word", ".docx", _report, _title_body, cue=r"\b(?:report|title)\b"),
    "write_lines_document": Workflow(
        "Create a Word document with several lines or paragraphs. Slots: app (Word), text (lines separated by "
        "semicolons), path (ending in .docx).", "Word", ".docx", _typed, templates.lines_of,
        cue=r"\b(?:lines|paragraphs)\b"),
    "fill_spreadsheet": Workflow(
        "Create an Excel workbook with values listed down column A and save it. Slots: app (Excel), "
        "text (the values, separated by commas), path (a relative file name ending in .xlsx).",
        "Excel", ".xlsx", _spreadsheet, _commas(MAX_VALUES)),
    "make_table_spreadsheet": Workflow(
        "Create an Excel table. Slots: app (Excel), text (rows separated by semicolons, cells by commas), "
        "path (ending in .xlsx).", "Excel", ".xlsx", _table, _rows, cue=r"\b(?:table|rows|columns)\b"),
    "total_spreadsheet": Workflow(
        "Create an Excel column of numbers with their total underneath. Slots: app (Excel), text (the numbers "
        "separated by commas), path (ending in .xlsx).", "Excel", ".xlsx", _total, _commas(MAX_VALUES),
        cue=r"\b(?:total|sum)\b"),
    "make_slide": Workflow(
        "Create a PowerPoint presentation whose first slide has a title and save it. Slots: app (PowerPoint), "
        "text (the title), path (a relative file name ending in .pptx).", "PowerPoint", ".pptx", _slide, _one),
    "save_page_text": Workflow(
        "Save the text of a web page to a file. Slots: app (Browser), text (the page address, copied exactly), "
        "path (a relative file name ending in .txt).", None, (".txt", ".md"), _page_text, _urls),
    "search_web": Workflow(
        "Search the web for a phrase and save the results page text. Slots: app (Browser), text (the search "
        "phrase), path (a relative file name ending in .txt).", None, (".txt", ".md"), _search, _one),
    "write_csv": _file_flow("Create a CSV table file (rows separated by semicolons, cells by commas).", ".csv",
                            templates.csv_table),
    "write_checklist": _file_flow(
        "Create a checklist or to-do list with one checkbox per item (items separated by commas).",
        (".md", ".txt"), templates.checklist,
        r"\b(?:check ?list|to-?do|shopping list|task list|packing list|grocery)\b"),
    "write_bullet_list": _file_flow("Create a bullet list (items separated by commas).", (".md", ".txt"),
                                    templates.bullets, r"\bbullets?\b"),
    "write_numbered_list": _file_flow("Create a numbered list or agenda (items separated by commas).",
                                     (".md", ".txt"), templates.numbered, r"\b(?:numbered|agenda|ranking)\b"),
    "write_markdown_table": _file_flow("Create a markdown table (rows separated by semicolons, cells by commas, "
                                       "the first row is the header).", ".md", templates.markdown_table,
                                       r"\bmarkdown table\b"),
    "write_meeting_notes": _file_flow("Create meeting notes with a template (text is the meeting topic).",
                                      (".md", ".txt"), templates.meeting_notes, r"\bmeeting\b"),
    "write_journal_entry": _file_flow("Create a dated journal entry (text is the entry).", (".md", ".txt"),
                                      templates.journal_entry, r"\b(?:journal|diary)\b"),
    "write_email_draft": _file_flow("Create an email draft file; it is not sent (text is subject; body).",
                                    (".txt", ".md"), templates.email_draft, r"\be-?mail\b"),
    "write_readme": _file_flow("Create a README (text is name; description).", ".md", templates.readme, r"\breadme\b"),
    "write_html_page": _file_flow("Create a simple web page (text is title; paragraph).", ".html",
                                  templates.html_page),
    "write_json_file": _file_flow("Create a JSON file (text is key=value pairs separated by commas).", ".json",
                                  templates.json_file),
    "write_invoice": _file_flow("Create an invoice (text is client; amount; description).", ".md",
                                templates.invoice, r"\binvoice\b"),
    "write_letter_file": _file_flow("Create a letter as a text file (text is recipient; body; sender).",
                                    (".txt", ".md"), templates.letter, r"(?<!cover )\bletter\b"),
    "write_pros_and_cons": _file_flow("Create a pros and cons list (text is topic; pros; cons).",
                                      (".md", ".txt"), templates.pros_and_cons, r"\bpros and cons\b|pros/cons"),
    "write_standup": _file_flow("Create stand-up notes (text is yesterday; today; blockers).", (".md", ".txt"),
                                templates.standup, r"\bstand-?up\b"),
}


# More file workflows as table rows: name, what it makes, file type, template builder, cue word in the request.
_MORE_FILES = (
    ("write_recipe", "Create a recipe (text is title; ingredients; steps).", ".md", templates.recipe, r"\brecipe\b"),
    ("write_cover_letter", "Create a cover letter (text is company; role; your name).", (".txt", ".md"),
     templates.cover_letter, r"\bcover letter\b"),
    ("write_thank_you", "Create a thank-you note (text is recipient; reason; sender).", (".txt", ".md"),
     templates.thank_you, r"\bthank[- ]?you\b"),
    ("write_apology", "Create an apology note (text is recipient; reason; sender).", (".txt", ".md"),
     templates.apology, r"\bapolog"),
    ("write_birthday_message", "Create a birthday message (text is name; sender).", (".txt", ".md"),
     templates.birthday, r"\bbirthday\b"),
    ("write_invitation", "Create an invitation (text is event; date; place; host).", (".txt", ".md"),
     templates.invitation, r"\binvit"),
    ("write_project_plan", "Create a project plan (text is project; goals; milestones).", (".md", ".txt"),
     templates.project_plan, r"\bproject plan\b"),
    ("write_contacts_csv", "Create a contacts table (rows name,email,phone separated by semicolons).", ".csv",
     templates.contacts_csv, r"\bcontacts?\b"),
    ("write_expense_csv", "Create an expense log (rows date,item,amount separated by semicolons).", ".csv",
     templates.expense_csv, r"\bexpenses?\b"),
    ("write_study_notes", "Create study notes (text is subject; topic; key points).", (".md", ".txt"),
     templates.study_notes, r"\bstudy notes\b|\brevision\b"),
    ("write_bug_report", "Create a bug report (text is title; steps; expected; actual).", (".md", ".txt"),
     templates.bug_report, r"\bbug report\b"),
    ("write_release_notes", "Create release notes (text is version; changes).", (".md", ".txt"),
     templates.release_notes, r"\brelease notes\b|\bchangelog\b"),
    ("write_faq", "Create an FAQ entry (text is question; answer).", ".md", templates.faq, r"\bfaq\b"),
    ("write_glossary", "Create a glossary (text is term=meaning pairs separated by commas).", (".md", ".txt"),
     templates.glossary, r"\bglossary\b"),
    ("write_reading_notes", "Create book notes (text is book; author; notes).", (".md", ".txt"),
     templates.reading_notes, r"\b(?:book|reading) notes\b"),
    ("write_workout_plan", "Create a workout plan table (text is day=exercise pairs separated by commas).", ".md",
     templates.workout, r"\bworkout\b"),
    ("write_habit_tracker", "Create a weekly habit tracker table (text is the habits).", ".md",
     templates.habit_tracker, r"\bhabit tracker\b"),
    ("write_yaml_file", "Create a YAML file (text is key=value pairs separated by commas).", (".yml", ".yaml"),
     templates.yaml_file, ""),
    ("write_ini_file", "Create an INI file (text is section; key=value pairs).", ".ini", templates.ini_file, ""),
    ("write_timeline", "Create a timeline (text is date=event pairs separated by commas).", (".md", ".txt"),
     templates.timeline, r"\btimeline\b"),
    ("write_decision_log", "Create a decision record (text is decision; reasons).", (".md", ".txt"),
     templates.decision_log, r"\bdecision (?:log|record)\b"),
    ("write_retrospective", "Create a retrospective (text is went well; did not; actions).", (".md", ".txt"),
     templates.retrospective, r"\bretro(?:spective)?\b"),
    ("write_okr", "Create OKRs (text is objective; key results).", (".md", ".txt"), templates.okr,
     r"\bokrs?\b"),
    ("write_blog_post", "Create a blog post with front matter (text is title; body).", ".md", templates.blog_post,
     r"\bblog post\b"),
    ("write_essay_outline", "Create an essay outline (text is topic; points).", (".md", ".txt"),
     templates.essay_outline, r"\bessay outline\b|\boutline\b"),
)
WORKFLOWS.update({name: _file_flow(description, extension, builder, cue)
                  for name, description, extension, builder, cue in _MORE_FILES})


def _steps(name: str, slots: dict, now: datetime | None = None) -> list[Step] | None:
    flow = WORKFLOWS[name]
    now = now or datetime.now().astimezone()
    path = slots["path"].strip().strip("'\"")
    app_ok = flow.app is None or slots["app"].strip().casefold() == flow.app.casefold()
    safe_path = path.lower().endswith(flow.extension) and not path.startswith(("/", "\\")) and ":" not in path \
        and ".." not in path
    if not (app_ok and safe_path and len(slots["text"]) <= MAX_TEXT_CHARS):
        return None
    values = flow.values(slots["text"], now) if flow.values else _one(slots["text"], now)
    if not values:
        return None
    try:
        goals = flow.steps(flow.app or "", values, path)
    except ValueError:
        return None
    return [Step(goal) for goal in goals]


TOOL_SCHEMA = {"name": TOOL_NAME, "description": "Select the workflow that fulfils the request.", "parameters": {
    "type": "object", "properties": {k: {"type": "string"} for k in ("workflow", "app", "text", "path")},
    "required": ["workflow", "app", "text", "path"], "additionalProperties": False}}


def _paint_shapes(request: str, found: dict) -> str:
    """The shapes named in the request, in the order spoken, each once."""
    names = re.findall(rf"\b({'|'.join(SHAPES)})\b", request, re.I)
    return ", ".join(dict.fromkeys(name.lower() for name in names))


def _quoted(request: str, found: dict) -> str:
    return found.get("text", "")


# Workflows whose slots can be read straight from the request: name -> (words, one of which the request must
# contain, text reader). Word is left to the planner, which handles its start screen and save dialog well.
RULE_WORKFLOWS = {
    "write_in_notepad": ("notepad", _quoted),
    "draw_in_paint": ("paint", _paint_shapes),
    "fill_spreadsheet": ("excel|spreadsheet|workbook", _quoted),
    "make_slide": ("powerpoint|slide", _quoted),
}


def rule_workflow(request: str, now: datetime | None = None) -> list[Step] | None:
    """Steps for a request that names one note, picture, workbook or slide file and says what goes in it.

    No model is asked: the file name and the quoted words or shape names come from the request itself. A request that
    does not fit, such as a Notepad note with no quoted text, is left to the planner or the model.
    """
    found = grounded({"workflow": "", "app": "", "text": "", "path": ""}, request)
    rule = RULE_WORKFLOWS.get(found["workflow"])
    if not rule or not re.search(rf"\b(?:{rule[0]})\b", request, re.I):
        return None
    text = rule[1](request, found)
    return _steps(found["workflow"], {**found, "text": text}, now) if text else None


def choose_workflow(agent, request: str) -> list[Step] | None:
    """Ask the model to select a workflow for a free-form request; None when none fits or a slot is unusable."""
    # A workflow writes a file. Never let the model invent that destination.
    if len(re.findall(rf"[\w./\\-]+{EXTENSIONS}", request)) != 1:
        return None
    catalogue = "\n".join(f"- {name}: {flow.description}" for name, flow in WORKFLOWS.items())
    messages = [{"role": "system", "content": WORKFLOW_PROMPT + "\n" + catalogue},
                {"role": "user", "content": request}]
    reply = agent._complete(messages, [TOOL_SCHEMA])
    call = next((c for c in reply.calls if c.name == TOOL_NAME), None)
    if call is None:
        return None
    return build_steps(Call(call.id, call.name, grounded(call.arguments, request)))


def grounded(arguments: dict, request: str) -> dict:
    """Prefer a file name, address and quoted text found in the request itself over the model's copy of them.

    Small models shorten paths, reword text and confuse similar workflows, so any value that appears verbatim
    in the request wins, and a file type that only one workflow produces decides the workflow.
    """
    found = dict(arguments)
    quotes = re.findall(r"""(?<!\w)'([^']+)'(?!\w)|"([^"]+)\"""", request)  # an apostrophe in "I'd" is not a quote
    paths = re.findall(rf"[\w./\\-]+{EXTENSIONS}", request)
    if len(paths) == 1:
        found["path"] = paths[0]
        suffix = paths[0].lower()
        cued = [name for name, flow in WORKFLOWS.items()
                if flow.cue and re.search(flow.cue, request, re.I) and suffix.endswith(flow.extension)]
        owners = cued if len(cued) == 1 else [
            name for name, flow in WORKFLOWS.items()
            if not flow.cue and suffix.endswith(flow.extension)]
        if len(owners) == 1:
            found["workflow"] = owners[0]
            found["app"] = WORKFLOWS[owners[0]].app or found.get("app", "")
    urls = URL.findall(request)
    if len(urls) == 1 and not quotes and found.get("workflow") == "write_note":
        found["workflow"] = "save_page_text"  # a note "from" an address means the text of that page
    if found.get("workflow") in {"save_page_text", "save_page_pdf"} and len(urls) == 1:
        found["text"] = urls[0].rstrip(".,;)")
    if len(quotes) == 1:
        found["text"] = "".join(quotes[0])
    if found.get("workflow") == "search_web" and re.match(r"^\s*google\b", request, re.I):
        found["text"] = re.sub(r"^\s*google\s+", "", found.get("text", ""), flags=re.I)
    return found


def build_steps(call: Call) -> list[Step] | None:
    arguments = call.arguments
    name = str(arguments.get("workflow", "")).strip()
    if name not in WORKFLOWS or not all(isinstance(arguments.get(s), str) for s in ("app", "text", "path")):
        return None
    return _steps(name, arguments)
