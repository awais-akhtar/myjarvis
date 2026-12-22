"""Voice skills about this computer: battery, disks, busy programs, closing programs, network, uptime, temp files.

Everything is local except ``ping_check``, which pings one fixed address. Each probe can be injected for tests.
"""
from __future__ import annotations

import ctypes
import os
import platform
import re
import socket
import subprocess
import time
from datetime import datetime
from pathlib import Path

import psutil

from ..util.files import is_link
from . import child_process
from .base import Tool

PING_TARGET = "1.1.1.1"
TEMP_AGE_SECONDS = 2 * 24 * 3600
TOP_COUNT = 5
PROGRAMS_KEPT = 40
CLOSE_WAIT_SECONDS = 5.0
# Windows parts, security software and the local model Jarvis thinks with: never closed, whoever owns them.
PROTECTED = {
    "llama-server", "ollama", "ollama app", "ollama_llama_server",
    "system", "system idle process", "registry", "memory compression", "secure system", "smss", "csrss",
    "wininit", "winlogon", "services", "lsass", "lsaiso", "svchost", "fontdrvhost", "dwm", "explorer", "sihost",
    "ctfmon", "conhost", "taskhostw", "runtimebroker", "applicationframehost", "shellexperiencehost",
    "startmenuexperiencehost", "searchhost", "textinputhost", "shellhost", "audiodg", "spoolsv", "wudfhost",
    "dllhost", "msmpeng", "nissrv", "securityhealthservice", "securityhealthsystray", "logonui", "lockapp",
}
ALIASES = {"google chrome": "chrome", "edge": "msedge", "microsoft edge": "msedge", "word": "winword",
           "microsoft word": "winword", "powerpoint": "powerpnt", "vs code": "code", "visual studio code": "code",
           "file explorer": "explorer", "task manager": "taskmgr", "calculator": "calculatorapp",
           "teams": "ms-teams", "paint": "mspaint", "snipping tool": "snippingtool", "vscode": "code",
           "character map": "charmap"}


def _stem(name: str) -> str:
    return (name or "").casefold().removesuffix(".exe").strip()


def executable_name(name):
    key = _stem(name)
    return ALIASES.get(key, key)


def _size(count: float) -> str:
    for unit, step in (("GB", 1024 ** 3), ("MB", 1024 ** 2), ("KB", 1024)):
        if count >= step:
            return f"{count / step:.1f} {unit}"
    return f"{int(count)} bytes"


