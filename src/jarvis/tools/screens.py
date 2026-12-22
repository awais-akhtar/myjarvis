"""Monitors: list them, move a window to another one, and place two windows side by side."""
import ctypes
from ctypes import wintypes

from . import desktop, focus

SW_RESTORE, SW_MAXIMIZE = 9, 3
NO_ACTIVATE_NO_ZORDER = 0x0010 | 0x0004
DESTINATIONS = ("next", "other", "previous", "left", "right", "main", "first", "second", "third")


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)]


def _user32():
    user32 = ctypes.windll.user32
    user32.MonitorFromWindow.restype = wintypes.HANDLE
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, wintypes.UINT]
    user32.IsZoomed.argtypes = [wintypes.HWND]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    return user32


def monitors() -> list[dict]:
    """Every connected monitor from left to right, with its usable area (the screen without the taskbar)."""
    user32 = _user32()
    found = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HANDLE, wintypes.HDC, ctypes.POINTER(wintypes.RECT),
                                       wintypes.LPARAM)

    def record(monitor, _dc, _rect, _data):
        info = _MonitorInfo(cbSize=ctypes.sizeof(_MonitorInfo))
        if user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            work = info.rcWork
            found.append({"handle": monitor, "left": work.left, "top": work.top, "width": work.right - work.left,
                          "height": work.bottom - work.top, "primary": bool(info.dwFlags & 1)})
        return True

    user32.EnumDisplayMonitors(None, None, callback_type(record), 0)
    return sorted(found, key=lambda m: (m["left"], m["top"]))


def screens():
    """How many monitors are connected and how large each one is."""
    found = monitors()
    sizes = ", ".join(f"{m['width']} by {m['height']}{' (main)' if m['primary'] else ''}" for m in found)
    count = f"{len(found)} screen{'s' if len(found) != 1 else ''}"
    return {"count": len(found), "say": f"{count} connected: {sizes}.", "verified": bool(found)}


def pick(found: list[dict], current: int, destination: str) -> int:
    """Index of the monitor that ``destination`` means for a window now on monitor ``current``."""
    if destination not in DESTINATIONS:
        raise ValueError("Say the next, previous, left, right, main, first, second or third screen")
    if len(found) < 2:
        raise ValueError("Only one screen is connected")
    if destination in {"next", "other"}:
        return (current + 1) % len(found)
    if destination == "previous":
        return (current - 1) % len(found)
    if destination == "main":
        return next(i for i, m in enumerate(found) if m["primary"])
    if destination in {"left", "right"}:
        return max(0, current - 1) if destination == "left" else min(len(found) - 1, current + 1)
    index = ("first", "second", "third").index(destination)
    if index >= len(found):
        raise ValueError(f"There is no {destination} screen")
    return index


def _place(handle: int, left: int, top: int, width: int, height: int):
    if not _user32().SetWindowPos(handle, None, left, top, width, height, NO_ACTIVATE_NO_ZORDER):
        raise RuntimeError("Windows did not allow that window to be moved")


def reachable(handle: int) -> bool:
    """Check that the user can reach a portion of the title bar on a connected display."""
    import win32gui

    if not win32gui.IsWindowVisible(handle) or win32gui.IsIconic(handle):
        return False
    left, top, right, bottom = win32gui.GetWindowRect(handle)
    for monitor in monitors():
        x, y = monitor["left"], monitor["top"]
        width = min(right, x + monitor["width"]) - max(left, x)
        height = min(bottom, top + 40, y + monitor["height"]) - max(top, y)
        if width >= 80 and height >= 16:
            return True
    return False


def move_window_to_screen(handle: int, screen: str):
    """Move a window to another monitor, keeping it maximized if it was."""
    user32 = _user32()
    found = monitors()
    nearest = user32.MonitorFromWindow(handle, 2)
    current = next((i for i, m in enumerate(found) if m["handle"] == nearest), 0)
    target = found[current] if screen == "center" else found[pick(found, current, screen)]
    maximized = bool(user32.IsZoomed(handle))
    user32.ShowWindow(handle, SW_RESTORE)
    rect = wintypes.RECT()
    if not user32.GetWindowRect(handle, ctypes.byref(rect)):
        raise RuntimeError("The window is no longer available")
    width = min(rect.right - rect.left, target["width"])
    height = min(rect.bottom - rect.top, target["height"])
    _place(handle, target["left"] + (target["width"] - width) // 2, target["top"] + (target["height"] - height) // 2,
           width, height)
    if maximized:
        user32.ShowWindow(handle, SW_MAXIMIZE)
    moved = user32.MonitorFromWindow(handle, 2) == target["handle"] and reachable(handle)
    return {"moved": screen, "verified": moved,
            "say": "Moved the window." if moved else "The window did not move to that screen."}


def side_by_side(first: int, second: int):
    """Put two windows in the left and right halves of the first one's monitor."""
    user32 = _user32()
    if first == second:
        raise ValueError("Name two different windows")
    found = monitors()
    nearest = user32.MonitorFromWindow(first, 2)
    area = next((m for m in found if m["handle"] == nearest), found[0])
    half = area["width"] // 2
    for index, handle in enumerate((first, second)):
        user32.ShowWindow(handle, SW_RESTORE)
        _place(handle, area["left"] + index * half, area["top"], half, area["height"])
    focus.bring_to_front(second)
    focus.bring_to_front(first)
    rects = [wintypes.RECT(), wintypes.RECT()]
    for handle, rect in zip((first, second), rects, strict=True):
        user32.GetWindowRect(handle, ctypes.byref(rect))
    placed = rects[0].left < rects[1].left
    return {"arranged": [first, second], "verified": placed,
            "say": "Placed them side by side." if placed else "The windows did not move side by side."}


def arrange_apps(first: str, second: str):
    """Put the windows of two named apps side by side."""
    windows = desktop.list_windows()
    handles = []
    for name in (first, second):
        handle = focus.match_window(name.strip(), windows)
        if handle is None:
            raise ValueError(f"I need exactly one open window for {name}")
        handles.append(handle)
    return side_by_side(*handles)
