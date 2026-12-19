"""Helpers shared by the live desktop checks."""
import os
import subprocess
from pathlib import Path

from jarvis.tools import desktop
from jarvis.util.waiting import wait_until

wait_for = wait_until


def new_window(previous, title_part):
    """Return the first window absent from ``previous`` whose title contains ``title_part``."""
    return next((w for w in desktop.list_windows()
                 if w["handle"] not in previous and title_part.casefold() in w["title"].casefold()), None)


def close_owned(owned):
    """Close only windows this check opened, newest first."""
    for handle, title in reversed(owned):
        current = next((w for w in desktop.list_windows() if w["handle"] == handle), None)
        if current and title.casefold() in current["title"].casefold():
            result = desktop.window_action(handle, "close")
            if not result.get("verified"):
                print(f"WARNING test window remained open: {title}", flush=True)


def forget_notepad_session(since):
    """Delete the Notepad session files written after ``since`` (a time.time() value).

    Notepad reopens the tabs of its last session. A tab for a file this check has already deleted would show a
    "file not found" box that swallows the next check's keystrokes, so each check removes only what it created.
    """
    root = Path(os.environ["LOCALAPPDATA"]) / "Packages" / "Microsoft.WindowsNotepad_8wekyb3d8bbwe" / "LocalState"
    for folder in ("TabState", "WindowState"):
        for item in (root / folder).glob("*"):
            if item.is_file() and item.stat().st_mtime >= since:
                item.unlink(missing_ok=True)


def stop_processes_using(path):
    """Stop processes whose command line names ``path``, a directory unique to this check."""
    script = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*' + $env:TARGET + '*' } "
              "| ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")
    subprocess.run(["powershell.exe", "-NoProfile", "-Command", script], check=False,
                   env={**os.environ, "TARGET": str(path)}, capture_output=True, timeout=60)
