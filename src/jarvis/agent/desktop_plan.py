"""Compile explicit multi-window requests into verified UI Automation steps."""
import json
import re
from dataclasses import dataclass

from ..models.types import Call


@dataclass(frozen=True)
class WindowTask:
    handle: int
    field: str
    text: str
    button: str


WINDOW_TITLE = re.compile(r"""\bwindow\s+(?:(?:named|titled)\s+)?(['"])(.+?)\1""", re.I)


def resolve_window_titles(request, windows):
    """Replace quoted window titles only when they identify one window."""
    quoted = [m.span() for m in re.finditer(r"\x27[^\x27]*\x27|\x22[^\x22]*\x22", request)]
    def resolve(match):
        if any(start < match.start() < end for start, end in quoted):
            return match[0]
        title = match[2].casefold()
        candidates = [w for w in windows if title in w["title"].casefold()]
        exact = [w for w in candidates if w["title"].casefold() == title]
        candidates = exact or candidates
        if len(candidates) != 1:
            raise ValueError(f"Found {len(candidates)} windows matching {match[2]!r}. Use the full title.")
        return f"window {candidates[0]['handle']}"
    return WINDOW_TITLE.sub(resolve, request)


def compile_window_tasks(request):
    """Recognize explicit field assignments followed by a shared button action.

    Reject unrecognized clauses so the planner can handle them separately.
    """
    text = re.sub(r"^\s*(?:using (?:the )?available tools,\s*)?", "", request, flags=re.I)
    pattern = re.compile(
        r"""(?:put|enter|type|set)\s+(['"])(.*?)\1\s+(?:in|into|to)\s+(?:the\s+)?"""
        r"""([\w -]+?)\s+(?:field|box|input)\s+(?:of|in|on)\s+window\s+(\d+)""", re.I)
    tasks = []
    position = 0
    while True:
        match = pattern.match(text, position)
        if not match:
            return None
        tasks.append((int(match[4]), match[3].strip(), match[2]))
        position = match.end()
        join = re.match(r"\s+and\s+", text[position:], re.I)
        if not join:
            break
        position += join.end()
        # Later assignments may omit the repeated verb.
        if text[position:position + 1] in {"'", '"'}:
            text = text[:position] + "put " + text[position:]
    tail = text[position:]
    action = re.fullmatch(
        r"\s*\.\s*(?:activate|click|invoke|press)\s+(?:the\s+)?([\w -]+?)"
        r"\s+in\s+(?:each|both)\s+windows?"
        r"(?:\s+and\s+(?:check|verify)\s+(?:both|the|their)\s+results?)?\s*\.?", tail, re.I)
    if not action or len({t[0] for t in tasks}) != len(tasks):
        return None
    return [WindowTask(handle, field, value, action[1].strip()) for handle, field, value in tasks]


def execute_window_tasks(agent, tasks):
    """Use normal approval policy and stop at the first unverified step."""
    steps = []
    for task in tasks:
        steps.extend([
            {"handle": task.handle, "action": "focus", "name": "", "text": ""},
            {"handle": task.handle, "action": "set_text", "name": task.field, "text": task.text},
            {"handle": task.handle, "action": "invoke", "name": task.button, "text": ""},
            {"handle": task.handle, "action": "verify_text", "name": "", "text": task.text}])
    return execute_grounded_plan(agent, steps)


PLAN_ACTIONS = {"focus", "set_text", "invoke", "select", "toggle", "expand", "collapse", "verify_text"}


def semantic_search_entries(request):
    """Read user supplied search values scoped to explicit window handles."""
    clause = re.compile(
        r"""in\s+window\s+(\d+)\s+(?:search\s+for|look\s+up|find)\s+(['"])(.*?)\2""",
        re.I)
    remaining = request.strip()
    entries = []
    while True:
        match = clause.match(remaining)
        if not match or not match[3]:
            return None
        entries.append((int(match[1]), match[3]))
        remaining = remaining[match.end():].lstrip()
        if not remaining.startswith("."):
            return None
        remaining = remaining[1:].lstrip()
        if remaining.lower().startswith("in window "):
            continue
        break
    if not re.fullmatch(
        r"(?:verify|check) (?:the |both )?results? (?:in|for) (?:each|both) windows?\.?",
        remaining, re.I):
        return None
    return entries if len(entries) >= 2 and len({h for h, _ in entries}) == len(entries) else None


