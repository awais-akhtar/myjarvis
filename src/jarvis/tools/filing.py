"""File jobs on what File Explorer shows: rename, move to the Recycle Bin, copy a path, open the newest download.

Nothing is overwritten and nothing is deleted for good: "delete" sends to the Recycle Bin, where it can be restored.
"""
import ctypes
import os
import time
from pathlib import Path

from . import explorer
from .system import OPENABLE, _powershell

FORBIDDEN = explorer.FORBIDDEN
RECENT_SECONDS = 120  # a file changed this recently may still be downloading
PARTIAL = {".crdownload", ".part", ".tmp", ".download"}


def _selected() -> Path:
    window = explorer._current()
    items = window.Document.SelectedItems()
    if items.Count != 1:
        raise explorer.SelectionNeeded("Select exactly one file or folder first")
    path = Path(str(items.Item(0).Path))
    if not path.exists() or len(path.parts) <= 2:
        raise ValueError("That item cannot be changed")
    return path


def rename_selected(new_name: str):
    """Rename the selected item in Explorer, keeping its extension unless a new one is given."""
    path = _selected()
    new_name = new_name.strip().strip("'\"")
    if not new_name or FORBIDDEN.search(new_name) or new_name != new_name.rstrip(". "):
        raise ValueError("That is not a usable name")
    if path.is_file() and not Path(new_name).suffix:
        new_name += path.suffix
    target = path.with_name(new_name)
    if target.exists():
        raise ValueError(f"{new_name} already exists here; nothing was changed")
    path.rename(target)
    return {"say": f"Renamed {path.name} to {target.name}.", "verified": target.exists() and not path.exists()}


def _has_recycle_bin(path: Path) -> bool:
    """Only fixed drives have one; on USB sticks and network shares Windows would delete for good."""
    return ctypes.windll.kernel32.GetDriveTypeW(path.anchor) == 3


def recycle_selected():
    """Send the selected item to the Recycle Bin, from where it can be restored."""
    path = _selected()
    if not _has_recycle_bin(path):
        raise ValueError(f"{path.name} is on a drive with no Recycle Bin, so deleting it would be permanent; "
                         "I left it alone")
    _powershell("Add-Type -AssemblyName Microsoft.VisualBasic;"
                "$p=$env:JARVIS_TEXT;"
                "if (Test-Path -LiteralPath $p -PathType Container) {"
                "[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory($p,'OnlyErrorDialogs','SendToRecycleBin')}"
                " else {[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile($p,'OnlyErrorDialogs',"
                "'SendToRecycleBin')}", str(path))
    return {"say": f"Moved {path.name} to the Recycle Bin. You can restore it from there.",
            "verified": not path.exists()}


def copy_path():
    """Put the full path of the selected item on the clipboard."""
    path = _selected()
    _powershell("Set-Clipboard -Value $env:JARVIS_TEXT", str(path))
    return {"say": f"Copied the path of {path.name}.", "verified": True}


def newest_download():
    """The most recent finished download, or an error naming why there is none."""
    folder = Path.home() / "Downloads"
    now = time.time()
    files = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() not in PARTIAL] if folder.is_dir() else []
    files = [p for p in files if now - p.stat().st_mtime > RECENT_SECONDS or p.suffix.lower() in OPENABLE]
    if not files:
        raise ValueError("I find no finished download")
    return max(files, key=lambda p: p.stat().st_mtime)


def open_latest_download():
    """Open the newest download if it is an ordinary document or picture; a program is only revealed."""
    path = newest_download()
    if path.suffix.lower() in OPENABLE:
        os.startfile(path)
        return {"say": f"Opened {path.name}.", "verified": True}
    _powershell("Start-Process explorer.exe -ArgumentList ('/select,\"' + $env:JARVIS_TEXT + '\"')", str(path))
    return {"say": f"{path.name} is a program or other file type, so I showed it instead of running it.",
            "verified": True}


def empty_recycle_bin():
    """Empty the Recycle Bin for good. Always asks first."""
    _powershell("Clear-RecycleBin -Force -ErrorAction Stop")
    return {"say": "The Recycle Bin is empty.", "verified": True}


