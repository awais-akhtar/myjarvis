"""Clause-level analysis of user requests: which actions were asked for, in what order."""
import re

# Tools that change state; a verified call to one counts as a completed action.
ACTION_TOOLS = {"window_state", "open_app", "window_action", "control_action", "input_action", "press_key",
                "screen_click", "locate_click", "open_settings", "write_file", "volume",
                "media_key", "browse", "run_command", "save_document", "save_page_text",
                "file_task", "make_pdf", "open_url", "save_screenshot", "lock_screen",
                "clipboard", "brightness", "open_folder", "mouse", "sound", "theme", "radio", "display_mode", "power",
                "power_plan",
                "move_window_to_screen", "arrange_apps",
                "close_popup", "point_at", "drag_text", "open_place", "open_item", "go_back",
                "go_up", "new_folder", "scroll",
                "system_key", "undo", "macro_delete", "watch_screen", "save_detail", "forget_detail", "fill_form",
                "sort_downloads", "undo_sort", "restore_layout", "rename_selected", "recycle_selected",
                "empty_recycle_bin", "show_desktop", "switch_window", "focus_start", "scroll_until",
                "click_number", "make_presentation", "make_document",
                "make_spreadsheet", "office_add_slide", "office_restyle", "office_add_text", "office_format",
                "office_set_cell", "office_total", "office_chart", "office_slideshow", "office_save",
                "office_sheet", "office_range", "office_slide", "office_table", "office_find", "app_shortcut",
                "office_design", "edit_pdf", "office_pdf"}

# The tools that can carry out each requested verb. A verb is satisfied only by one of its own tools, so a
# model that calls open_app when asked to type earns no credit for typing.
VERB_TOOLS = {
    "focus": {"window_action", "control_action", "screen_click", "locate_click"},
    "set": {"control_action", "input_action", "open_settings", "volume", "media_key"},
    "click": {"control_action", "screen_click", "locate_click", "mouse"},
    "drag": {"mouse"},
    "open": {"open_app", "file_task", "open_url", "open_folder", "window_action", "open_settings", "browse",
             "control_action"},
    "close": {"window_action", "control_action", "press_key"},
    "switch": {"window_action", "control_action"},
    "launch": {"open_app", "browse"},
    "type": {"input_action", "control_action", "press_key"},
    "scroll": {"input_action", "press_key", "control_action"},
    "save": {"save_document", "save_page_text", "make_pdf", "press_key", "control_action", "window_action",
             "write_file", "input_action"},
    "select": {"control_action", "screen_click", "locate_click", "window_action", "input_action", "press_key"},
    "invoke": {"control_action"},
    "press": {"press_key", "input_action", "control_action"},
    "toggle": {"control_action"},
    "minimize": {"window_action"},
    "maximize": {"window_action"},
    "paste": {"press_key"},
}
_VERBS = "(?:" + "|".join(VERB_TOOLS) + ")"
_QUOTED = re.compile(r"(?<!\w)'[^']*'(?!\w)|\"[^\"]*\"")  # an apostrophe inside a word is no quote
_QUESTION = re.compile(r"\s*(how|what|why|when|can you explain|explain)\b", re.I)
_NEXT = (rf"(?:{_VERBS}|copy|cut|undo|redo|go (?:on|to|into|back|up)|back|new folder|"
         r"double click|right click|search|show numbers)")
_SEPARATOR = re.compile(
    rf"(?:[,\.]\s*(?:(?:and )?then |and )?|\s+(?:and then|then|and)\s+)(?:ok(?:ay)?[, ]+)?(?={_NEXT}\b)", re.I)
MAX_ACTIONS = 8


def requested_verbs(request: str) -> list[str]:
    """The action verbs of a fresh task, in order, ignoring quoted text."""
    if _QUESTION.match(request):
        return []
    unquoted = _QUOTED.sub("", request)
    return [v.lower() for v in re.findall(rf"\b{_VERBS}\b", unquoted, re.I)][:MAX_ACTIONS]


# Words that point at something on this computer. A request with none of them and no action verb is conversation.
COMPUTER_WORDS = re.compile(
    r"\b(?:screen|window|windows|file|files|folder|folders|desktop|app|apps|browser|page|tab|document|screenshot|"
    r"running|clipboard|volume|settings|taskbar|menu|button|icon|computer|pc|disk|drive|space|storage|memory|ram|cpu|"
    r"battery|network|wifi|process|processes|programs|usage|uptime|laptop)\b", re.I)


def needs_tools(request: str) -> bool:
    """Whether a request may need to act on this computer; everything else is answered in words alone."""
    return bool(requested_verbs(request) or COMPUTER_WORDS.search(request))


def conversational_turn(request: str) -> bool:
    """Keep social remarks and ordinary questions out of the desktop command picker."""
    if needs_tools(request):
        return False
    return bool(re.match(
        r"^(?:hello|hi|hey|good (?:morning|evening|afternoon)|my name is|i(?:'m| am)|"
        r"how|what|where|who|why|when|which|tell me|explain|thanks?|thank you|"
        r"and what|and how|go on|continue|yes|no|that sounds)\b", request, re.I))


def requested_actions(request: str) -> int:
    """Estimate explicit action clauses for a fresh task."""
    return len(requested_verbs(request))


def split_actions(request: str) -> list[str]:
    """Split explicit sequential clauses while preserving quoted text."""
    masked = _QUOTED.sub(lambda m: "§" * len(m.group()), request)
    matches = list(_SEPARATOR.finditer(masked))
    if not matches:
        return [request]
    parts, start = [], 0
    for match in matches:
        parts.append(request[start:match.start()].strip())
        start = match.end()
    parts.append(request[start:].strip())
    return parts
