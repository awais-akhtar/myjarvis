"""Remembering where windows sit, and the quick window moves: show desktop, switch window."""
import json
import re
from pathlib import Path

from . import desktop

MAX_LAYOUTS, MAX_WINDOWS = 20, 30
NAME = re.compile(r"[A-Za-z0-9 _-]{1,40}")


class Layouts:
    def __init__(self, data_dir):
        self._path = Path(data_dir) / "layouts.json"

    def _read(self) -> dict:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def save(self, name: str):
        """Remember the title, position and size of every ordinary window now open."""
        import win32con
        import win32gui
        name = name.strip().lower()
        if not NAME.fullmatch(name):
            raise ValueError("Give the layout a short name of letters and numbers")
        windows = []
        for window in desktop.list_windows()[:MAX_WINDOWS]:
            handle = window["handle"]
            left, top, right, bottom = win32gui.GetWindowRect(handle)
            state = win32gui.GetWindowPlacement(handle)[1]
            if right - left > 100 and bottom - top > 60 and window["title"]:
                windows.append({"title": window["title"], "x": left, "y": top, "w": right - left, "h": bottom - top,
                                "maximized": state == win32con.SW_SHOWMAXIMIZED,
                                "minimized": state == win32con.SW_SHOWMINIMIZED})
        data = self._read()
        if name not in data and len(data) >= MAX_LAYOUTS:
            raise ValueError(f"I keep {MAX_LAYOUTS} layouts; delete one first")
        data[name] = windows
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(data, indent=1), encoding="utf-8")
        return {"say": f"Saved layout '{name}' with {len(windows)} windows.", "verified": bool(windows)}

    def restore(self, name: str):
        """Put each remembered window back where it was; a window that is not open is skipped, never started."""
        import win32con
        import win32gui
        saved = self._read().get(name.strip().lower())
        if saved is None:
            raise ValueError(f"I have no layout called '{name}'. I have: " + (", ".join(self._read()) or "none"))
        open_now = desktop.list_windows()
        moved, missing = 0, []
        for entry in saved:
            matches = [w for w in open_now if w["title"] == entry["title"]]
            if len(matches) != 1:  # a title that is gone or shared is not guessed at
                missing.append(entry["title"][:30])
                continue
            handle = matches[0]["handle"]
            if entry.get("minimized"):
                win32gui.ShowWindow(handle, win32con.SW_MINIMIZE)
            elif entry.get("maximized"):
                win32gui.ShowWindow(handle, win32con.SW_SHOWMAXIMIZED)
            else:
                win32gui.ShowWindow(handle, win32con.SW_RESTORE)
                win32gui.MoveWindow(handle, entry["x"], entry["y"], entry["w"], entry["h"], True)
            moved += 1
        say = f"Restored {moved} of {len(saved)} windows."
        if missing:
            say += " Not found: " + ", ".join(missing[:4]) + "."
        return {"say": say, "verified": moved > 0}

    def names(self):
        names = sorted(self._read())
        return {"names": names, "say": "Layouts: " + ", ".join(names) + "." if names else "No layouts saved.",
                "verified": True}


def show_desktop():
    """Minimise everything (Win+D); saying it again brings the windows back."""
    import pyautogui
    pyautogui.hotkey("win", "d")
    return {"say": "Desktop shown.", "verified": True}


def switch_window(direction: str = "next"):
    """Move to the next or previous window with Alt+Tab."""
    import pyautogui
    if direction not in {"next", "previous"}:
        raise ValueError("Say next or previous")
    pyautogui.hotkey("alt", "shift", "tab") if direction == "previous" else pyautogui.hotkey("alt", "tab")
    return {"say": f"Switched to the {direction} window.", "verified": True}