def _duration(seconds: float) -> str:
    minutes = int(seconds // 60)
    days, minutes = divmod(minutes, 24 * 60)
    hours, minutes = divmod(minutes, 60)
    parts = [f"{value} {unit}{'' if value == 1 else 's'}"
             for value, unit in ((days, "day"), (hours, "hour"), (minutes, "minute")) if value]
    return ", ".join(parts) or "less than a minute"


def _answer(say: str, verified: bool = True) -> dict:
    return {"say": say, "verified": verified}


# Real probes.

def _disks() -> list[tuple[str, int, int]]:
    """(drive, free bytes, total bytes) for every drive that can be read."""
    found = []
    for part in psutil.disk_partitions(all=False):
        if "cdrom" in part.opts or not part.fstype:
            continue
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except OSError:
            continue
        found.append((part.mountpoint.rstrip("\\/") or part.mountpoint, usage.free, usage.total))
    return found


def _processes() -> list[tuple[str, int, float]]:
    """(name, memory bytes, percent of all processors) for each process, measured over half a second."""
    running = [p for p in psutil.process_iter(["name"]) if p.pid > 0]
    for process in running:
        try:
            process.cpu_percent(None)
        except psutil.Error:
            continue
    time.sleep(0.5)
    cores = psutil.cpu_count() or 1
    rows = []
    for process in running:
        try:
            rows.append((process.info["name"] or "unknown", process.memory_info().rss,
                         process.cpu_percent(None) / cores))
        except psutil.Error:
            continue
    return rows


def _windows() -> list[tuple[int, int, bool]]:
    """(window handle, process id, not responding) for each visible top-level window."""
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsHungAppWindow.argtypes = [wintypes.HWND]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    found = []

    def visit(handle, _):
        if user32.IsWindowVisible(handle):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
            found.append((handle, pid.value, bool(user32.IsHungAppWindow(handle))))
        return True

    user32.EnumWindows(callback_type(visit), 0)
    return found


def application_health(name: str, partial: bool = False, handle: int = 0):
    """Resolve visible applications without waiting on a frozen accessibility provider."""
    import win32gui

    from . import desktop, focus, screens
    wanted = executable_name(name)
    if not wanted:
        raise ValueError("An application name is required.")
    selected = handle
    matches, windows = [], []
    identities = {}
    for handle, pid, hung in _windows():
        if selected and handle != selected:
            continue
        if win32gui.GetWindow(handle, 4):  # An owned dialog belongs to its top-level window.
            continue
        title = desktop._window_title(handle)
        if not title:
            continue
        try:
            process = psutil.Process(pid)
            executable = _stem(process.name())
            identity = (pid, process.create_time())
        except psutil.Error:
            continue
        if executable == "explorer" and win32gui.GetClassName(handle) not in {"CabinetWClass", "ExploreWClass"}:
            continue
        windows.append({"handle": handle, "title": title})
        identities[handle] = (identity, hung, executable)
        if selected or executable == wanted:
            matches.append(handle)
    if selected and not matches:
        return {"status": "unknown", "verified": False, "say": "The selected application is unavailable."}
    if not matches:
        handle = focus.match_window(name, windows, exact=not partial)
        if handle:
            matches.append(handle)
        elif any(focus.match_window(name, [w], exact=not partial) for w in windows):
            return {"status": "ambiguous", "verified": True, "say": "Several windows match that name."}
    if len(matches) > 1:
        return {"status": "ambiguous", "verified": True, "say": "Several windows match that application."}
    if not matches:
        running = any(_stem(p.info["name"]) == wanted for p in psutil.process_iter(["name"]))
        return {"status": "background" if running else "absent", "verified": True,
                "say": "A process exists without a visible window." if running else "No matching window or process."}
    handle = matches[0]
    identity, hung, executable = identities[handle]
    modal = focus.modal_popup(handle) if not hung else 0
    status = ("hung" if hung else "dialog" if modal else "minimized" if win32gui.IsIconic(handle)
              else "visible" if screens.reachable(handle) else "offscreen")
    return {"status": status, "handle": handle, "identity": identity, "modal": modal,
            "executable": executable, "foreground": focus.foreground_handle() == handle,
            "verified": True, "say": f"{name} window status is {status}."}


class Processes:
    """The process operations close_program needs."""

    def all(self) -> list[tuple[int, str, str]]:
        """(pid, name, owner) of every process; the owner is empty when Windows will not say."""
        return [(p.pid, p.info["name"] or "", p.info["username"] or "")
                for p in psutil.process_iter(["name", "username"])]

    def own_family(self) -> set[int]:
        """Jarvis, everything that started it and everything it started."""
        me = psutil.Process()
        return {me.pid, *(p.pid for p in me.parents()), *(p.pid for p in me.children(recursive=True))}

    def user(self) -> str:
        return psutil.Process().username()

    def windowed(self) -> set[int]:
        return {pid for _, pid, _ in _windows()}

    def hung(self) -> set[int]:
        return {pid for _, pid, hung in _windows() if hung}

    def request_close(self, pids: set[int]) -> None:
        """Ask the windows of these processes to close, as their close button would."""
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        for handle, pid, _ in _windows():
            if pid in pids:
                user32.PostMessageW(handle, 0x0010, 0, 0)  # WM_CLOSE

    def wait(self, pids: set[int], seconds: float) -> set[int]:
        """Wait for these processes to end and return those still running."""
        running = []
        for pid in pids:
            try:
                running.append(psutil.Process(pid))
            except psutil.NoSuchProcess:
                continue
        _, alive = psutil.wait_procs(running, timeout=seconds)
        return {p.pid for p in alive}

    def kill(self, pid: int, name: str) -> None:
        try:
            process = psutil.Process(pid)
            if process.name() == name:  # the number may have been reused since it was listed
                process.kill()
        except psutil.Error:
            pass


def _addresses() -> list[tuple[str, str]]:
    """(adapter, IPv4 address) for each connected adapter."""
    states = psutil.net_if_stats()
    found = []
    for adapter, addresses in psutil.net_if_addrs().items():
        if adapter not in states or not states[adapter].isup:
            continue
        found.extend((adapter, a.address) for a in addresses
                     if a.family == socket.AF_INET and not a.address.startswith(("127.", "169.254.")))
    return found


def _run(argv: list[str]) -> str:
    return child_process.run(argv, 20).stdout


def _wifi_name() -> str:
    """The network name, or "" when there is none or Windows hides it."""
    shown = _run([child_process.system32("netsh.exe"), "wlan", "show", "interfaces"])
    found = re.search(r"^\s+SSID\s+:\s*(.+?)\s*$", shown, re.M)
    return found[1] if found else ""


def _ping() -> str:
    return _run([child_process.system32("ping.exe"), "-n", "4", "-w", "2000", PING_TARGET])


def _windows_version() -> str:
    edition = platform.win32_edition() if os.name == "nt" else ""
    return " ".join(filter(None, (platform.system(), platform.release(), edition))) + f", build {platform.version()}"


class SystemSkills:
    """Spoken skills about this computer. Every method returns {"say": str, "verified": bool}."""

    #: tools that change something and so belong to the agent's action set
    ACTIONS = {"close_program", "temp_clean"}

    def __init__(self, *, battery=None, disks=None, processes=None, control=None, addresses=None,
                 wifi_name=None, ping=None, boot_time=None, windows_version=None, temp_dir=None, clock=time.time):
        self._battery = battery or psutil.sensors_battery
        self._disks = disks or _disks
        self._processes = processes or _processes
        self._control = control or Processes()
        self._addresses = addresses or _addresses
        self._wifi_name = wifi_name or _wifi_name
        self._ping = ping or _ping
        self._boot_time = boot_time or psutil.boot_time
        self._windows_version = windows_version or _windows_version
        self._temp_dir = temp_dir
        self._clock = clock

    def battery_report(self):
        try:
            power = self._battery()
        except (OSError, psutil.Error, RuntimeError):
            return _answer("I could not read the battery.", False)
        if power is None:
            return _answer("This computer reports no battery.")
        said = f"Battery is at {round(power.percent)} percent"
        if power.power_plugged:
            return _answer(said + " and plugged in.")
        left = power.secsleft
        if left is None or left < 0:  # psutil's "unknown" and "unlimited" markers
            return _answer(said + ", on battery. Windows has no time estimate yet.")
        return _answer(said + f", with about {_duration(left)} left.")

    def disk_report(self):
        drives = self._disks()
        if not drives:
            return _answer("I could not read any drive.", False)
        parts = [f"{name} {_size(free)} free of {_size(total)}"
                 + (" (nearly full)" if total and free / total < 0.1 else "") for name, free, total in drives]
        return _answer("; ".join(parts) + ".")

    def top_programs(self, by: str = "", name: str = ""):
        if by not in ("", "memory", "cpu"):
            raise ValueError("by is memory, cpu or empty")
        target = executable_name(name).removesuffix(".exe") if name else ""
        totals: dict[str, list] = {}
        for name, memory, cpu in self._processes():
            if _stem(name) == "system idle process":
                continue
            stem = name.casefold().removesuffix(".exe")
            if target and stem != target:
                continue
            entry = totals.setdefault(stem, [0, 0.0])
            entry[0] += memory
            entry[1] += cpu
        if not totals:
            return _answer("I could not list the running programs.", False)
        said = []
        if by in ("", "memory"):
            top = sorted(totals.items(), key=lambda item: item[1][0], reverse=True)[:TOP_COUNT]
            said.append("Most memory: " + ", ".join(f"{n} {_size(v[0])}" for n, v in top) + ".")
        if by in ("", "cpu"):
            top = sorted(totals.items(), key=lambda item: item[1][1], reverse=True)[:TOP_COUNT]
            busy = [f"{n} {round(v[1])} percent" for n, v in top if v[1] >= 1]
            said.append("Most processor: " + ", ".join(busy) + "." if busy else
                        "No program is using much processor time.")
        busiest = sorted(totals.items(), key=lambda item: (item[1][1], item[1][0]), reverse=True)[:PROGRAMS_KEPT]
        # The figures behind the sentence, for a repair that needs to know how heavy one program is.
        return {**_answer(" ".join(said)),
                "programs": {name.casefold(): {"bytes": v[0], "cpu": round(v[1], 1)} for name, v in busiest}}

    def _closable(self) -> dict[int, str]:
        """pid -> name of the processes that may be closed: this user's own, outside Windows and Jarvis."""
        family = self._control.own_family()
        user = self._control.user().casefold()
        return {pid: name for pid, name, owner in self._control.all()
                if pid > 4 and pid not in family and owner.casefold() == user
                and _stem(name) not in PROTECTED and "jarvis" not in _stem(name)}

    def close_program(self, name: str = "", force: bool = False):
        """Ask a program to close; end it only when force is set. With no name, the one not responding."""
        allowed = self._closable()
        wanted = executable_name(name.strip().strip("'\""))
        if wanted:
            targets = {pid: n for pid, n in allowed.items() if _stem(n) == wanted}
            if not targets:
                if wanted in PROTECTED or "jarvis" in wanted:
                    return _answer(f"I never close {name}.", False)
                return _answer(f"I found no program called {name} that I may close.", False)
        else:
            hung = self._control.hung()
            names = sorted({_stem(n) for pid, n in allowed.items() if pid in hung})
            if not names:
                return _answer("I see no program that is not responding and that I may close.")
            if len(names) > 1:
                return _answer(f"These are not responding: {', '.join(names)}. Say which one to close.", False)
            wanted = name = names[0]
            targets = {pid: n for pid, n in allowed.items() if _stem(n) == wanted}
        windowed = self._control.windowed() & set(targets)
        if not windowed and not force:
            return _answer(f"{name} has no window to close. Say force close {name} to end it.", False)
        left = set()
        if windowed:
            self._control.request_close(windowed)
            left = self._control.wait(windowed, CLOSE_WAIT_SECONDS)
        if not force:
            if left:
                return _answer(f"I asked {name} to close, but it is still running. It may be waiting for you to "
                               f"save. Say force close {name} to end it and lose unsaved work.", False)
            if self._control.wait(set(targets) - windowed, 1.0):
                return _answer(f"I closed the {name} window. Some of it is still running in the background.")
            return _answer(f"Closed {name}.")
        remaining = self._control.wait(set(targets), 0)
        for pid in remaining:
            self._control.kill(pid, targets[pid])
        if self._control.wait(remaining, CLOSE_WAIT_SECONDS):
            return _answer(f"I could not end all of {name}.", False)
        return _answer(f"Force closed {name}." if remaining else f"Closed {name}.")

    def network_report(self):
        try:
            addresses = self._addresses()
        except (OSError, psutil.Error):
            return _answer("I could not read the network adapters.", False)
        if not addresses:
            return _answer("You are not connected to a network.")
        try:
            wifi = self._wifi_name()
        except (OSError, subprocess.SubprocessError):
            wifi = ""
        listed = ", ".join(f"{address} on {adapter}" for adapter, address in addresses)
        network = f"Wi-Fi network {wifi}. " if wifi else "I see no Wi-Fi name. "
        return _answer(f"Connected to a network. {network}Local IP {listed}.")

    def ping_check(self):
        try:
            output = self._ping()
        except (OSError, subprocess.SubprocessError):
            return _answer("I could not run the ping.", False)
        # Only real replies carry TTL, in every Windows language.
        times = [int(t) for t in re.findall(r"[=<]\s*(\d+)\s*ms\s+TTL=", output, re.I)]
        if not times:
            return _answer(f"No reply from {PING_TARGET}. The internet looks down, or ping is blocked.")
        lost = f", {4 - len(times)} of 4 lost" if len(times) < 4 else ""
        return _answer(f"The internet is reachable, about {round(sum(times) / len(times))} milliseconds{lost}.")

    def uptime_report(self):
        boot = self._boot_time()
        started = datetime.fromtimestamp(boot)
        return _answer(f"Up for {_duration(self._clock() - boot)}. Last boot {started:%A %d %B at %H:%M}. "
                       f"{self._windows_version()}.")

    def _temp_folder(self) -> Path | None:
        """The user's TEMP folder, or None when it does not look like one."""
        raw = self._temp_dir or os.environ.get("TEMP")
        if not raw:
            return None
        folder = Path(raw).resolve()
        home = Path.home().resolve()
        if (not folder.is_dir() or folder == Path(folder.anchor) or folder == home or folder in home.parents
                or not {"temp", "tmp"} & {part.casefold() for part in folder.parts}):
            return None
        return folder

    def _old_files(self, folder: Path):
        """(path, size) of files untouched for two days. Links and junctions are never followed."""
        limit = self._clock() - TEMP_AGE_SECONDS
        pending = [folder]
        while pending:
            try:
                entries = list(os.scandir(pending.pop()))
            except OSError:
                continue
            for entry in entries:
                try:
                    if is_link(entry.path):
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(entry.path)
                        continue
                    details = os.lstat(entry.path)
                except OSError:
                    continue
                # A file just unpacked keeps its old modified time, so its creation time counts too.
                newest = max(details.st_mtime, getattr(details, "st_birthtime", 0))
                if newest < limit:
                    yield entry.path, details.st_size

    def temp_preview(self):
        folder = self._temp_folder()
        if folder is None:
            return _answer("I could not find a safe temporary folder.", False)
        sizes = [size for _, size in self._old_files(folder)]
        if not sizes:
            return {**_answer("There are no temporary files older than 2 days."), "bytes": 0}
        return {**_answer(f"{len(sizes)} temporary files older than 2 days take {_size(sum(sizes))}. "
                          "Say delete the temp files to remove them."), "bytes": sum(sizes)}

    def temp_clean(self):
        folder = self._temp_folder()
        if folder is None:
            return _answer("I could not find a safe temporary folder.", False)
        removed, freed, skipped, verified = 0, 0, 0, True
        for path, size in list(self._old_files(folder)):
            try:
                os.remove(path)
            except OSError:  # open in another program, read only, or already gone
                skipped += 1
                continue
            removed += 1
            freed += size
            verified = verified and not os.path.lexists(path)
        said = f"Deleted {removed} temporary files and freed {_size(freed)}."
        if skipped:
            said += f" Skipped {skipped} that are in use or protected."
        return _answer(said, verified)

    def tools(self):
        return {
            "application_health": Tool("Check one application's window, process and responsiveness.",
                                       application_health,
                                       {"name": "string", "partial": "boolean", "handle": "integer"}, ("name",)),
            "battery_report": Tool("Battery level and time left.", self.battery_report, {}),
            "disk_report": Tool("Free space on every drive.", self.disk_report, {}),
            "top_programs": Tool("Programs using the most memory or CPU; by is memory, cpu or empty.",
                                 self.top_programs, {"by": "string", "name": "string"}),
            "close_program": Tool("Ask a program to close; empty name means the one not responding. Set force "
                                  "only when the user asks to force it.", self.close_program,
                                  {"name": "string", "force": "boolean"}, (), True),
            "network_report": Tool("Wi-Fi name, local IP and whether a network is connected.",
                                   self.network_report, {}),
            "ping_check": Tool("Check the internet and its delay by pinging a fixed address.", self.ping_check, {}),
            "uptime_report": Tool("How long the computer has run, last boot and Windows version.",
                                  self.uptime_report, {}),
            "temp_preview": Tool("Size of temporary files older than 2 days.", self.temp_preview, {}),
            "temp_clean": Tool("Delete temporary files older than 2 days.", self.temp_clean, {}, (), True),
        }
