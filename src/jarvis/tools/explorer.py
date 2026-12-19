"""Moving around File Explorer by voice: drives, folders, back, up and new folders.

Explorer's own automation is used, so nothing depends on where things are drawn. Only folders and ordinary
documents are opened, never programs or scripts, and a new folder never replaces anything.
"""
import os
import re
import time
from pathlib import Path

from . import desktop, mouse, screenmap
from .system import OPENABLE

THIS_PC = "::{20D04FE0-3AEA-1069-A2D8-08002B30309D}"
WINDOW_WAIT_SECONDS = 5
FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
GLIDE = True  # the mouse travels to what it presses, as a hand would; False presses nothing and uses Explorer's API
LIST_ITEMS = {"ListItem", "TreeItem"}
_last = {"handle": 0}  # the Explorer window last used, for when another window has come to the front


def _explorers() -> dict:
    import pythoncom
    from win32com.client import Dispatch
    pythoncom.CoInitialize()
    found = {}
    windows = Dispatch("Shell.Application").Windows()
    for index in range(windows.Count):
        window = windows.Item(index)
        if window is not None and str(window.FullName).lower().endswith("explorer.exe"):
            found[window.HWND] = window
    return found


def _press(handle: int, name: str, *, double: bool = False, kinds=None) -> bool:
    """Glide the mouse to the one control with this name and click it; False when it is not plainly there."""
    if not GLIDE or not handle:
        return False
    found = [c for c in screenmap.find(name, handle) if kinds is None or c.kind in kinds]
    if len(found) != 1:
        return False
    mouse.mouse("double" if double else "click", f"{found[0].x},{found[0].y}")
    return True


def _taskbar() -> int:
    import ctypes
    return ctypes.windll.user32.FindWindowW("Shell_TrayWnd", None)


def _open_explorer_window():
    """Click File Explorer on the taskbar when no Explorer window exists; True when a window then appeared."""
    if _explorers() or not _press(_taskbar(), "File Explorer"):
        return False
    deadline = time.monotonic() + WINDOW_WAIT_SECONDS
    while time.monotonic() < deadline:
        if windows := _explorers():
            _last["handle"] = next(iter(windows))
            desktop.window_action(_last["handle"], "focus")
            return True
        time.sleep(0.2)
    return False


class SelectionNeeded(ValueError):
    """The user needs to identify the intended item before continuing."""


def _current(required: bool = True):
    open_windows = _explorers()
    window = open_windows.get(desktop.target_window().get("handle", 0))
    if window is None and not required:
        window = open_windows.get(_last["handle"])
    if window is None and required:
        raise SelectionNeeded("Open File Explorer or a drive first")
    if window is not None:
        _last["handle"] = window.HWND
    return window


def _wait_location(handle, expected=None, previous=None):
    """Wait for the shell view to finish loading before resolving the next command."""
    from pywintypes import com_error
    deadline = time.monotonic() + WINDOW_WAIT_SECONDS
    while time.monotonic() < deadline:
        try:
            windows = _explorers()
            for key, view in windows.items():
                if (handle and key != handle) or view.Busy:
                    continue
                path = str(view.Document.Folder.Self.Path)
                if not path or (expected and Path(path) != Path(expected)):
                    continue
                if previous and Path(path) == Path(previous):
                    continue
                _last["handle"] = key
                desktop.window_action(key, "focus")
                return
        except (com_error, AttributeError):
            pass
        time.sleep(0.1)
    raise ValueError("Explorer did not confirm the folder change")


def _arrived(handle: int, location: str) -> bool:
    """Whether Explorer reached the place the mouse was sent to; False sends the caller to the API instead."""
    try:
        _wait_location(handle, expected=location)
        return True
    except ValueError:
        return False


def _show(location: str):
    """Show a folder in the Explorer window being used, or open one."""
    window = _current(required=False)
    if window is not None:
        window.Navigate2(location)
    else:
        os.startfile("shell:MyComputerFolder" if location == THIS_PC else location)
    _wait_location(window.HWND if window is not None else None, expected=location)