def active_search_text(request):
    """Extract one explicitly scoped search value for the foreground window."""
    match = re.fullmatch(
        r"""(?:search\s+for|look\s+up|find)\s+(['"])(.*?)\1\s+in\s+(?:the\s+)?active\s+window"""
        r"""(?:\s+and\s+(?:check|verify)\s+(?:the\s+)?result)?\.?""",
        request.strip(), re.I)
    return match[2] if match and match[2] else None


def select_controls_schema(inventory):
    edits = sorted({c["name"] for c in inventory["controls"] if c["type"] == "Edit"
                    and c["name"] and c.get("enabled", True) and not c.get("password", False)})
    buttons = sorted({c["name"] for c in inventory["controls"] if c["type"] == "Button"
                      and c["name"] and c.get("enabled", True) and not c.get("password", False)})
    if not edits or not buttons:
        return None
    return {"name": "select_controls", "description": "Select one editable field and one button.",
            "parameters": {"type": "object", "properties": {
                "field": {"type": "string", "enum": edits},
                "button": {"type": "string", "enum": buttons}},
                "required": ["field", "button"], "additionalProperties": False}}


def select_search_controls(agent, request, handle, value, observation):
    """Ask the local model for two grounded control names."""
    schema = select_controls_schema(observation)
    if not schema:
        return None
    prompt = [
        {"role": "system", "content": "Select the edit field and button for this search. "
         "Return select_controls using only listed names."},
        {"role": "user", "content": json.dumps({
            "request": request, "target_window": handle, "search_text": value,
            "controls": schema["parameters"]}, ensure_ascii=False)}]
    try:
        reply = agent._complete(prompt, [schema])
    except (ValueError, RuntimeError):
        return None
    return (reply.calls[0].arguments if len(reply.calls) == 1
            and reply.calls[0].name == "select_controls" and {"field", "button"} <= set(reply.calls[0].arguments)
            else None)


def selected_search_steps(entries, selections, inventory, request):
    steps = []
    for handle, value in entries:
        choice = selections.get(handle)
        if not choice or handle not in inventory:
            return None
        steps.extend([
            {"handle": handle, "action": "focus", "name": "", "text": ""},
            {"handle": handle, "action": "set_text", "name": choice["field"], "text": value},
            {"handle": handle, "action": "invoke", "name": choice["button"], "text": ""},
            {"handle": handle, "action": "verify_text", "name": "", "text": value}])
    return steps if validate_window_plan(steps, request, inventory) else None


def ground_search_requests(request, inventory):
    """Resolve explicit searches against unique, observed UIA controls."""
    clause = re.compile(r"""in\s+window\s+(\d+)\s+search\s+for\s+(['"])(.*?)\2""", re.I)
    remaining = request.strip()
    searches = []
    while True:
        match = clause.match(remaining)
        if not match:
            return None
        searches.append((int(match[1]), match[3]))
        remaining = remaining[match.end():].lstrip()
        if not remaining.startswith("."):
            return None
        remaining = remaining[1:].lstrip()
        if remaining.lower().startswith("in window "):
            continue
        break
    if not re.fullmatch(r"(?:verify|check) (?:the |both )?results? (?:in|for) (?:each|both) windows?\.?",
                        remaining, re.I):
        return None
    if len(searches) < 2 or len({h for h, _ in searches}) != len(searches):
        return None
    steps = []
    for handle, text in searches:
        if handle not in inventory or not text:
            return None
        controls = [c for c in inventory[handle]["controls"]
                    if c.get("enabled", True) and not c.get("password", False)]
        fields = [c for c in controls if c["type"] == "Edit"
                  and c["name"].casefold() in {"search", "find", "search box"}]
        buttons = [c for c in controls if c["type"] == "Button"
                   and c["name"].casefold() in {"search", "find"}]
        if len(fields) != 1 or len(buttons) != 1:
            return None
        steps.extend([
            {"handle": handle, "action": "focus", "name": "", "text": ""},
            {"handle": handle, "action": "set_text", "name": fields[0]["name"], "text": text},
            {"handle": handle, "action": "invoke", "name": buttons[0]["name"], "text": ""},
            {"handle": handle, "action": "verify_text", "name": "", "text": text}])
    return steps if validate_window_plan(steps, request, inventory) else None


