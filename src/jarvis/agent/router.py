"""Let the model translate a free-form sentence into one of Jarvis's own commands.

The model never produces a command of its own. It picks one entry from a fixed list and fills at most three slots,
and the slot words must appear in what the user said. The rendered command then takes the same checked route as
a typed one, so the approval, verification and window-targeting rules are unchanged.
"""
import re

from ..models.types import Call
from ..tools.actions import READ_ONLY_QUERIES
from .commands import SPOKEN_KEYS
from .intents import COMPUTER_WORDS, conversational_turn
from .prompts import ROUTER_PROMPT

TOOL_NAME = "choose_command"
NONE = "none"
MAX_WORDS = 30
MAX_SCRIPT_CHARS = 500
SHELL = "run powershell {script}"
PLACEHOLDER = re.compile(r"YourUsername|<[^>]*>|path\\to|\bexample\b|\\Users\\User\b", re.I)
UNITS = {"second", "minute", "hour", "day"}
# Entries with {placeholders} take their words from the user's request.
TEMPLATES = [
    "click {argument}", "type {argument}", "search for {argument}", "go to {argument}", "open {argument}",
    "create a folder called {argument}", "remind me to {argument} in {amount} {unit}",
    "minimize this window", "maximize this window", "close this window", SHELL,
    "open this one", "open folder {argument}", "go up one folder", "show numbers", "describe my screen",
    "scroll left", "scroll right",
    "turn the volume up", "turn the volume down", "what time is it", "what day is it",
]
COMMANDS = [*dict.fromkeys(SPOKEN_KEYS), *TEMPLATES]
# Chat is never a command. A question about this computer ("how much space is left?") can be one.
# A command that changes or ends something runs only when the user's own words contain a matching verb, so a
# sentence that merely sounds close ("get this window out of my way") can never close a window or type a poem.
REQUIRED_WORDS = {
    "open this one": r"selected|highlighted|this one|that one",
    "open folder {argument}": r"folder|directory",
    "go up one folder": r"up|parent",
    "show numbers": r"numbers?|labels?|targets",
    "describe my screen": r"screen|display|looking|visible",
    "scroll left": r"left", "scroll right": r"right",
    "close this window": r"close|exit|quit", "close tab": r"close|exit|quit",
    "type {argument}": r"type|enter|input",
    "click {argument}": r"click|press|tap|hit|choose|select",
    "search for {argument}": r"search|look up|google|find|browse",
    "go to {argument}": r"go to|open|visit|navigate|browse", "open {argument}": r"open|launch|start|run",
    "create a folder called {argument}": r"folder|directory", "find": r"find|search|look for|locate",
    "save": r"save|store|keep", "scroll up": r"scroll|up|higher|top", "scroll down": r"scroll|down|lower|bottom",
    "go back": r"back|previous|return|earlier", "go forward": r"forward|next|ahead",
    "find next": r"next|another|following|again", "find previous": r"previous|prior|earlier",
    "go to previous tab": r"tabs?", "go to next tab": r"tabs?",
    "zoom in": r"in|bigger|larger|magnify|enlarge|increase|big|more|zoom",
    "zoom out": r"out|smaller|shrink|reduce|decrease|small|less|tiny|zoom",
    "bigger": r"bigger|larger|big|enlarge|increase", "smaller": r"smaller|shrink|reduce|decrease|small",
    "refresh": r"refresh|reload|update", "reload": r"refresh|reload|update", "refresh page": r"refresh|reload|update",
    "reload page": r"refresh|reload|update",
}
_QUESTION = re.compile(r"\s*(?:why|who|explain|tell me|describe)\b", re.I)
SLOTS = ("argument", "amount", "unit", "script")
TOOL_SCHEMA = {"name": TOOL_NAME, "description": "Pick the command that matches the request, or none.",
               "parameters": {"type": "object", "properties": {
                   "command": {"type": "string", "enum": [*COMMANDS, NONE]},
                   **{slot: {"type": "string"} for slot in SLOTS}},
                   "required": ["command", *SLOTS], "additionalProperties": False}}


def _sound_script(script: str, request: str) -> bool:
    """A shell command is shown to the user only when the request is about this computer and the script looks real."""
    return bool(script and "\n" not in script and len(script) <= MAX_SCRIPT_CHARS
                and COMPUTER_WORDS.search(request) and not PLACEHOLDER.search(script)
                and all(script.count(a) % 2 == 0 for a in ('"', "'")) and script.count("(") == script.count(")"))


