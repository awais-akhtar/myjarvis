"""Screens that pop up over an application: dialogs, privacy notices, first-run, sign-in and licence screens.

Jarvis reads them and closes them only with buttons that decline or postpone. Agreeing, allowing, activating,
installing, paying and entering credentials stay with the user.
"""
import re
import time

from . import desktop, focus, mouse, reading

# In order of preference: the choice that shares the least comes first. "Close" also covers a title bar's cross.
SAFE_BUTTONS = ("Reject all", "Reject all cookies", "Reject", "Decline all", "Decline", "Don't allow",
                "Only required", "Only necessary", "Necessary only", "Don't send", "Not now", "No thanks",
                "No, thanks", "No, thank you", "Maybe later", "Remind me later", "Later", "Skip for now", "Skip",
                "Dismiss", "Cancel", "Close")
# Words safe to click from a picture of the screen: unlike "Close" or "Cancel", they only ever belong to a pop-up.
SEEN_BUTTONS = ("Reject all", "Decline all", "Only necessary", "Necessary only", "Don't allow", "No thanks",
                "No, thank you", "Not now", "Maybe later", "Remind me later", "Skip for now")
CONSENT = re.compile(r"accept|agree|allow|activate|install|buy|pay|subscribe|sign[- ]?in|log[- ]?in|"
                     r"turn on|enable", re.I)
DIALOG_CLASS = "#32770"
WINDOW_WAIT_SECONDS = 6
APPEAR_WAIT_SECONDS = 2
TEXT_LIMIT = 500


def _root(handle: int):
    from pywinauto import Desktop
    return Desktop(backend="uia").window(handle=handle).wrapper_object()


def _find(handle: int):
    """The pop-up on ``handle``: its dialog, an overlay inside it, or the window itself when it is a dialog."""
    owned = focus.modal_popup(handle)
    if owned:
        return owned, _root(owned)
    root = _root(handle)
    inner = next((w for w in root.descendants(control_type="Window") if w.is_visible() and w.window_text()), None)
    inner = inner or next((w for w in root.descendants() if _is_web_dialog(w)), None)
    if inner is not None:
        return handle, inner
    return (handle, root) if root.class_name() == DIALOG_CLASS else (handle, None)


def _locate(handle: int) -> int:
    """``handle`` if it still shows a pop-up, else the window in front, else any window waiting on a dialog."""
    owners = (w["owner"] for w in desktop.list_windows() if "owner" in w)
    for candidate in (handle, desktop.target_window().get("handle", 0), *owners):
        try:
            if candidate and _find(candidate)[1] is not None:
                return candidate
        except Exception:  # that window has closed meanwhile
            continue
    return 0


def _is_web_dialog(item) -> bool:
    """A box that a web page or modern app marks as a dialog without making it a window."""
    try:
        kind = item.element_info.element.CurrentLocalizedControlType or ""
        return "dialog" in kind.casefold() and item.is_visible()
    except Exception:
        return False


def _seen_on_screen(handle: int):
    """A decline button that Windows does not expose: the one such phrase written in the window, or None."""
    image, origin = reading._capture(handle)
    lines = reading.recognise(reading._png(image))
    for name in SEEN_BUTTONS:
        places = reading.find_phrase(lines, name)
        if len(places) == 1:
            return name, origin[0] + places[0][0], origin[1] + places[0][1]
    return None


def _contents(popup) -> tuple[list[str], list[str]]:
    texts, buttons = [], []
    for item in popup.descendants():
        kind, name = item.element_info.control_type, (item.element_info.name or "").strip()
        if not name or not item.is_visible():
            continue
        if kind == "Text" and name not in texts:
            texts.append(name)
        elif kind in {"Button", "Hyperlink", "CheckBox"} and name not in buttons:
            buttons.append(name)
    return texts, buttons


def safe_button(buttons: list[str]) -> str | None:
    """The most private button on the screen that only declines or postpones."""
    shown = {b.casefold().replace("\u2019", "'"): b for b in buttons}
    return next((shown[s.casefold()] for s in SAFE_BUTTONS if s.casefold() in shown), None)


def describe(title: str, texts: list[str], buttons: list[str]) -> str:
    message = " ".join(texts)[:TEXT_LIMIT]
    said = f"A pop-up is showing: {title or 'untitled'}."
    if message:
        said += f" It says: {message}"
    if buttons:
        said += f" Buttons: {', '.join(buttons[:10])}."
    if any(CONSENT.search(b) for b in buttons):
        said += " Agreeing, allowing or signing in is your choice; I will not press those on my own."
    if safe_button(buttons):
        said += " Say 'close the popup' and I will decline it."
    return said


def _window_of(app: str) -> int:
    deadline = time.monotonic() + WINDOW_WAIT_SECONDS
    while True:
        found = next((w["handle"] for w in desktop.list_windows() if app.casefold() in w["title"].casefold()), 0)
        if found or time.monotonic() >= deadline:
            return found
        time.sleep(0.25)


def read_popup(handle: int = 0, app: str = ""):
    """Report the pop-up on a window, or on the window of a just-opened ``app`` if one appears."""
    handle = _window_of(app) if app else _locate(handle)
    deadline = time.monotonic() + (APPEAR_WAIT_SECONDS if app else 0)
    popup = None
    while handle:
        _, popup = _find(handle)
        if popup is not None or time.monotonic() >= deadline:
            break
        time.sleep(0.25)
    if popup is None:
        return {"popup": "", "say": "No pop-up is showing.", "verified": True}
    title = popup.window_text()
    texts, buttons = _contents(popup)
    return {"popup": title or "untitled", "handle": handle, "buttons": buttons, "say": describe(title, texts, buttons),
            "verified": True}


def close_popup(handle: int = 0):
    """Close the pop-up with the most private button that only declines or postpones."""
    wanted, handle = handle, _locate(handle)
    owner, popup = _find(handle) if handle else (0, None)
    if popup is None:
        front = wanted or desktop.target_window().get("handle", 0)
        if front and (seen := _seen_on_screen(front)):
            name, x, y = seen
            mouse.mouse("click", f"{x},{y}")
            return {"closed": name, "pressed": name, "say": f"I saw '{name}' on screen and clicked it.",
                    "verified": True}
        return {"closed": "", "say": "No pop-up is showing.", "verified": True}
    title = popup.window_text() or "untitled"
    _, buttons = _contents(popup)
    name = safe_button(buttons)
    if name is None:
        raise ValueError(f"'{title}' offers no way to decline ({', '.join(buttons[:8]) or 'no buttons'}); "
                         "please answer it yourself")
    button = next(b for b in popup.descendants() if (b.element_info.name or "").strip() == name and b.is_visible())
    try:
        button.invoke()
    except Exception:
        button.click_input()
    time.sleep(0.8)
    try:
        still = _find(owner)[1]
        gone = still is None or still.window_text() != popup.window_text()
    except Exception:  # the window went with its pop-up
        gone = True
    return {"closed": title, "pressed": name, "say": f"Closed '{title}' with {name}.", "verified": gone}