def ground_field_requests(request, inventory):
    """Ground quoted field, button and expected result names in any UIA window."""
    clause = re.compile(
        r"""in window (\d+),?\s+(?:set|enter|put|type)\s+(['"])(.*?)\2\s+"""
        r"""(?:in|into|to)\s+(?:the\s+)?(['"])(.*?)\4\s+(?:field|box|input)?"""
        r"""\s+and\s+(?:click|press|invoke)\s+(['"])(.*?)\6"""
        r"""\s+and\s+(?:verify|check)\s+(['"])(.*?)\8""", re.I)
    position = 0
    steps = []
    seen = set()
    while position < len(request):
        match = clause.match(request, position)
        if not match:
            return None
        handle, value, field, button, expected = (
            int(match[1]), match[3], match[5], match[7], match[9])
        if handle in seen or handle not in inventory or not value or not expected:
            return None
        controls = inventory[handle]["controls"]
        for name, kind in ((field, "Edit"), (button, "Button")):
            matches = [c for c in controls if c["name"].casefold() == name.casefold()
                       and c["type"] == kind and c.get("enabled", True)
                       and not c.get("password", False)]
            if len(matches) != 1:
                return None
        steps.extend([
            {"handle": handle, "action": "focus", "name": "", "text": ""},
            {"handle": handle, "action": "set_text", "name": field, "text": value},
            {"handle": handle, "action": "invoke", "name": button, "text": ""},
            {"handle": handle, "action": "verify_text", "name": "", "text": expected}])
        seen.add(handle)
        position = match.end()
        join = re.match(r"\s*[.;]\s*", request[position:])
        if join:
            position += join.end()
        elif position < len(request):
            return None
    return steps if len(seen) >= 2 and validate_window_plan(steps, request, inventory) else None


def validate_window_plan(steps, request, inventory):
    """Reject unknown targets and plans without independent result checks."""
    if not isinstance(steps, list) or not 1 <= len(steps) <= 24:
        return False
    changed, verified = set(), set()
    entered, control_names = set(), set()
    kinds = {
        "set_text": {"Edit"}, "invoke": {"Button", "MenuItem", "Hyperlink", "SplitButton"},
        "select": {"ListItem", "TabItem", "TreeItem", "RadioButton", "DataItem"},
        "toggle": {"CheckBox", "Button", "TreeItem"},
        "expand": {"ComboBox", "TreeItem", "MenuItem"},
        "collapse": {"ComboBox", "TreeItem", "MenuItem"}}
    for step in steps:
        if not isinstance(step, dict) or set(step) != {"handle", "action", "name", "text"}:
            return False
        handle, action, name, text = (step[k] for k in ("handle", "action", "name", "text"))
        if (type(handle) is not int or handle not in inventory or
                not isinstance(action, str) or action not in PLAN_ACTIONS):
            return False
        if not isinstance(name, str) or not isinstance(text, str):
            return False
        if action == "focus":
            continue
        if action == "verify_text":
            if not text.strip() or handle not in changed:
                return False
            verified.add(handle)
            continue
        controls = inventory[handle]["controls"]
        matches = [c for c in controls if c["name"].casefold() == name.casefold()
                   and c.get("enabled", True) and not c.get("password", False)]
        if len(matches) != 1 or matches[0]["type"] not in kinds[action]:
            return False
        if action == "set_text" and (not text or text not in request):
            return False
        if action == "set_text":
            entered.add(text)
        control_names.add(name.casefold())
        changed.add(handle)
        verified.discard(handle)
    quoted = {m[1] for m in re.findall(r"""(['"])(.*?)\1""", request)}
    if any(value not in entered and value.casefold() not in control_names for value in quoted):
        return False
    return bool(changed) and changed == set(inventory) and changed <= verified


def execute_grounded_plan(agent, steps):
    """Execute through the same approval and cancellation gates as normal tools."""
    for step in steps:
        handle, action = step["handle"], step["action"]
        if action == "focus":
            name, args = "window_action", {"handle": handle, "action": "focus"}
        elif action == "verify_text":
            name, args = "verify_window_text", {"handle": handle, "text": step["text"]}
        else:
            name, args = "control_action", {"handle": handle, "name": step["name"], "action": action}
            if action == "set_text":
                args["text"] = step["text"]
        result = agent.execute(Call("grounded-plan", name, args))
        if not isinstance(result, dict) or "error" in result:
            reason = result.get("error", "Unexpected result") if isinstance(result, dict) else "Unexpected result"
            return f"Task incomplete in window {handle}: {reason}"
        if result.get("verified") is False:
            return f"Task incomplete: window action could not be verified in window {handle}."
        if action == "set_text" and not result.get("value_verified"):
            return f"Task incomplete: field value could not be verified in window {handle}."
        if result.get("state_verified") is False:
            return f"Task incomplete: control state could not be verified in window {handle}."
        if action == "verify_text" and not result.get("verified"):
            return f"Task incomplete: result text could not be verified in window {handle}."
    return "Verified the planned result labels in all targeted windows."
