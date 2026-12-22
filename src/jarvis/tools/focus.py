"""Reliable foreground activation under Windows' foreground-lock rules."""
import contextlib
import ctypes
import re
import time
from ctypes import wintypes

GW_ENABLEDPOPUP = 6
SW_MINIMIZE = 6
SW_RESTORE = 9
# Window states a user can ask for: the ShowWindow command and the query that confirms it.
SHOW_STATES = {"minimize": (SW_MINIMIZE, "IsIconic"), "maximize": (3, "IsZoomed"), "restore": (SW_RESTORE, "")}
ATTEMPTS = 3
SETTLE_SECONDS = 0.6


def match_window(name: str, windows: list, exact: bool = False) -> int | None:
    """The one window whose title ``name`` refers to, or None when there is none or it is ambiguous."""
    name = name.casefold()
    titled = [w for w in windows if w.get("title")]
    precise = [w for w in titled if w["title"].casefold() == name
               or re.search(rf"[-–—] {re.escape(name)}$", w["title"].casefold())]
    if len(precise) == 1:
        return precise[0]["handle"]
    if exact or precise:
        return None
    loose = [w for w in titled if name in w["title"].casefold()]
    return loose[0]["handle"] if len(loose) == 1 else None


def _user32():
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.BringWindowToTop.argtypes = [wintypes.HWND]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    return user32


def modal_popup(owner: int) -> int:
    """Handle of the titled, enabled dialog that ``owner`` is waiting on, or 0.

    UI Automation lists owned dialogs under their owner, so a top-level scan never sees them.
    """
    user32 = _user32()
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetWindow.restype = wintypes.HWND
    popup = user32.GetWindow(owner, GW_ENABLEDPOPUP) or 0
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    # Untitled popups are tooltips and promotional tips, which never block their owner.
    return popup if popup != owner and user32.GetWindowTextLengthW(popup) else 0


def in_state(handle: int, action: str) -> bool:
    """Read the current window state without activating or changing the window."""
    user32 = _user32()
    for name in ("IsIconic", "IsZoomed", "IsWindow", "IsWindowVisible"):
        getattr(user32, name).argtypes = [wintypes.HWND]
    if not user32.IsWindow(handle) or not user32.IsWindowVisible(handle):
        return False
    query = SHOW_STATES[action][1]
    return bool(getattr(user32, query)(handle)) if query else not (user32.IsIconic(handle) or user32.IsZoomed(handle))


def show(handle: int, action: str) -> bool:
    """Change a window state and wait briefly for Windows to confirm it."""
    user32 = _user32()
    was_minimized = bool(user32.IsIconic(handle))
    user32.ShowWindow(handle, SHOW_STATES[action][0])
    # SW_RESTORE returns a minimized, previously maximized window to maximized first.
    if action == "restore" and was_minimized and in_state(handle, "maximize"):
        user32.ShowWindow(handle, SW_RESTORE)
    deadline = time.monotonic() + SETTLE_SECONDS
    while not in_state(handle, action) and time.monotonic() < deadline:
        time.sleep(0.05)
    return in_state(handle, action)


def foreground_handle() -> int:
    return _user32().GetForegroundWindow() or 0


def _wait_for(handle: int, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if foreground_handle() == handle:
            return True
        time.sleep(0.05)
    return foreground_handle() == handle


def _attach_and_raise(user32, handle: int) -> None:
    """Share input state with the current foreground thread, which permits the switch."""
    current = ctypes.windll.kernel32.GetCurrentThreadId()
    foreground = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
    attached = bool(foreground) and foreground != current and user32.AttachThreadInput(current, foreground, True)
    try:
        user32.SetForegroundWindow(handle)
        user32.BringWindowToTop(handle)
    finally:
        if attached:
            user32.AttachThreadInput(current, foreground, False)


def _minimize_restore(user32, handle: int) -> None:
    """Last resort: re-showing a window makes Windows treat it as newly activated."""
    user32.ShowWindow(handle, SW_MINIMIZE)
    time.sleep(0.15)
    user32.ShowWindow(handle, SW_RESTORE)
    user32.SetForegroundWindow(handle)


def bring_to_front(handle: int) -> None:
    """Make ``handle`` the foreground window, restoring it first if minimized.

    A window that is blocked by its own modal dialog cannot be activated, so the dialog is raised instead.
    Raises RuntimeError when Windows still refuses after several strategies.
    """
    from pywinauto import Desktop
    user32 = _user32()
    handle = modal_popup(handle) or handle
    if user32.IsIconic(handle):
        user32.ShowWindow(handle, SW_RESTORE)
    for _ in range(ATTEMPTS):
        if foreground_handle() == handle:
            return
        # pywinauto raises several unrelated types; any failure falls through to the next strategy.
        with contextlib.suppress(Exception):
            Desktop(backend="uia").window(handle=handle).set_focus()
        if _wait_for(handle, SETTLE_SECONDS):
            return
        _attach_and_raise(user32, handle)
        if _wait_for(handle, SETTLE_SECONDS):
            return
        _minimize_restore(user32, handle)
        if _wait_for(handle, SETTLE_SECONDS):
            return
    raise RuntimeError("The requested window did not become active.")