def open_place(place: str):
    """Open This PC, or a drive named by its letter."""
    _open_explorer_window()
    if place == "computer":
        window = _current(required=False)
        if not (window is not None and _press(window.HWND, "This PC", kinds=LIST_ITEMS)
                and _arrived(window.HWND, THIS_PC)):
            _show(THIS_PC)
        return {"say": "This PC is open.", "verified": True}
    letter = place.strip().upper().rstrip(":\\")
    if not re.fullmatch(r"[A-Z]", letter) or not Path(f"{letter}:\\").exists():
        raise ValueError(f"There is no {letter} drive on this computer")
    window = _current(required=False)
    if not (window is not None and _press(window.HWND, f"({letter}:)", double=True, kinds={"ListItem"})
            and _arrived(window.HWND, f"{letter}:\\")):
        _show(f"{letter}:\\")
    return {"say": f"The {letter} drive is open.", "verified": True}


def _matching(items, name: str):
    wanted = name.casefold()
    everything = [items.Item(n) for n in range(items.Count)]
    exact = [i for i in everything if i.Name.casefold() == wanted]
    close = exact or [i for i in everything if i.Name.casefold().startswith(wanted)]
    if len(close) != 1:
        raise ValueError(f"I find {len(close)} things called '{name}' here"
                         + (": " + ", ".join(i.Name for i in close[:6]) if close else ""))
    return close[0]


def open_item(name: str = ""):
    """Open the named or selected folder or document in the current Explorer window."""
    window = _current()
    if name:
        item = _matching(window.Document.Folder.Items(), name)
    else:
        selected = window.Document.SelectedItems()
        if selected.Count != 1:
            raise SelectionNeeded("Select one item, or say its name")
        item = selected.Item(0)
    label = item.Name
    if item.IsFolder:
        location = item.Path
        clicked = name and _press(window.HWND, label, double=True, kinds={"ListItem"})
        if not (clicked and _arrived(window.HWND, location)):
            window.Navigate2(location)
            _wait_location(window.HWND, expected=location)
    elif Path(item.Path).suffix.lower() in OPENABLE:
        os.startfile(item.Path)
    else:
        raise ValueError(f"I open folders and documents only; {item.Name} is neither")
    return {"say": f"Opened {label}.", "verified": True}


def _left(window, previous: str) -> bool:
    try:
        _wait_location(window.HWND, previous=previous)
        return True
    except ValueError:
        return False


def go_back():
    """Back in File Explorer, or the Back key in any other window."""
    window = _explorers().get(desktop.target_window().get("handle", 0))
    if window is not None:
        previous = str(window.Document.Folder.Self.Path)
        if not (_press(window.HWND, "Back", kinds={"Button"}) and _left(window, previous)):
            try:
                window.GoBack()
            except Exception as exc:
                raise ValueError("There is nothing to go back to") from exc
            _wait_location(window.HWND, previous=previous)
    else:
        import pyautogui
        pyautogui.hotkey("alt", "left")
    return {"say": "Back.", "verified": True}


def go_up():
    """Show the folder that holds the current one."""
    window = _current()
    path = str(window.Document.Folder.Self.Path)
    parent = Path(path).parent
    location = THIS_PC if str(parent) == path else str(parent)
    if not (_press(window.HWND, "Up to", kinds={"Button"}) and _arrived(window.HWND, location)):
        window.Navigate2(location)
        _wait_location(window.HWND, expected=location)
    return {"say": "Up one folder.", "verified": True}


def new_folder(name: str = "New folder"):
    """Create a folder where Explorer is showing; an existing one is never touched."""
    name = name.strip().strip("'\"") or "New folder"
    if FORBIDDEN.search(name) or name != name.rstrip(". "):  # Windows would silently drop a trailing dot
        raise ValueError("That is not a usable folder name")
    here = Path(str(_current().Document.Folder.Self.Path))
    if not here.is_dir():
        raise ValueError("Open a drive or folder first")
    target, number = here / name, 2
    while target.exists():
        target, number = here / f"{name} ({number})", number + 1
    target.mkdir()
    return {"say": f"Created {target.name}.", "verified": target.is_dir()}
