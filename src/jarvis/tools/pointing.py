"""Using the mouse on what can be seen: words on screen, or numbered labels laid over the window's controls."""
import subprocess
import sys
import time

from . import desktop, explorer, mouse, reading, screenmap

ACTIONS = ("click", "double", "right", "move")
ORDINALS = {"first": 0, "second": 1, "third": 2, "fourth": 3, "fifth": 4, "last": -1}
SCROLL_NOTCHES, MAX_SCROLLS, SETTLE_SECONDS = 5, 15, 0.6
MAX_LABELS, LABEL_SECONDS = 60, 20
CLICKABLE = {"Button", "CheckBox", "ComboBox", "Edit", "Hyperlink", "ListItem", "MenuItem", "RadioButton",
             "TabItem", "TreeItem", "SplitButton"}
_numbered: list[tuple[int, int, str]] = []  # what "show numbers" last labelled
_label_window = 0
_label_deadline = 0.0


def _places(text: str, handle: int) -> list[tuple[int, int]]:
    """Screen positions of every place the words are written in the window in front."""
    handle = reading._target(handle)
    if seen := screenmap.find(text, handle):  # exact names from the accessibility tree, no picture needed
        return [(e.x, e.y) for e in seen]
    image, (left, top) = reading._capture(handle)  # nothing in the tree: read the window as a picture
    return [(left + x, top + y) for x, y in reading.find_phrase(reading.recognise(reading._png(image)), text)]


def _one(text: str, handle: int, which: str = "") -> tuple[int, int]:
    """The place meant: the only one, or the one named by ``which``. Jarvis never guesses between several."""
    places = _places(text, handle)
    if which:
        index = ORDINALS.get(which)
        if index is None or not places or index >= len(places):
            raise ValueError(f"There is no {which} '{text}' on screen; I see {len(places)}")
        return places[index]
    if len(places) != 1:
        hint = "; say first, second or last" if places else ""
        raise ValueError(f"I see '{text}' {len(places)} times{hint}")
    return places[0]


def point_at(text: str, action: str = "click", which: str = "", handle: int = 0):
    """Move the mouse to words on screen and click, double-click, right-click or just hover."""
    if action not in ACTIONS:
        raise ValueError("Actions are click, double, right and move")
    handle = reading._target(handle)
    x, y = _one(text, handle, which)
    if desktop.active_window()["handle"] != handle:
        raise ValueError("The window changed. Please name the target again.")
    mouse.mouse(action, f"{x},{y}")
    done = {"click": "Clicked", "double": "Double-clicked", "right": "Right-clicked", "move": "Pointing at"}[action]
    return {"x": x, "y": y, "say": f"{done} '{text}'.", "verified": True}


def drag_text(source: str, target: str, handle: int = 0):
    """Drag what is written in one place onto what is written in another."""
    start, end = _one(source, handle), _one(target, handle)
    mouse.mouse("drag", f"{start[0]},{start[1]}", f"{end[0]},{end[1]}")
    return {"say": f"Dragged '{source}' to '{target}'.", "verified": True}


def scroll_until(text: str, direction: str = "down", handle: int = 0, *, stop=None):
    """Turn the wheel until the words appear, stopping when the page stops moving."""
    if direction not in {"up", "down"}:
        raise ValueError("Scroll up or down")
    handle = reading._target(handle)
    previous, unchanged = None, 0
    for turns in range(MAX_SCROLLS + 1):
        if stop:
            stop.check()
        image, _ = reading._capture(handle)
        words = reading.recognise(reading._png(image))
        if reading.find_phrase(words, text):
            return {"turns": turns, "say": f"'{text}' is on screen now.", "verified": True}
        seen = [w["text"] for line in words for w in line]
        unchanged = unchanged + 1 if seen == previous else 0
        if unchanged == 2:  # twice the same means the end, not merely a slow repaint
            break
        previous = seen
        if turns == MAX_SCROLLS:
            break
        scroll(direction, SCROLL_NOTCHES, handle, stop=stop)
        time.sleep(SETTLE_SECONDS)
    raise ValueError(f"I scrolled {direction} and did not find '{text}'")


