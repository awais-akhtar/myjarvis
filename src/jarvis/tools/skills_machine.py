"""Read-only facts about this computer and its files: processor, memory, graphics, printers, updates, tasks, folders.

Nothing here changes anything. Files named like keys, certificates or secrets are never previewed, and environment
variables that look like secrets are reported as set but not read out.
"""

from __future__ import annotations

import contextlib
import csv
import math
import os
import platform
import re
import subprocess
import time
from collections import Counter
from pathlib import Path

import psutil

from ..util.files import is_link
from . import child_process
from .base import Tool
from .clipboard_history import looks_secret
from .daily_common import fmt, no, plural, reply, shorten, whole

S = "string"
NOISE = {"__pycache__", ".git", "node_modules", ".venv", "$RECYCLE.BIN", "System Volume Information"}
# A name counts as secret when one of these stands alone in it, between dots, dashes, spaces or the ends:
# "api_keys.txt" and "prod.env" yes, "secretary.docx" and "notes.environment" no.
_PRIVATE_WORDS = (
    r"\.?env|id_rsa|id_dsa|id_ecdsa|id_ed25519|pem|key|keys|pfx|p12|kdbx|ppk|keystore|jks|secrets?|credentials?|"
    r"passwords?|passwd|shadow|tokens?|api[-_ ]?keys?|apikeys?|auth|logins?|login[-_ ]data|private|wallet|"
    r"\.?npmrc|\.?pypirc|\.?netrc|cookies|key4|kubeconfig|ntuser|appsettings|tfstate|terraform|mnemonic|"
    r"bank[-_ ]?details|recovery[-_ ]?codes?|2fa|seed[-_ ]?phrase|[a-z]*_history"
)
PRIVATE_FILE = re.compile(rf"(?<![a-z0-9])(?:{_PRIVATE_WORDS})(?![a-z0-9])", re.I)
# whole names that are secret on their own
PRIVATE_FILE_EXACT = re.compile(r"web\.config|appsettings(?:\.[\w-]+)?\.json|terraform\.tfstate(?:\.backup)?|"
                                r"ntuser\.dat|login data|key4\.db", re.I)
PRIVATE_VAR = re.compile(
    r"key|token|secret|pass|pwd|credential|auth|private|cookie|session|bearer|jwt|dsn|salt|signature|connection|"
    r"(?<![a-z0-9])(?:url|uri|pat|conn)(?![a-z])|(?:url|uri)$",
    re.I,
)
# folders whose whole contents are credentials
PRIVATE_FOLDERS = {".ssh", ".aws", ".gnupg", ".docker", ".kube", ".azure"}
PASSWORD_IN_ADDRESS = re.compile(r"://[^/\s]*:[^@/\s]*@")
PREVIEW_BYTES, TREE_LIMIT, CSV_ROWS, SHOWN = 200_000, 40, 200_000, 8
COUNT_LIMIT, FOLDER_LIMIT = 50_000, 20_000
COUNT_SECONDS = 2.0


def _is_private_file(target: Path) -> bool:
    """True for a file that is named like keys, passwords or logins, also when a link hides the real name."""
    names = {target.name}
    with contextlib.suppress(OSError, RuntimeError, ValueError):  # a name that cannot be resolved is only checked as is
        names.add(target.resolve().name)
    folders = {part.lower() for part in target.parts[:-1]}
    if folders & PRIVATE_FOLDERS:
        return True
    return any(PRIVATE_FILE.search(name) or PRIVATE_FILE_EXACT.search(name) for name in names)


def _size(count: float) -> str:
    for unit in ("bytes", "KB", "MB", "GB", "TB"):
        if count < 1024 or unit == "TB":
            return f"{fmt(count, 1)} {unit}"
        count /= 1024
    return ""