def _queries(request):
    return [script for script, subject in READ_ONLY_QUERIES.items()
            if re.search(rf"\b(?:{subject})\b", request, re.I)]


def _eligible(command, request):
    if command == SHELL:
        visual = re.search(r"\b(screen|clickable|buttons?|labels?|visible|cursor|selected|highlighted)\b",
                           request, re.I)
        return not visual and bool(COMPUTER_WORDS.search(request))
    if command == "open this one" and not re.search(r"\b(open|enter|activate|launch)\b", request, re.I):
        return False
    return command not in REQUIRED_WORDS or bool(re.search(rf"\b(?:{REQUIRED_WORDS[command]})\b", request, re.I))


def render(arguments: dict, request: str) -> str | None:
    """The command text for a model's choice, or None when the choice is not usable.

    Words to type, click or search for must come from the user. Only a PowerShell script is written by the model.
    """
    command = arguments.get("command")
    if command not in COMMANDS:
        return None
    slots = {slot: str(arguments.get(slot, "")).strip().strip("'\"") for slot in SLOTS}
    if not _eligible(command, request):
        return None
    wanted = set(re.findall(r"{(\w+)}", command))
    if "script" in wanted:
        # The execution policy separately checks the complete command vector.
        script = str(arguments.get("script", "")).strip()
        if script in READ_ONLY_QUERIES and script not in _queries(request):
            return None
        return command.format(script=script) if _sound_script(script, request) else None
    if "argument" in wanted and (not slots["argument"] or slots["argument"].casefold() not in request.casefold()):
        return None  # the words to type, click or search for must be the user's own
    if "amount" in wanted and not (slots["amount"].isdigit() and slots["unit"].rstrip("s").lower() in UNITS):
        return None
    slots["unit"] = slots["unit"].rstrip("s").lower()
    return command.format(**slots)


def parse_text(text: str) -> dict | None:
    """Read a command the model wrote as plain text, which models without strict tool calling often do."""
    line = next((ln.strip().strip("`'\"") for ln in text.strip().splitlines() if ln.strip()), "")
    if script := re.fullmatch(r"run powershell:? (.+)", line, re.I):
        return {"command": SHELL, "script": script[1]}
    fixed = {c.casefold(): c for c in COMMANDS if "{" not in c}
    if line.casefold() in fixed:
        return {"command": fixed[line.casefold()]}
    for template in (t for t in TEMPLATES if "{" in t and t != SHELL):
        pattern = re.escape(template).replace(r"\{argument\}", "(?P<argument>.+)")
        pattern = pattern.replace(r"\{amount\}", r"(?P<amount>\d+)").replace(r"\{unit\}", r"(?P<unit>\w+)")
        if match := re.fullmatch(pattern, line, re.I):
            return {"command": template, **match.groupdict()}
    return None


def route_command(agent, request: str) -> str | None:
    """Ask the model which command the sentence means; None for questions, chat and anything unmatched."""
    if request.rstrip().endswith("?") or _QUESTION.match(request) or len(request.split()) > MAX_WORDS:
        return None
    if re.match(r"^(?:what|where|when|which)\b", request, re.I) and conversational_turn(request):
        return None
    choices = [c for c in COMMANDS if _eligible(c, request)]
    params = TOOL_SCHEMA["parameters"]
    properties = {**params["properties"], "command": {"type": "string", "enum": [*choices, NONE]}}
    schema = {**TOOL_SCHEMA, "parameters": {**params, "properties": properties}}
    preference = ("For relevant lookups choose run powershell {script} and use one of: "
                  + ", ".join(_queries(request))) if SHELL in choices else "Never choose a shell command."
    messages = [{"role": "system", "content": preference + "\n" + ROUTER_PROMPT + "\n"
                 + "\n".join(f"- {c}" for c in choices)},
                {"role": "user", "content": request}]
    try:
        reply = agent._complete(messages, [schema])
        call = next((c for c in reply.calls if isinstance(c, Call) and c.name == TOOL_NAME), None)
        arguments = call.arguments if call else parse_text(reply.text)
    except Exception:  # noqa: BLE001 - a failed guess must never break a request that would otherwise run
        return None
    return render(arguments, request) if arguments else None
