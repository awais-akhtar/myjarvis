"""Local inference sizing derived from the host's CPU count and memory."""
from __future__ import annotations

import ctypes
import os

_DEFAULT_MEMORY_GB = 8.0
# Upper memory bound in GB for each context-window size, smallest machine first.
_CONTEXT_BY_MEMORY = ((4, 1024), (6, 1536), (8, 2048), (12, 3072))
_LARGE_CONTEXT = 4096
_MAX_THREADS = 12


def total_memory_gb() -> float:
    """Installed physical memory, or a conservative default when it cannot be read."""
    if os.name == "nt":
        return _windows_memory_gb()
    try:
        pages, page_size = os.sysconf("SC_PHYS_PAGES"), os.sysconf("SC_PAGE_SIZE")
    except (ValueError, OSError, AttributeError):
        return _DEFAULT_MEMORY_GB
    return round(pages * page_size / 1024**3, 2)


def _windows_memory_gb() -> float:
    class MemoryStatus(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    status = MemoryStatus()
    status.dwLength = ctypes.sizeof(status)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return round(status.ullTotalPhys / 1024**3, 2)
    return _DEFAULT_MEMORY_GB


def cpu_threads() -> int:
    """Worker threads for CPU inference; ``JARVIS_CPU_THREADS`` overrides the default."""
    cpus = os.cpu_count() or 1
    try:
        requested = int(os.environ.get("JARVIS_CPU_THREADS", ""))
    except ValueError:
        requested = min(_MAX_THREADS, max(1, cpus // 2))
    return max(1, min(cpus, requested))


def batch_size() -> int:
    """Prompt batch size; small machines use a smaller batch to stay responsive."""
    return 128 if total_memory_gb() <= 8 else 256


def context_tokens() -> int:
    """Context window that the installed memory can sustain."""
    memory = total_memory_gb()
    return next((tokens for limit, tokens in _CONTEXT_BY_MEMORY if memory <= limit), _LARGE_CONTEXT)