def _controls(handle: int) -> list[tuple[int, int, str]]:
    """What can be pressed or opened, in reading order, from the accessibility tree."""
    return [(e.x, e.y, e.name or e.kind) for e in screenmap.clickable(handle)
            if not (e.kind == "Button" and e.y < screenmap.box(handle)[1] + 32)][:MAX_LABELS]  # not the title bar


def show_numbers(handle: int = 0):
    """Label everything clickable in the window with a number that can then be spoken."""
    handle = handle or desktop.target_window().get("handle", 0)
    found = _controls(handle) if handle else []
    if not found:
        raise ValueError("I found nothing clickable to number there")
    label(found, handle)
    return {"count": len(found), "say": f"Numbered {len(found)} things. Say 'click number' and the number.",
            "verified": True}


def label(found: list[tuple[int, int, str]], handle: int):
    """Draw 1, 2, 3 over the given (x, y, name) spots and remember them, so a number chooses one."""
    global _label_window, _label_deadline
    _numbered[:] = found[:MAX_LABELS]
    spots = [f"{x},{y}" for x, y, _ in _numbered]
    _label_window = handle
    _label_deadline = time.monotonic() + LABEL_SECONDS
    entry = ["--labels"] if getattr(sys, "frozen", False) else ["-m", "jarvis.tools.labels"]
    subprocess.Popen([sys.executable, *entry, str(LABEL_SECONDS), *spots],
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def click_number(number: int, action: str = "click"):
    """Act on one of the numbered labels."""
    if not 1 <= number <= len(_numbered):
        raise ValueError("Say 'show numbers' first, then one of those numbers")
    if action not in ACTIONS:
        raise ValueError("Actions are click, double, right and move")
    x, y, name = _numbered[number - 1]
    if (time.monotonic() >= _label_deadline or desktop.target_window()["handle"] != _label_window
            or (x, y, name) not in _controls(_label_window)
            or desktop.active_window()["handle"] != _label_window):
        _numbered.clear()
        raise ValueError("The window or its controls changed. Say show numbers again.")
    _numbered.clear()
    mouse.mouse(action, f"{x},{y}")
    return {"say": f"{action.capitalize()} on {name}.", "verified": True}


WHEEL, HORIZONTAL_WHEEL, NOTCH = 0x0800, 0x1000, 120
SYSTEM_KEYS = {"start": ("win",), "task view": ("win", "tab")}


def scroll(direction: str, notches: int = 4, handle: int = 0, *, stop=None):
    """Turn the wheel over the middle of the window in front."""
    import ctypes
    if direction not in {"up", "down", "left", "right"}:
        raise ValueError("Scroll up, down, left or right")
    handle = reading._target(handle)
    image, (left, top) = reading._capture(handle)
    if stop:
        stop.check()
    mouse.mouse("move", f"{left + image.width // 2},{top + image.height // 2}")  # the pointer travels there visibly
    flag = WHEEL if direction in {"up", "down"} else HORIZONTAL_WHEEL
    amount = NOTCH if direction in {"up", "right"} else -NOTCH
    for _ in range(min(max(notches, 1), 30)):
        if stop:
            stop.check()
        ctypes.windll.user32.mouse_event(flag, 0, 0, ctypes.c_long(amount), 0)
        time.sleep(0.03)  # one notch at a time, as a hand turns it
    return {"say": f"Scrolled {direction}.", "verified": True}


def system_key(key: str):
    """Open the Start menu or task view."""
    import pyautogui
    if key not in SYSTEM_KEYS:
        raise ValueError("I can press start or task view")
    if not (key == "start" and explorer._press(explorer._taskbar(), "Start", kinds={"Button"})):
        pyautogui.hotkey(*SYSTEM_KEYS[key])
    return {"say": "Start menu." if key == "start" else "Task view.", "verified": True}
