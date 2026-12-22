"""Browser tabs and window pinning: "close the last three tabs", "close the other tabs", "keep this on top".

Tabs are read from the browser's own tab strip, so the count is checked after every closing instead of trusted.
Closing the others is done tab by tab from the right with a middle click, and stops the moment a tab does not go.
"""
import ctypes
import time
from ctypes import wintypes
from typing import NamedTuple

from . import desktop
from .base import Tool
from .steering import is_browser

TAB_STRIP_PIXELS = 130
MAX_TABS = 40
SETTLE_SECONDS = 0.35
HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x1, 0x2, 0x10
GWL_EXSTYLE, WS_EX_TOPMOST = -20, 0x8
ACTIONS = {"close_tabs", "window_pin"}


class Tab(NamedTuple):
    name: str
    x: int
    y: int
    selected: bool


def read_tabs(handle: int) -> list[Tab]:
    """The tabs of a browser window, left to right, from its accessibility tree."""
    from pywinauto import Desktop
    window = Desktop(backend="uia").window(handle=handle)
    top = window.rectangle().top
    found = []
    for tab in window.descendants(control_type="TabItem"):
        box = tab.rectangle()
        if box.top - top > TAB_STRIP_PIXELS or box.height() > 70 or box.width() < 20:
            continue  # tabs inside the page itself are not the browser's
        try:
            selected = bool(tab.is_selected())
        except Exception:
            selected = False
        found.append(Tab(tab.window_text(), (box.left + box.right) // 2, (box.top + box.bottom) // 2, selected))
    return sorted(found, key=lambda t: t.x)


def middle_click(x: int, y: int):
    import pyautogui
    pyautogui.middleClick(x, y)


def press(key: str):
    import pyautogui
    pyautogui.hotkey(*key.split("+"))


class TabControl:
    def __init__(self, target=desktop.target_window, tabs=read_tabs, middle=middle_click, key=press,
                 sleep=time.sleep):
        self._target, self._tabs, self._middle, self._key, self._sleep = target, tabs, middle, key, sleep

    def _browser(self) -> int:
        window = self._target()
        if not is_browser(window["title"]):
            raise ValueError("That only works in a browser window.")
        return int(window["handle"])

    def close_tabs(self, which: str = "last", count: int = 1):
        handle = self._browser()
        which = which.lower().strip()
        before = self._tabs(handle)
        if len(before) < 2:
            return _say("There is only one tab, so I left it.", False)
        if which == "others":
            return self._close_others(handle, before)
        if which not in {"last", "first"}:
            return _say("Say the last or first tabs, or the other tabs.", False)
        count = min(max(int(count or 1), 1), len(before) - 1)  # never the only tab left
        for _ in range(count):
            self._key("ctrl+9" if which == "last" else "ctrl+1")
            self._key("ctrl+w")
            self._sleep(SETTLE_SECONDS)
        after = self._tabs(handle)
        closed = len(before) - len(after)
        return {**_say(f"Closed {closed} tab{'s' if closed != 1 else ''}.", closed == count), "closed": closed}

    def _close_others(self, handle: int, tabs: list[Tab]):
        if not any(t.selected for t in tabs):
            return _say("I cannot tell which tab is the open one, so I closed nothing.", False)
        closed = 0
        for _ in range(MAX_TABS):
            others = [t for t in tabs if not t.selected]
            if not others:
                break
            if self._target()["handle"] != handle:
                return _say(f"The window changed. I closed {closed}.", False)
            self._middle(others[-1].x, others[-1].y)
            self._sleep(SETTLE_SECONDS)
            now = self._tabs(handle)
            if len(now) >= len(tabs):
                return _say(f"A tab did not close, so I stopped after {closed}.", False)
            tabs, closed = now, closed + 1
        return {**_say(f"Closed {closed} other tab{'s' if closed != 1 else ''}.", True), "closed": closed}

    def window_pin(self, on: bool = True):
        handle = int(self._target()["handle"])
        return {**self._pin(handle, on), "handle": handle, "on": bool(on)}

    @staticmethod
    def _pin(handle: int, on: bool):
        user32 = ctypes.windll.user32
        user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                        ctypes.c_int, wintypes.UINT]
        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.SetWindowPos(handle, HWND_TOPMOST if on else HWND_NOTOPMOST, 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        pinned = bool(user32.GetWindowLongW(handle, GWL_EXSTYLE) & WS_EX_TOPMOST)
        return _say("Pinned on top." if on else "No longer pinned.", pinned == bool(on))

    def undo_close(self, args, result):
        """Reopening the tabs just closed, newest first. Windows gives no answer, so it is never called confirmed."""
        closed = int(result.get("closed", 0)) if isinstance(result, dict) else 0
        if not closed:
            return None

        def reopen():
            for _ in range(closed):
                self._key("ctrl+shift+t")
                self._sleep(SETTLE_SECONDS)
            return False
        return (f"{closed} closed tab{'s' if closed != 1 else ''}", reopen)

    def undo_pin(self, args, result):
        if not (isinstance(result, dict) and result.get("verified")):
            return None
        handle, on = result["handle"], result["on"]
        return ("the pin on top" if on else "the unpin", lambda: self._pin(handle, not on)["verified"])

    def tools(self):
        s, i, b = "string", "integer", "boolean"
        return {"close_tabs": Tool("Close the last or first few tabs, or all the other tabs, of the browser in front.",
                                   self.close_tabs, {"which": s, "count": i}, approval=True),
                "window_pin": Tool("Keep the window in front above all others, or stop doing so.", self.window_pin,
                                   {"on": b})}


def _say(text: str, verified: bool = True) -> dict:
    return {"say": text, "verified": verified}
