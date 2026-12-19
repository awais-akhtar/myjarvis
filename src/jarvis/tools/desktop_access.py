"""Identify Windows desktop switches that require direct user interaction."""
import ctypes
import os
from ctypes import wintypes


def _desktop_name(handle):
    value = ctypes.create_unicode_buffer(256)
    needed = wintypes.DWORD()
    user32 = ctypes.windll.user32
    user32.GetUserObjectInformationW.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD)]
    user32.GetUserObjectInformationW.restype = wintypes.BOOL
    if not user32.GetUserObjectInformationW(
            handle, 2, value, ctypes.sizeof(value), ctypes.byref(needed)):
        return ""
    return value.value


def interactive_desktop():
    """Return whether this process owns the currently visible input desktop."""
    if os.name != "nt":
        return False
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD
    user32.GetThreadDesktop.argtypes = [wintypes.DWORD]
    user32.GetThreadDesktop.restype = wintypes.HANDLE
    user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    user32.OpenInputDesktop.restype = wintypes.HANDLE
    user32.CloseDesktop.argtypes = [wintypes.HANDLE]
    user32.CloseDesktop.restype = wintypes.BOOL
    current = user32.GetThreadDesktop(kernel32.GetCurrentThreadId())
    visible = user32.OpenInputDesktop(0, False, 0x0001)
    if not current or not visible:
        return False
    try:
        current_name = _desktop_name(current)
        visible_name = _desktop_name(visible)
        return bool(current_name and visible_name and current_name.casefold() == visible_name.casefold())
    finally:
        user32.CloseDesktop(visible)


def require_interactive_desktop():
    if not interactive_desktop():
        raise RuntimeError(
            "Windows is showing a protected desktop or locked session. "
            "Complete or dismiss that screen manually, then retry.")
