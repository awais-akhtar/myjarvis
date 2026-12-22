"""Voice skills for fixing and inspecting a computer: DNS, Explorer, services, errors, start-up, ports, folders.

Each probe is injectable so the logic is tested without touching the machine. Nothing here changes a setting that
Windows protects; restarting Explorer is the one action that closes windows, so it asks first.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import time
from pathlib import Path

import psutil

from ..util.files import is_link
from . import child_process
from .base import Tool
from .child_process import NO_WINDOW

ALGORITHMS = {"sha256", "sha1", "md5", "sha512"}
RUN_KEYS = ((r"Software\Microsoft\Windows\CurrentVersion\Run", "your account"),)
SHOWN = 12
READ_LIMIT = 4000
SCAN_LIMIT = 20000
NOISE = {"__pycache__", ".git", "node_modules", ".venv"}  # folders nobody means when comparing two projects
ERROR_SCRIPT = (
    "Get-WinEvent -FilterHashtable @{LogName='Application','System';Level=2;"
    "StartTime=(Get-Date).AddDays(-2)} -MaxEvents {count} -ErrorAction SilentlyContinue | "
    "ForEach-Object { '{0}|{1}|{2}' -f $_.TimeCreated.ToString('ddd HH:mm'), $_.ProviderName, "
    "(($_.Message -split \"`n\")[0]) }")


def _answer(say: str, verified: bool = True) -> dict:
    return {"say": say, "verified": verified}


def _run(argv: list[str], seconds: int = 20) -> subprocess.CompletedProcess:
    return child_process.run(argv, seconds)


def _startup_entries() -> list[tuple[str, str]]:
    """(name, where) for the programs that start with Windows for this account, from the registry and the folder."""
    found: list[tuple[str, str]] = []
    if os.name == "nt":
        import winreg
        for path, where in RUN_KEYS:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                    for index in range(winreg.QueryInfoKey(key)[1]):
                        found.append((winreg.EnumValue(key, index)[0], where))
            except OSError:
                continue
    folder = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup"
    if folder.is_dir():
        found += [(item.stem, "your Startup folder") for item in sorted(folder.iterdir()) if item.suffix != ".ini"]
    return found


def _connections() -> list[tuple[int, str, int]]:
    """(port, status, process id) for everything listening or connected on this computer."""
    return [(c.laddr.port, c.status, c.pid or 0) for c in psutil.net_connections("inet") if c.laddr]


def _explorer_restart() -> bool:
    _run(["taskkill", "/f", "/im", "explorer.exe"])
    time.sleep(1.0)
    subprocess.Popen(["explorer.exe"], creationflags=NO_WINDOW)  # noqa: S603, S607 - a fixed Windows program
    time.sleep(2.0)
    return any((p.info["name"] or "").lower() == "explorer.exe" for p in psutil.process_iter(["name"]))


def _service(name: str) -> tuple[str, str, str] | None:
    """Prefer an exact service identity. Refuse ambiguous partial matches."""
    wanted = name.casefold().strip()
    if not wanted:
        return None
    candidates = []
    for service in psutil.win_service_iter():
        try:  # as_dict() reads every field, and one service with a broken description would end the whole search
            name, title = service.name(), service.display_name()
            if wanted in (name.casefold(), title.casefold()):
                return name, title, service.status()
            if wanted in name.casefold() or wanted in title.casefold():
                candidates.append((name, title, service.status()))
        except (OSError, psutil.Error):
            continue
    return candidates[0] if len(candidates) == 1 else None


def _service_control(action: str, name: str) -> tuple[bool, str]:
    done = _run(["net", action, name], 60)
    return done.returncode == 0, (done.stdout + done.stderr).strip()


def _events(count: int) -> list[str]:
    done = child_process.powershell(ERROR_SCRIPT.replace("{count}", str(count)), 30)
    return [line for line in done.splitlines() if line.count("|") >= 2]


def _tree(folder: Path) -> dict[str, int]:
    """Relative path -> size for every file under a folder, links skipped, bounded so a drive root cannot hang."""
    found: dict[str, int] = {}
    for current, folders, files in os.walk(folder):
        folders[:] = [d for d in folders if d not in NOISE and not is_link(Path(current, d))]
        for name in files:
            path = Path(current, name)
            if not is_link(path):
                found[str(path.relative_to(folder)).replace("\\", "/")] = path.stat().st_size
            if len(found) > SCAN_LIMIT:
                return found
    return found


class RepairSkills:
    ACTIONS = {"restart_explorer", "read_aloud", "restart_service"}

    def __init__(self, *, flush=None, explorer=None, startup=None, connections=None, name_of=None, speak=None,
                 clipboard=None, service=None, control=None, events=None):
        self._service = service or _service
        self._control = control or _service_control
        self._events = events or _events
        self._flush = flush or (lambda: _run(["ipconfig", "/flushdns"]).returncode == 0)
        self._explorer = explorer or _explorer_restart
        self._startup = startup or _startup_entries
        self._connections = connections or _connections
        self._name_of = name_of or (lambda pid: psutil.Process(pid).name())
        self._speak = speak
        self._clipboard = clipboard

    def flush_dns(self):
        """Clears the name cache, the usual first fix when sites will not load but the network is up."""
        if self._flush():
            return _answer("Cleared the DNS cache. Try the site again.")
        return _answer("I could not clear the DNS cache.", False)

    def restart_explorer(self):
        """Restarts the desktop and taskbar when they hang; open File Explorer windows are closed by this."""
        if self._explorer():
            return _answer("Restarted Windows Explorer. The desktop and taskbar are back.")
        return _answer("I closed Explorer but it did not come back. Press Ctrl Shift Escape, then Run new task, "
                       "and type explorer.", False)

    def startup_apps(self):
        entries = self._startup()
        if not entries:
            return {**_answer("No programs are set to start with Windows for your account."), "count": 0}
        names = [f"{name} ({where})" for name, where in entries[:SHOWN]]
        more = f", and {len(entries) - SHOWN} more" if len(entries) > SHOWN else ""
        return {**_answer(f"{len(entries)} program{'s' if len(entries) != 1 else ''} start with Windows: "
                          + ", ".join(names) + more + "."), "count": len(entries)}

    def port_users(self, port: int):
        if not 0 < port < 65536:
            raise ValueError("port is a number from 1 to 65535")
        pids = {pid for number, _, pid in self._connections() if number == port}
        if not pids:
            return _answer(f"Nothing is using port {port}.")
        names = []
        for pid in sorted(pids):
            try:
                names.append(f"{self._name_of(pid)} (process {pid})" if pid else "the system")
            except (psutil.Error, OSError):
                names.append(f"a program I cannot read (process {pid})")
        return _answer(f"Port {port} is used by " + ", ".join(names) + ".")

    def file_hash(self, path: str, algorithm: str = "sha256"):
        kind = (algorithm or "sha256").lower().replace("-", "")
        if kind not in ALGORITHMS:
            raise ValueError("algorithm is sha256, sha1, md5 or sha512")
        target = Path(path).expanduser()
        if not target.is_file():
            return _answer(f"I could not find a file at {path}.")
        digest = hashlib.new(kind)
        with target.open("rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                digest.update(block)
        return _answer(f"{kind.upper()} of {target.name} is {digest.hexdigest()}.")

    def read_aloud(self, text: str = ""):
        spoken = (text or (self._clipboard() if self._clipboard else "") or "").strip()
        if not spoken:
            return _answer("There is nothing to read. Copy some text first, or say what to read.", False)
        if self._speak is None:
            return _answer("Speech output is not available here.", False)
        self._speak(spoken[:READ_LIMIT])
        return _answer("Read it aloud.")

    def service_status(self, name: str):
        found = self._service(name)
        if not found:
            return _answer(f"I could not find a Windows service called {name}.")
        return {**_answer(f"{found[1]} is {found[2]}."), "service": found[0], "status": found[2]}

    def restart_service(self, name: str):
        found = self._service(name)
        if not found:
            return _answer(f"I could not find a Windows service called {name}.", False)
        self._control("stop", found[0])
        ok, detail = self._control("start", found[0])
        again = self._service(found[0])
        if ok and again and again[2] == "running":
            return _answer(f"Restarted {found[1]}. It is running.")
        if "denied" in detail.lower():
            return _answer(f"Windows refused: restarting {found[1]} needs Jarvis to run as administrator.", False)
        return _answer(f"I tried to restart {found[1]} but it is {again[2] if again else 'not found'}.", False)

    def recent_errors(self, count: int = 5):
        lines = self._events(min(max(int(count or 5), 1), 10))
        if not lines:
            return _answer("Windows logged no errors in the last two days.")
        parts = []
        for line in lines:
            when, source, message = line.split("|", 2)
            parts.append(f"{when} {source}: {message.strip()[:90]}")
        return _answer(f"{len(lines)} recent error{'s' if len(lines) != 1 else ''}: " + "; ".join(parts) + ".")

    def empty_folders(self, folder: str):
        root = Path(folder).expanduser()
        if not root.is_dir():
            return _answer(f"I could not find a folder at {folder}.")
        empty = []
        for current, folders, files in os.walk(root, topdown=False):
            if not files and not any(Path(current, f).exists() for f in folders) and Path(current) != root:
                empty.append(Path(current).relative_to(root).as_posix())
        if not empty:
            return _answer(f"There are no empty folders in {root.name or folder}.")
        shown = ", ".join(empty[:SHOWN]) + (f", and {len(empty) - SHOWN} more" if len(empty) > SHOWN else "")
        return _answer(f"{len(empty)} empty folder{'s' if len(empty) != 1 else ''} in {root.name or folder}: {shown}.")

    def compare_folders(self, first: str, second: str):
        left, right = Path(first).expanduser(), Path(second).expanduser()
        for given, path in ((first, left), (second, right)):
            if not path.is_dir():
                return _answer(f"I could not find a folder at {given}.")
        a, b = _tree(left), _tree(right)
        only_a, only_b = sorted(set(a) - set(b)), sorted(set(b) - set(a))
        changed = sorted(name for name in set(a) & set(b) if a[name] != b[name])
        if not (only_a or only_b or changed):
            return _answer(f"{left.name} and {right.name} hold the same {len(a)} files.")

        def some(names):
            return ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
        said = []
        if only_a:
            said.append(f"{len(only_a)} only in {left.name} ({some(only_a)})")
        if only_b:
            said.append(f"{len(only_b)} only in {right.name} ({some(only_b)})")
        if changed:
            said.append(f"{len(changed)} differ in size ({some(changed)})")
        return _answer("; ".join(said) + ".")

    def tools(self):
        return {
            "service_status": Tool("Whether a Windows service is running, by name or title.", self.service_status,
                                   {"name": "string"}),
            "restart_service": Tool("Stop and start a Windows service; needs administrator rights.",
                                    self.restart_service, {"name": "string"}, (), True),
            "recent_errors": Tool("The latest Windows error events from the last two days.", self.recent_errors,
                                  {"count": "integer"}, ()),
            "empty_folders": Tool("Find empty folders inside a folder; changes nothing.", self.empty_folders,
                                  {"folder": "string"}),
            "compare_folders": Tool("List the files that differ between two folders; changes nothing.",
                                    self.compare_folders, {"first": "string", "second": "string"}),
            "flush_dns": Tool("Clear the DNS cache; the first fix when websites will not load.", self.flush_dns, {}),
            "restart_explorer": Tool("Restart the Windows desktop and taskbar when they hang; closes File Explorer "
                                     "windows.", self.restart_explorer, {}, (), True),
            "startup_apps": Tool("List the programs that start with Windows.", self.startup_apps, {}),
            "port_users": Tool("Which program is using a network port.", self.port_users, {"port": "integer"}),
            "file_hash": Tool("Checksum of a file: sha256, sha1, md5 or sha512.", self.file_hash,
                              {"path": "string", "algorithm": "string"}, ("path",)),
            "read_aloud": Tool("Read text aloud; empty means the copied text.", self.read_aloud, {"text": "string"}),
        }