class MachineSkills:
    ACTIONS: set[str] = set()

    def __init__(self, shell=None):
        self._shell = shell or child_process.powershell

    def _lines(self, script: str) -> list[str]:
        try:
            output = self._shell(script)
        except (OSError, subprocess.SubprocessError):  # no PowerShell, or it took too long: same as nothing found
            return []
        return [x.strip() for x in str(output or "").splitlines() if x.strip()]

    def cpu_info(self):
        usage = psutil.cpu_percent(interval=0.4)
        freq = psutil.cpu_freq()
        name = platform.processor() or platform.machine()
        return reply(
            f"{name}: {psutil.cpu_count(logical=False) or '?'} cores, {psutil.cpu_count()} threads"
            + (f", running at {fmt(freq.current / 1000, 1)} GHz" if freq else "")
            + f", {usage:.0f} percent busy now."
        )

    def memory_info(self):
        m, s = psutil.virtual_memory(), psutil.swap_memory()
        return reply(
            f"Memory: {_size(m.total)} total, {_size(m.available)} free, {m.percent:.0f} percent used. "
            f"Page file: {_size(s.used)} of {_size(s.total)} used."
        )

    def gpu_info(self):
        rows = self._lines(
            "(Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name + '|' + $_.DriverVersion }) "
            "-join [Environment]::NewLine"
        )
        if not rows:
            return no("I could not read the graphics card.")
        return reply("Graphics: " + "; ".join(f"{r.split('|')[0]} (driver {r.split('|')[-1]})" for r in rows) + ".")

    def list_printers(self, diagnostic: bool = False):
        if diagnostic:
            rows = self._lines(
                "$ErrorActionPreference='Stop'; "
                "$p=Get-CimInstance Win32_Printer | Where-Object Default | Select-Object -First 1; "
                "if (!$p) { 'missing' } else { "
                "$jobs=@(Get-CimInstance Win32_PrintJob | Where-Object { $_.Name.StartsWith($p.Name+',') }); "
                "'{0}|{1}|{2}' -f $p.WorkOffline, $p.PrinterStatus, $jobs.Count }")
            if not rows or rows[0] == "missing":
                return reply("Windows did not identify a default printer.", False)
            offline, status, queued = rows[0].split("|")
            unavailable = offline.casefold() == "true" or status == "7"
            return {**reply(f"Windows reports {queued} queued jobs. Default printer offline: {unavailable}."),
                    "offline": unavailable, "queued": int(queued)}
        rows = self._lines("Get-CimInstance Win32_Printer | ForEach-Object { $_.Name + '|' + $_.Default }")
        if not rows:
            return reply("No printers are installed.")
        return reply(
            f"{plural(len(rows), 'printer')}: "
            + ", ".join(r.split("|")[0] + (" (default)" if r.endswith("|True") else "") for r in rows[:SHOWN])
            + "."
        )

    def windows_updates(self):
        rows = self._lines(
            "Get-HotFix | Sort-Object InstalledOn -Descending | Select-Object -First 5 | "
            "ForEach-Object { $_.HotFixID + '|' + $_.InstalledOn.ToString('d MMM yyyy') }"
        )
        if not rows:
            return no("I could not read the update history.")
        return reply("Latest updates: " + "; ".join(f"{r.split('|')[0]} on {r.split('|')[-1]}" for r in rows) + ".")

    def scheduled_tasks(self):
        rows = self._lines(
            "Get-ScheduledTask | Where-Object { $_.TaskPath -notlike '\\Microsoft*' -and $_.State -ne 'Disabled' }"
            " | Select-Object -ExpandProperty TaskName"
        )
        if not rows:
            return reply("No scheduled tasks from outside Windows are active.")
        return reply(
            f"{plural(len(rows), 'scheduled task')} from other programs: "
            + ", ".join(rows[:SHOWN])
            + (f", and {len(rows) - SHOWN} more" if len(rows) > SHOWN else "")
            + "."
        )

    def usb_devices(self):
        rows = list(
            dict.fromkeys(
                self._lines("Get-PnpDevice -Class USB -Status OK | Select-Object -ExpandProperty FriendlyName")
            )
        )
        if not rows:
            return reply("I see no USB devices.")
        return reply(f"{plural(len(rows), 'USB entry', 'USB entries')}: " + ", ".join(rows[:SHOWN]) + ".")

    def env_variable(self, name: str):
        key = str(name).strip()
        if not key:
            return no("Tell me which environment variable.")
        value = os.environ.get(key)
        if value is None:
            return reply(f"{key} is not set.")
        if PRIVATE_VAR.search(key):
            return reply(f"{shorten(key, 40)} is set, but its name suggests a secret, so I will not read it out.")
        if PASSWORD_IN_ADDRESS.search(value) or looks_secret(value):
            return reply(f"{shorten(key, 40)} is set, but its value looks like a secret, so I will not read it out.")
        return reply(f"{shorten(key, 40)} is {shorten(value, 200)}.")

    def folder_tree(self, folder: str, depth: str = "2"):
        folder = "" if folder is None else str(folder)
        if not folder.strip():
            return no("Tell me which folder.")
        root, levels = Path(folder).expanduser(), whole(depth, 2, 1, 4)
        if not root.is_dir():
            return reply(f"I could not find a folder at {folder}.")
        lines: list[str] = []

        def walk(path: Path, level: int):
            try:
                items = sorted(path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
            except OSError:
                return
            for item in items:
                if len(lines) >= TREE_LIMIT:
                    return
                if item.name in NOISE or is_link(item):
                    continue
                lines.append("  " * level + item.name + ("/" if item.is_dir() else ""))
                if item.is_dir() and level + 1 < levels:
                    walk(item, level + 1)

        walk(root, 0)
        more = " and more" if len(lines) >= TREE_LIMIT else ""
        shown = ", ".join(shorten(x.strip(), 40) for x in lines)
        return reply(f"{shorten(root.name or folder, 40)}: {shown}{more}.")

    def file_preview(self, path: str, lines: str = "8"):
        path = "" if path is None else str(path)
        target = Path(path).expanduser()
        if _is_private_file(target):
            return no("That file looks like it holds secrets, so I will not read it out.")
        want = whole(lines, 8, 1, 30)
        if not str(path).strip() or not target.is_file():
            return reply(f"I could not find a file at {path}.")
        try:
            with target.open("rb") as handle:
                chunk = handle.read(PREVIEW_BYTES)
        except OSError:
            return no(f"I could not open {target.name}.")
        if b"\x00" in chunk:
            return no("That looks like a binary file, not text.")
        text = chunk.decode("utf-8", "replace").splitlines()
        return reply(
            f"{shorten(target.name, 40)}, first {plural(min(want, len(text)), 'line')}: "
            + " | ".join(shorten(x.strip(), 80) for x in text[:want])
        )

    def csv_summary(self, path: str):
        path = "" if path is None else str(path)
        target = Path(path).expanduser()
        if not str(path).strip() or _is_private_file(target):
            return no(f"I could not use a file at {shorten(path, 60)}.")
        if not target.is_file():
            return no(f"I could not use a file at {shorten(path, 60)}.")
        try:
            with target.open(newline="", encoding="utf-8-sig", errors="replace") as handle:
                first = handle.readline()
                handle.seek(0)
                # a spreadsheet saved in a country that writes 1,5 uses ; between the columns
                separator = max(",;\t|", key=lambda c: (first.count(c), c == ","))
                rows = csv.reader(handle, delimiter=separator)
                header = next(rows, None)
                if not header:
                    return no("That file is empty.")
                if any("\x00" in cell for cell in header):
                    return no("That looks like a binary file, not a CSV.")
                numbers: list[list[float]] = [[] for _ in header]
                count, cut = 0, False
                for count, row in enumerate(rows, 1):
                    if count > CSV_ROWS:
                        count, cut = CSV_ROWS, True
                        break
                    for i, cell in enumerate(row[: len(header)]):
                        with contextlib.suppress(ValueError):  # a cell that is not a number is simply not counted
                            value = float(cell.replace(",", ""))
                            if math.isfinite(value):  # "nan" and "inf" are words here, not numbers
                                numbers[i].append(value)
        except (csv.Error, OSError):
            return no(f"I could not read {shorten(target.name, 40)} as a CSV file.")
        stats = [
            f"{shorten(header[i].strip(), 25)} {fmt(min(v))} to {fmt(max(v))}, average {fmt(sum(v) / len(v))}"
            for i, v in enumerate(numbers)
            if len(v) >= max(2, count // 2)
        ][:4]
        rows_said = f"{count:,}+ rows" if cut else plural(count, "row")
        columns = ", ".join(shorten(h.strip(), 25) for h in header[:8])
        return reply(
            f"{shorten(target.name, 40)}: {rows_said}, {plural(len(header), 'column')} ({columns}). "
            + ("Numbers: " + "; ".join(stats) + "." if stats else "No number columns.")
        )

    def count_by_type(self, folder: str):
        folder = "" if folder is None else str(folder)
        if not folder.strip():
            return no("Tell me which folder.")
        root = Path(folder).expanduser()
        if not root.is_dir():
            return reply(f"I could not find a folder at {folder}.")
        counts: Counter[str] = Counter()
        deadline = time.monotonic() + COUNT_SECONDS
        total = 0
        stopped = False
        for folders, (current, dirs, files) in enumerate(os.walk(root), 1):
            for filename in files:
                if total >= COUNT_LIMIT or time.monotonic() >= deadline:
                    stopped = True
                    break
                counts[(Path(filename).suffix.lower() or "no extension")[:20]] += 1
                total += 1
            if stopped or folders >= FOLDER_LIMIT or time.monotonic() >= deadline:
                stopped = True
                break
            allowed = []
            for name in dirs:
                if time.monotonic() >= deadline:
                    stopped = True
                    break
                if name not in NOISE and not is_link(Path(current, name)):
                    allowed.append(name)
            if stopped:
                break
            dirs[:] = allowed
        label = shorten(root.name or root.anchor, 40)
        if not counts:
            if stopped:
                return reply(f"I stopped counting before finding files in {label}.")
            return reply(f"{label} has no files.")
        found = f"At least {total:,} files" if stopped else plural(total, "file")
        return reply(
            f"{found} in {label}: "
            + ", ".join(f"{n} {e}" for e, n in counts.most_common(SHOWN))
            + (" (I stopped counting at the scan limit)" if stopped else "")
            + "."
        )

    def tools(self):
        return {
            "cpu_info": Tool("Processor model, cores and how busy it is.", self.cpu_info, {}),
            "memory_info": Tool("Memory total, free and used.", self.memory_info, {}),
            "gpu_info": Tool("Graphics card and driver.", self.gpu_info, {}),
            "list_printers": Tool("Installed printers or default printer and queue status.", self.list_printers,
                                  {"diagnostic": "boolean"}),
            "windows_updates": Tool("The latest installed Windows updates.", self.windows_updates, {}),
            "scheduled_tasks": Tool("Scheduled tasks created by other programs.", self.scheduled_tasks, {}),
            "usb_devices": Tool("Connected USB devices.", self.usb_devices, {}),
            "env_variable": Tool(
                "Read an environment variable; secrets are not read out.", self.env_variable, {"name": S}, ("name",)
            ),
            "folder_tree": Tool(
                "Outline of a folder's contents.", self.folder_tree, {"folder": S, "depth": S}, ("folder",)
            ),
            "file_preview": Tool(
                "First lines of a text file; secret-looking files are refused.",
                self.file_preview,
                {"path": S, "lines": S},
                ("path",),
            ),
            "csv_summary": Tool(
                "Rows, columns and number ranges of a CSV file.", self.csv_summary, {"path": S}, ("path",)
            ),
            "count_by_type": Tool("Count files in a folder by type.", self.count_by_type, {"folder": S}, ("folder",)),
        }
