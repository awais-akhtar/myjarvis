"""Filesystem helpers shared by tools."""
from __future__ import annotations

import os
import stat
from pathlib import Path

PARTIAL = frozenset({".crdownload", ".part", ".tmp", ".download", ".partial", ".opdownload"})


def is_link(path: str | os.PathLike[str]) -> bool:
    """Whether ``path`` is a symbolic link, junction or other reparse point leading elsewhere.

    ``Path.is_symlink`` is False for a Windows junction, and ``os.walk`` enters one,
    so a tree walk that must stay inside a folder checks entries with this instead.
    """
    try:
        details = os.lstat(path)
    except OSError:
        return False
    # Name-surrogate tags only: cloud-storage placeholders are ordinary files.
    return stat.S_ISLNK(details.st_mode) or bool(getattr(details, "st_reparse_tag", 0) & 0x20000000)


def prune_files(
    directory: str | os.PathLike[str],
    pattern: str = "*",
    *,
    keep: int = 200,
    max_total_bytes: int | None = None,
) -> int:
    """Delete the oldest files in *directory* matching *pattern* beyond a cap.

    Keeps at most the *keep* newest files (by modification time) and, when
    *max_total_bytes* is given, drops further old files until the total fits;
    the newest file always survives. Links and folders are never touched.
    Returns the number of files deleted.
    """
    entries: list[tuple[float, int, Path]] = []
    for path in Path(directory).glob(pattern):
        try:
            if is_link(path) or not path.is_file():
                continue
            details = path.stat()
        except OSError:
            continue
        entries.append((details.st_mtime, details.st_size, path))
    entries.sort(key=lambda item: (item[0], item[2].name), reverse=True)
    total = 0
    deleted = 0
    for index, (_, size, path) in enumerate(entries):
        # Count only files that remain. A removed old file cannot keep the
        # running total over budget and cause every later file to be removed.
        over_count = index >= max(1, int(keep))
        over_bytes = max_total_bytes is not None and total + size > max_total_bytes and index > 0
        if over_count or over_bytes:
            try:
                path.unlink()
                deleted += 1
            except OSError:
                total += size
        else:
            total += size
    return deleted
