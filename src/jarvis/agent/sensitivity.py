"""Which actions are sensitive enough that Jarvis asks first, even while it is solving a problem on its own.

Everything else a solver does (opening, clicking, typing, scrolling, switching windows, reading) is routine and is
not interrupted. Paying, agreeing to terms and signing in are not on this list: they are never done at all.
"""
import re

from ..models.types import Call

SENSITIVE_TOOLS = {
    "run_command": "it runs a command on your computer",
    "power": "it changes the power state",
    "recycle_selected": "it deletes files",
    "empty_recycle_bin": "it empties the Recycle Bin for good",
    "write_file": "it writes a file",
    "file_task": "it changes files",
    "sort_downloads": "it moves files",
    "rename_selected": "it renames a file",
    "macro_delete": "it deletes a saved routine",
    "save_detail": "it stores personal details",
    "forget_detail": "it deletes personal details",
    "fill_form": "it fills in a form with your details",
    "permissions": "it changes what Jarvis is allowed to do",
    "ask_larger_model": "it sends your request to an online model",
    "remove_entry": "that deletes one of your saved entries",
    "restart_service": "that stops and starts a Windows service",
    "restart_explorer": "that closes every open File Explorer window",
    "close_tabs": "it closes browser tabs",
    "steer_send": "it sends something",
    "steer_reply": "it writes a reply",
    "radio": "it switches a wireless connection",
    "power_plan": "it changes how the computer uses power",
}
_DANGEROUS_KEYS = {"alt+f4", "shift+delete", "ctrl+shift+delete", "ctrl+shift+w", "win+l"}
_CLOSING = {"close", "quit", "exit"}
_SECRET = re.compile(r"pass(?:word|code|wd)|secret|token|api[ _-]?key|\bpin\b|card number|cvv|one[- ]time", re.I)


def why_sensitive(call: Call, window_title: str = "") -> str:
    """The reason to ask first for this call, or "" when it is routine."""
    if reason := SENSITIVE_TOOLS.get(call.name):
        return reason
    arguments = call.arguments
    key = str(arguments.get("key", "")).lower()
    if call.name == "press_key" and key in _DANGEROUS_KEYS:
        return "it closes or deletes things without a way back"
    closing = call.name in {"window_action", "window_state"} and str(arguments.get("action", "")).lower() in _CLOSING
    if closing and window_title.lstrip().startswith(("*", "\u25cf")):
        return "that window has unsaved changes"
    if any(isinstance(v, str) and _SECRET.search(v) for k, v in arguments.items() if k in {"text", "value", "name"}):
        return "it involves a password or secret"
    return ""
