"""Spoken file jobs over Downloads, Desktop, Documents and Pictures only.

Nothing is overwritten and none of the user's files is deleted. Symlinks and junctions are never followed, and
files that are only in the cloud are never opened, so nothing is downloaded. Long jobs have a time limit.
"""
import contextlib
import ctypes
import hashlib
import json
import os
import shutil
import stat
import time
import zipfile
import zlib
from datetime import datetime
from pathlib import Path, PurePosixPath
from uuid import UUID

from .base import Tool

ROOT_NAMES = ("downloads", "desktop", "documents", "pictures")
# Windows known-folder ids, so a Desktop or Documents moved into OneDrive is still found.
KNOWN_FOLDERS = {
    "downloads": "374de290-123f-4565-9164-39c4925e467b", "desktop": "b4bfcc3a-db2c-424c-b029-7fe99a87c641",
    "documents": "fdd39ad0-238f-46af-adb4-6c85480369c7", "pictures": "33e28130-4e1e-4676-835a-98395c3bc3bb",
}
BACKUPS = "Jarvis Backups"
# Hidden housekeeping files, then files whose content is only online (offline, recall on open, recall on access).
HIDDEN_OR_SYSTEM = 0x2 | 0x4
CLOUD_ONLY = 0x1000 | 0x40000 | 0x400000
DEVICE_NAMES = {"con", "prn", "aux", "nul", "conin$", "conout$",
                *(f"{p}{n}" for p in ("com", "lpt") for n in "123456789")}
CATEGORIES = {
    "Documents": "pdf doc docx odt rtf txt md xls xlsx ods csv ppt pptx odp epub",
    "Pictures": "jpg jpeg png gif bmp webp heic tif tiff svg",
    "Videos": "mp4 mkv avi mov wmv webm",
    "Music": "mp3 wav flac aac m4a ogg",
    "Archives": "zip 7z rar tar gz",
    "Installers": "msi exe msix",
}
TYPE_OF = {f".{ext}": folder for folder, names in CATEGORIES.items() for ext in names.split()}
ZIP_LIMIT = 4 * 1024**3
UNZIP_LIMIT = 2 * 1024**3
UNZIP_ENTRIES = 10_000
CHUNK = 1024 * 1024


class OutOfTime(Exception):
    pass


def _known_folder(name: str) -> Path:
    fallback = Path.home() / name.title()
    if os.name != "nt":
        return fallback
    guid = (ctypes.c_byte * 16).from_buffer_copy(UUID(KNOWN_FOLDERS[name]).bytes_le)
    found = ctypes.c_wchar_p()
    try:
        if ctypes.windll.shell32.SHGetKnownFolderPath(guid, 0, None, ctypes.byref(found)):
            return fallback
        return Path(found.value)
    finally:
        ctypes.windll.ole32.CoTaskMemFree(found)


def _result(say: str, verified: bool = True) -> dict:
    return {"say": say, "verified": verified}


def _size(amount: float) -> str:
    for unit in ("bytes", "KB", "MB"):
        if amount < 1024:
            return f"{amount:.0f} {unit}"
        amount /= 1024
    return f"{amount:.1f} GB"


def _count(number: int, word: str) -> str:
    return f"{number} {word}{'' if number == 1 else 's'}"


