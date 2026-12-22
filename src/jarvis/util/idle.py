"""How long the person has been away from the keyboard and the mouse."""
import ctypes
from ctypes import wintypes

TICK_WRAP = 0xFFFFFFFF  # Windows' millisecond tick count wraps around every 49 days


class _LastInput(ctypes.Structure):
    _fields_ = [("size", wintypes.UINT), ("time", wintypes.DWORD)]


def idle_seconds() -> float:
    """Seconds since the last key or mouse input; infinite when Windows will not say, so nothing waits forever."""
    info = _LastInput(ctypes.sizeof(_LastInput), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return float("inf")
    return ((ctypes.windll.kernel32.GetTickCount() - info.time) & TICK_WRAP) / 1000
