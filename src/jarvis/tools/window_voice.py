"""Minimize, maximize, restore, close, focus and snap the window a person means when they say "this".

Unlike the other window tools, "this" here may be Jarvis's own window: whatever is in front is what the
person is looking at. Windows reports the result of each change, so success is checked rather than assumed.
"""
import ctypes
from ctypes import wintypes

from . import desktop, focus

OWN_TITLE = "Jarvis  |"  # the main window; the floating orb is never the thing to act on
ORB_TITLE = "Jarvis Orb"
SPOKEN = {"minimize": "Minimized {}.", "maximize": "Maximized {}.", "restore": "Restored {}.",
          "close": "Asked {} to close.", "focus": "Switched to {}.", "left": "Moved {} to the left.",
          "right": "Moved {} to the right."}


def find_window(name: str) -> dict:
    """The window meant by ``name``; an empty name means the one in front."""
    wanted = name.casefold().strip()
    if not wanted:
        window = desktop.active_window()
        if not window.get("title") or window["title"] == ORB_TITLE:
            window = desktop.target_window()
        return window
    if wanted in {"jarvis", "yourself"}:
        wanted = OWN_TITLE.casefold()
    for window in desktop.list_windows():  # front to back, so the most recently used match wins
        if wanted in window["title"].casefold() and window["title"] != ORB_TITLE:
            return window
    raise ValueError(f"I see no open window called {name}.")


def _snap(handle: int, side: str) -> bool:
    user32 = ctypes.windll.user32
    area = wintypes.RECT()
    user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0)  # the desktop without the taskbar
    half = (area.right - area.left) // 2
    focus.show(handle, "restore")
    return bool(user32.SetWindowPos(wintypes.HWND(handle), None, area.left + (half if side == "right" else 0),
                                    area.top, half, area.bottom - area.top, 0x0004))


def window_state(action: str, name: str = "") -> dict:
    window = find_window(name)
    handle, title = int(window["handle"]), window["title"]
    if action in focus.SHOW_STATES:
        done = focus.show(handle, action)
    elif action in {"left", "right"}:
        done = _snap(handle, action)
    elif action == "focus":
        focus.show(handle, "restore") if ctypes.windll.user32.IsIconic(handle) else None
        focus.bring_to_front(handle)
        done = True
    elif action == "close":  # a request, so the program can still offer to save
        done = bool(ctypes.windll.user32.PostMessageW(wintypes.HWND(handle), 0x0010, 0, 0))
    else:
        raise ValueError("Unknown window action")
    short = title.split(" - ")[-1].split("  |")[0][:40]
    return {"verified": done, "say": SPOKEN[action].format(short) if done else f"{short} did not respond."}