def _is_link(path) -> bool:
    """Inspect the link itself, including Windows junctions on Python 3.11."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", None) == stat.IO_REPARSE_TAG_MOUNT_POINT


def _attributes(info) -> int:
    return getattr(info, "st_file_attributes", 0)


def _free_name(folder: Path, stem: str, suffix: str = "") -> Path:
    """A name in folder that nothing uses yet."""
    path = folder / f"{stem}{suffix}"
    number = 2
    while os.path.lexists(path):
        path = folder / f"{stem} ({number}){suffix}"
        number += 1
    return path


def _bad_part(part: str) -> bool:
    return (part in ("", ".", "..") or part != part.rstrip(". ") or any(c in '<>:"|?*' or ord(c) < 32 for c in part)
            or part.split(".")[0].strip().lower() in DEVICE_NAMES)


class FileSkills:
    """Eight file skills. Every method answers with {'say': ..., 'verified': ...}."""

    #: tools that change something and so belong to the agent's action set
    ACTIONS = {"zip_files", "unzip_file", "organise_desktop", "undo_organise_desktop", "backup_folder"}
    scan_seconds = 20.0
    write_seconds = 300.0

    def __init__(self, data_dir, roots=None):
        self.data_dir = Path(data_dir)
        if roots is None:
            roots = {name: _known_folder(name) for name in ROOT_NAMES}
        self.roots = {name.lower(): Path(path) for name, path in roots.items()}
        self._plan = None  # the Desktop preview the user has heard and may confirm

    # ---- shared helpers

    def _folder(self, name: str) -> Path:
        """A named folder, or a folder inside one: 'downloads', 'documents/reports' or just 'reports'."""
        parts = [p for p in name.strip().strip("'\"").replace("\\", "/").split("/") if p]
        if not parts or any(_bad_part(p) for p in parts):
            raise ValueError("I only work in your Downloads, Desktop, Documents and Pictures folders.")
        if parts[0].lower() in self.roots:
            found = [self.roots[parts[0].lower()]]
            rest = parts[1:]
        else:
            found = [root / parts[0] for root in self.roots.values() if (root / parts[0]).is_dir()]
            rest = parts[1:]
            if len(found) > 1:
                raise ValueError(f"There is more than one folder called {parts[0]}. Say which place it is in.")
            if found and _is_link(found[0]):
                raise ValueError(f"{parts[0]} is a link to somewhere else, so I left it alone.")
        path = found[0] if found else None
        for part in rest:
            path = path / part if path else None
            if path and _is_link(path):
                raise ValueError(f"{part} is a link to somewhere else, so I left it alone.")
        if path is None or not path.is_dir():
            raise ValueError(f"I can't find a folder called {name} in your named folders.")
        return path

    def _places(self, folder: str) -> list[Path]:
        if folder:
            return [self._folder(folder)]
        return [path for path in self.roots.values() if path.is_dir()]

    def _walk(self, top: Path, deadline: float, skip=()):
        """Yield (path, stat) for ordinary files under top. Links, junctions and hidden items are left out."""
        stack = [top]
        while stack:
            current = stack.pop()
            try:
                with os.scandir(current) as entries:
                    for entry in entries:
                        if time.monotonic() > deadline:
                            raise OutOfTime
                        try:
                            if _is_link(entry.path):
                                continue
                            info = entry.stat(follow_symlinks=False)
                            if _attributes(info) & HIDDEN_OR_SYSTEM or entry.name.lower() == "desktop.ini":
                                continue
                            if entry.is_dir(follow_symlinks=False):
                                if entry.name not in skip:
                                    stack.append(Path(entry.path))
                            elif entry.is_file(follow_symlinks=False):
                                yield Path(entry.path), info
                        except OSError:
                            continue
            except OSError:
                continue

    def _scan(self, folder: str):
        """All files in the asked places, and whether the time limit cut the search short."""
        deadline = time.monotonic() + self.scan_seconds
        files = {}  # keyed by path, in case one named folder sits inside another
        try:
            for top in self._places(folder):
                files.update(self._walk(top, deadline))
        except OutOfTime:
            return files, True
        return files, False

    def _show(self, path: Path) -> str:
        for name, root in self.roots.items():
            if path.is_relative_to(root):
                return "/".join((name.title(), *path.relative_to(root).parts))
        return path.name

    @staticmethod
    def _partial(cut: bool) -> str:
        return " I ran out of time, so this covers only part of the files." if cut else ""

    # ---- reports

    def find_large_files(self, folder: str = "", min_mb: int = 100):
        try:
            files, cut = self._scan(folder)
        except ValueError as error:
            return _result(str(error), False)
        least = max(min_mb, 1)
        large = sorted(((i.st_size, p) for p, i in files.items() if i.st_size >= least * CHUNK), reverse=True)
        if not large:
            return _result(f"I found no files over {least} MB.{self._partial(cut)}")
        listed = "; ".join(f"{self._show(p)}, {_size(s)}" for s, p in large[:5])
        return _result(f"{_count(len(large), 'file')} over {least} MB. The biggest: {listed}.{self._partial(cut)}")

    def find_duplicate_files(self, folder: str = ""):
        """Same size first, then the same SHA-256. Only reports; nothing is changed."""
        deadline = time.monotonic() + self.scan_seconds
        try:
            places = self._places(folder)
        except ValueError as error:
            return _result(str(error), False)
        sizes, groups, seen, cut, skipped = {}, {}, set(), False, 0
        try:
            for top in places:
                for path, info in self._walk(top, deadline, skip=(BACKUPS,)):
                    if path not in seen and info.st_size:
                        seen.add(path)
                        if _attributes(info) & CLOUD_ONLY:
                            skipped += 1
                        else:
                            sizes.setdefault(info.st_size, []).append(path)
            for size in sorted(sizes, reverse=True):
                if len(sizes[size]) < 2:
                    continue
                for path in sizes[size]:
                    digest = hashlib.sha256()
                    try:
                        with path.open("rb") as handle:
                            while block := handle.read(CHUNK):
                                if time.monotonic() > deadline:
                                    raise OutOfTime
                                digest.update(block)
                    except OSError:
                        skipped += 1
                        continue
                    groups.setdefault((size, digest.digest()), []).append(path)
        except OutOfTime:
            cut = True
        same = sorted(((size * (len(p) - 1), p) for (size, _), p in groups.items() if len(p) > 1), reverse=True)
        note = self._partial(cut) + (f" I could not check {_count(skipped, 'file')}." if skipped else "")
        if not same:
            return _result(f"I found no duplicate files.{note}")
        listed = "; ".join(" and ".join(self._show(p) for p in sorted(paths)[:3]) for _, paths in same[:3])
        return _result(f"{_count(len(same), 'set')} of identical files, with {_size(sum(w for w, _ in same))} in "
                       f"extra copies. The largest: {listed}. I did not change anything.{note}")

    def recent_files(self, folder: str = "", days: int = 7):
        try:
            files, cut = self._scan(folder)
        except ValueError as error:
            return _result(str(error), False)
        days = min(max(days, 1), 3650)
        since = time.time() - days * 86400
        recent = sorted(((i.st_mtime, p) for p, i in files.items() if i.st_mtime >= since), reverse=True)
        period = "day" if days == 1 else f"{days} days"
        if not recent:
            return _result(f"Nothing changed in the last {period}.{self._partial(cut)}")
        listed = "; ".join(f"{self._show(p)}, {datetime.fromtimestamp(t):%d %B %H:%M}" for t, p in recent[:8])
        return _result(f"{_count(len(recent), 'file')} changed in the last {period}. Newest first: {listed}."
                       f"{self._partial(cut)}")

    def folder_sizes(self, folder: str = ""):
        deadline = time.monotonic() + self.scan_seconds
        try:
            if folder:
                top = self._folder(folder)
                parts = {p.name: p for p in top.iterdir() if p.is_dir() and not _is_link(p)}
            else:
                parts = {name.title(): p for name, p in self.roots.items() if p.is_dir()}
        except (ValueError, OSError) as error:
            return _result(str(error), False)
        totals, cut = {}, False
        try:
            for name, path in parts.items():
                totals[name] = 0
                for _, info in self._walk(path, deadline):
                    totals[name] += info.st_size
            if folder:
                totals["loose files"] = sum(p.stat().st_size for p in top.iterdir()
                                            if p.is_file() and not _is_link(p))
        except OutOfTime:
            cut = True
        except OSError as error:
            return _result(f"I could not read that folder: {error.strerror}.", False)
        listed = "; ".join(f"{n}, {_size(s)}" for n, s in sorted(totals.items(), key=lambda t: -t[1])[:8])
        where = self._show(top) if folder else "your folders"
        return _result(f"Sizes in {where}: {listed or 'nothing there'}. Total {_size(sum(totals.values()))}."
                       f"{self._partial(cut)}")

    # ---- zip, unzip and backup

    def _write_zip(self, target: Path, items, base: Path):
        """Write a new archive (never over an existing one). Returns (files written, files skipped)."""
        deadline = time.monotonic() + self.write_seconds
        written = skipped = total = 0
        created = False
        try:
            with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED, strict_timestamps=False) as archive:
                created = True
                for path, info in items:
                    if path == target:
                        continue
                    if _attributes(info) & CLOUD_ONLY:
                        skipped += 1
                        continue
                    total += info.st_size
                    if total > ZIP_LIMIT:
                        raise ValueError(f"That is more than {_size(ZIP_LIMIT)}, which is too big to zip here.")
                    try:
                        source = path.open("rb")
                    except OSError:
                        skipped += 1
                        continue
                    with source:
                        entry = zipfile.ZipInfo.from_file(path, path.relative_to(base).as_posix(),
                                                          strict_timestamps=False)
                        entry.compress_type = zipfile.ZIP_DEFLATED
                        with archive.open(entry, "w", force_zip64=True) as out:
                            while block := source.read(CHUNK):
                                if time.monotonic() > deadline:
                                    raise OutOfTime
                                out.write(block)
                    written += 1
            if not written:
                raise ValueError("There were no files I could put in an archive.")
        except BaseException:
            if created:
                target.unlink(missing_ok=True)  # only the archive this call made
            raise
        return written, skipped

    def _archive(self, target: Path, items, base: Path):
        try:
            written, skipped = self._write_zip(target, items, base)
            with zipfile.ZipFile(target) as archive:
                good = len(archive.namelist()) == written
        except OutOfTime:
            return _result("That was taking too long, so I stopped and left no half-made archive.", False)
        except (ValueError, OSError, zipfile.BadZipFile) as error:
            return _result(f"I could not make the archive. {error}", False)
        note = f" I left out {_count(skipped, 'file')} that are online only or in use." if skipped else ""
        return _result(f"Zipped {_count(written, 'file')} into {self._show(target)}.{note}", good and not skipped)

    def zip_files(self, folder: str = "downloads", newest: int = 0):
        """Zip a whole folder, or only its newest N files (not those in subfolders)."""
        try:
            source = self._folder(folder or "downloads")
            is_root = source in self.roots.values()
            if newest > 0:
                items = []
                for path in source.iterdir():
                    if _is_link(path) or not path.is_file():
                        continue
                    info = path.stat()
                    if not _attributes(info) & (HIDDEN_OR_SYSTEM | CLOUD_ONLY) and path.name.lower() != "desktop.ini":
                        items.append((path, info))
                items = sorted(items, key=lambda t: t[1].st_mtime, reverse=True)[:newest]
                if not items:
                    return _result(f"There are no files in {self._show(source)}.", False)
                target = _free_name(source, f"{source.name} newest {len(items)} {datetime.now():%Y-%m-%d}", ".zip")
            else:
                items = self._walk(source, time.monotonic() + self.write_seconds, skip=(BACKUPS,))
                target = _free_name(source if is_root else source.parent,
                                    f"{source.name} {datetime.now():%Y-%m-%d}", ".zip")
        except (ValueError, OSError) as error:
            return _result(str(error), False)
        return self._archive(target, items, source)

    def backup_folder(self, folder: str):
        try:
            source = self._folder(folder)
            documents = self.roots.get("documents")
            if not documents or not documents.is_dir():
                raise ValueError("I can't find your Documents folder.")
            store = documents / BACKUPS
            if _is_link(store):
                raise ValueError(f"{BACKUPS} is a link to somewhere else, so I did not write there.")
            if source == store or source.is_relative_to(store):
                raise ValueError("That is already a backup.")
            store.mkdir(exist_ok=True)
            target = _free_name(store, f"{source.name} {datetime.now():%Y-%m-%d}", ".zip")
        except (ValueError, OSError) as error:
            return _result(str(error), False)
        items = self._walk(source, time.monotonic() + self.write_seconds, skip=(BACKUPS,))
        return self._archive(target, items, source)

    def _find_zip(self, name: str, folder: str) -> Path:
        places = [self._folder(folder)] if folder else [p for p in self.roots.values() if p.is_dir()]
        wanted = name.strip().strip("'\"").lower().removesuffix(".zip")
        if wanted in ("", "latest", "newest", "last"):
            if not folder and "downloads" in self.roots:
                places = [self._folder("downloads")]
            wanted = ""
        found = [p for top in places for p in top.iterdir()
                 if p.suffix.lower() == ".zip" and p.is_file() and not _is_link(p)
                 and (not wanted or p.stem.lower() == wanted)]
        if not found:
            raise ValueError(f"I can't find a zip file{f' called {wanted}' if wanted else ''} there.")
        if wanted and len(found) > 1:
            raise ValueError(f"There is more than one zip called {wanted}. Say which folder it is in.")
        return max(found, key=lambda p: p.stat().st_mtime)

    @staticmethod
    def _checked_entries(archive: zipfile.ZipFile, packed: int):
        """Refuse the whole archive if any entry could escape the new folder or swell out of proportion."""
        entries = archive.infolist()
        if len(entries) > UNZIP_ENTRIES:
            raise ValueError("That archive has too many files, so I did not unzip it.")
        total = 0
        for entry in entries:
            name = entry.orig_filename.replace("\\", "/")
            parts = name.rstrip("/").split("/")
            if PurePosixPath(name).is_absolute() or any(_bad_part(p) for p in parts):
                raise ValueError("That archive has an unsafe file name, so I did not unzip it.")
            if stat.S_ISLNK(entry.external_attr >> 16):
                raise ValueError("That archive contains a link, so I did not unzip it.")
            if entry.flag_bits & 0x1:
                raise ValueError("That archive is password protected.")
            total += entry.file_size
        if total > UNZIP_LIMIT or (total > 100 * CHUNK and total > 100 * max(packed, 1)):
            raise ValueError("That archive expands far too much, so I did not unzip it.")
        return entries, total

    def unzip_file(self, name: str = "latest", folder: str = ""):
        deadline = time.monotonic() + self.write_seconds
        destination = None
        try:
            source = self._find_zip(name, folder)
            with zipfile.ZipFile(source) as archive:
                entries, total = self._checked_entries(archive, source.stat().st_size)
                if total > shutil.disk_usage(source.parent).free:
                    raise ValueError("There is not enough free space to unzip that.")
                target = _free_name(source.parent, source.stem.rstrip(". ") or "unzipped")
                target.mkdir()
                destination = target
                written = 0
                for entry in entries:
                    path = destination.joinpath(*entry.filename.rstrip("/").split("/"))
                    if entry.is_dir():
                        path.mkdir(parents=True, exist_ok=True)
                        continue
                    path.parent.mkdir(parents=True, exist_ok=True)
                    size = 0
                    with archive.open(entry) as packed, path.open("xb") as out:
                        while block := packed.read(CHUNK):
                            size += len(block)
                            if size > entry.file_size:
                                raise ValueError("A file in the archive is bigger than it claims.")
                            if time.monotonic() > deadline:
                                raise OutOfTime
                            out.write(block)
                    written += 1
        except BaseException as error:
            if destination:
                shutil.rmtree(destination, ignore_errors=True)  # only the folder this call made
            if isinstance(error, OutOfTime):
                return _result("Unzipping was taking too long, so I stopped and removed the partial copy.", False)
            if not isinstance(error, (ValueError, OSError, zipfile.BadZipFile, NotImplementedError, EOFError,
                                      RuntimeError, zlib.error)):
                raise
            return _result(f"I could not unzip that. {error}", False)
        return _result(f"Unzipped {_count(written, 'file')} from {source.name} into {self._show(destination)}.")

    # ---- Desktop

    @property
    def _record(self) -> Path:
        return self.data_dir / "desktop_organise_undo.json"

    def _history(self) -> list:
        try:
            history = json.loads(self._record.read_text("utf-8"))
        except FileNotFoundError:
            return []
        if not isinstance(history, list):
            raise ValueError("The undo record is damaged.")
        return history

    def _save(self, history: list):
        self.data_dir.mkdir(parents=True, exist_ok=True)
        fresh = self._record.with_suffix(".new")
        fresh.write_text(json.dumps(history), "utf-8")
        fresh.replace(self._record)

    def _desktop_plan(self, desktop: Path) -> list:
        """(file name, folder) for each loose file of a known type. Shortcuts and unknown types stay."""
        moves = []
        for path in sorted(desktop.iterdir()):
            category = TYPE_OF.get(path.suffix.lower())
            if not category or _is_link(path) or not path.is_file():
                continue
            if _attributes(path.stat()) & HIDDEN_OR_SYSTEM:
                continue
            folder = desktop / category
            if _is_link(folder) or (folder.exists() and not folder.is_dir()) or os.path.lexists(folder / path.name):
                continue
            moves.append((path.name, category))
        return moves

    def organise_desktop(self, confirm: bool = False):
        """Preview first; with confirm, move only what the preview listed."""
        try:
            desktop = self._folder("desktop")
            if not confirm or self._plan is None:
                self._plan = self._desktop_plan(desktop)
                if not self._plan:
                    return _result("There is nothing on your Desktop that I would move.")
                counts = {}
                for _, category in self._plan:
                    counts[category] = counts.get(category, 0) + 1
                listed = ", ".join(f"{n} to {c}" for c, n in sorted(counts.items()))
                return _result(f"I would move {_count(len(self._plan), 'file')}: {listed}. Shortcuts stay put. "
                               "Nothing has moved yet. Say 'yes, organise my desktop' to do it.")
            current = set(self._desktop_plan(desktop))
            moves = [move for move in self._plan if move in current]
            self._plan = None
            if not moves:
                return _result("Those files are no longer there, so I moved nothing.", False)
            history = self._history()
            made = sorted({c for _, c in moves if not (desktop / c).exists()})
            history.append({"moves": moves, "made": made})
            self._save(history)  # before moving, so an interrupted job can still be undone
        except (ValueError, OSError) as error:
            return _result(str(error), False)
        moved = 0
        for name, category in moves:
            try:
                (desktop / category).mkdir(exist_ok=True)
                target = desktop / category / name
                if not os.path.lexists(target):
                    os.rename(desktop / name, target)  # on Windows this fails rather than overwrite
                    moved += 1
            except OSError:
                continue
        left = len(moves) - moved
        note = f" I could not move {_count(left, 'file')}." if left else ""
        return _result(f"Moved {_count(moved, 'file')} into folders on your Desktop.{note} "
                       "Say 'undo the desktop organise' to put them back.", not left)

    def undo_organise_desktop(self):
        try:
            desktop = self._folder("desktop")
            history = self._history()
            if not history:
                return _result("There is no Desktop organise to undo.", False)
            last = history[-1]
            back, left = 0, []
            for name, category in last["moves"]:
                if category not in CATEGORIES or _bad_part(name) or "/" in name or "\\" in name:
                    continue
                source, target = desktop / category / name, desktop / name
                if _is_link(desktop / category) or not os.path.lexists(source):
                    continue
                try:
                    if os.path.lexists(target):
                        raise FileExistsError(name)
                    os.rename(source, target)
                    back += 1
                except OSError:
                    left.append([name, category])
            for category in last["made"]:
                if category in CATEGORIES:
                    with contextlib.suppress(OSError):
                        (desktop / category).rmdir()  # only succeeds when empty
            history.pop()
            if left:
                history.append({"moves": left, "made": last["made"]})
            self._save(history)
        except (ValueError, OSError, KeyError, TypeError) as error:
            return _result(f"I could not undo that. {error}", False)
        note = (f" {_count(len(left), 'file')} stayed in the folders because that name is taken or the file is "
                "in use." if left else "")
        return _result(f"Put {_count(back, 'file')} back on your Desktop.{note}", not left)

    def tools(self) -> dict:
        s, i, b = "string", "integer", "boolean"
        return {
            "find_large_files": Tool("List the biggest files in Downloads, Desktop, Documents and Pictures, or in "
                                     "one folder.", self.find_large_files, {"folder": s, "min_mb": i}),
            "find_duplicate_files": Tool("Report identical files. Changes nothing.", self.find_duplicate_files,
                                         {"folder": s}),
            "recent_files": Tool("Files changed in the last days.", self.recent_files, {"folder": s, "days": i}),
            "folder_sizes": Tool("Report how much space folders take.", self.folder_sizes, {"folder": s}),
            "zip_files": Tool("Zip a folder, or only its newest files, into a new archive.", self.zip_files,
                              {"folder": s, "newest": i}, (), True),
            "unzip_file": Tool("Unzip an archive (name, or latest) into a new folder.", self.unzip_file,
                               {"name": s, "folder": s}, (), True),
            "organise_desktop": Tool("Sort loose Desktop files into folders by type. Without confirm it only "
                                     "previews.", self.organise_desktop, {"confirm": b}, (),
                                     lambda args: args.get("confirm") is True),
            "undo_organise_desktop": Tool("Put back the files of the last Desktop organise.",
                                          self.undo_organise_desktop, {}, (), True),
            "backup_folder": Tool("Back up a folder to a dated zip in Documents/Jarvis Backups.",
                                  self.backup_folder, {"folder": s}, ("folder",), True),
        }
