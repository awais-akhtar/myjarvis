"""Read-only probes that tell a repair what is really wrong, and the one network fix that has no tool of its own.

Each probe measures one thing and says what it saw in a sentence plus plain fields the repair engine can reason
over: whether names resolve, whether the router answers, whether a proxy is set, how often a program crashed. None of
them changes anything. Anything that needs a program from Windows runs through the shared, stoppable runner.
"""
import re
import socket
import threading
import time
import winreg
from pathlib import Path

import psutil

from ..agent.proactive import battery
from . import child_process
from .base import Tool
from .browser_health import proxy_enabled
from .daily_common import no, plural, reply
from .skills_system import PING_TARGET

S = "string"
# Windows' own connectivity test name first, then a second well-known name, so one dead site does not look like DNS.
DNS_HOSTS = ("www.msftconnecttest.com", "www.microsoft.com")
RESOLVE_SECONDS = 4.0
CRASH_DAYS = 30
MAX_HOST = 253
_HOST = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+", re.I)
_PROGRAM = re.compile(r"[\w][\w .+()-]{0,60}")
GATEWAY_SCRIPT = (
    "$route = Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue | "
    "Sort-Object RouteMetric | Select-Object -First 1; if ($route) { $route.NextHop }"
)
CRASH_SCRIPT = (
    "$ErrorActionPreference = 'SilentlyContinue'; "
    "Get-WinEvent -FilterHashtable @{LogName='Application'; Id=1000,1002; "
    "StartTime=(Get-Date).AddDays(-{days})} -MaxEvents 300 | "
    "Where-Object { $_.Message -like '*{program}*' } | Select-Object -First 8 | ForEach-Object { "
    "$m = if ($_.Message -match 'Faulting module name: ([^,\\r\\n]+)') { $Matches[1] } else { '' }; "
    "$_.TimeCreated.ToString('s') + '|' + $_.Id + '|' + $m }"
)


DISK_SCRIPT = (
    "Get-PhysicalDisk -ErrorAction SilentlyContinue | ForEach-Object { "
    "$_.FriendlyName + '|' + $_.HealthStatus + '|' + $_.OperationalStatus }"
)
# Capture endpoints carry the 1 in this part of their instance id; playback endpoints carry a 0.
MICROPHONE_SCRIPT = (
    "(Get-PnpDevice -Class AudioEndpoint -Status OK -ErrorAction SilentlyContinue | "
    "Where-Object { $_.InstanceId -like '*{0.0.1.00000000}*' } | Measure-Object).Count"
)
MICROPHONE_CONSENT = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"


def _microphone_permission() -> str:
    """Windows' privacy switch for microphone access: allow, deny, or unknown when it cannot be read."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, MICROPHONE_CONSENT) as key:
            return str(winreg.QueryValueEx(key, "Value")[0]).lower()
    except OSError:
        return "unknown"


def _resolve(host: str) -> bool:
    """Whether the system resolver turns a name into an address, giving up after a few seconds."""
    found = []

    def look():
        try:
            found.append(bool(socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)))
        except OSError:
            found.append(False)

    worker = threading.Thread(target=look, daemon=True)
    worker.start()
    worker.join(RESOLVE_SECONDS)
    return bool(found and found[0])


def _reach() -> bool:
    """Whether the internet answers by address alone, with no name lookup at all."""
    try:
        socket.create_connection((PING_TARGET, 443), timeout=3).close()
        return True
    except OSError:
        return False


def _load() -> dict:
    """Processor and memory use over half a second, free space on the home drive, and how long since the last boot."""
    usage = psutil.disk_usage(Path.home().anchor)
    return {"cpu": psutil.cpu_percent(interval=0.5), "ram": psutil.virtual_memory().percent,
            "free_gb": round(usage.free / 1024 ** 3, 1), "free_percent": round(100 * usage.free / usage.total, 1),
            "uptime_days": round((time.time() - psutil.boot_time()) / 86400, 1)}


def _ping_once(address: str) -> bool:
    out = child_process.run([child_process.system32("ping.exe"), "-n", "2", "-w", "1000", address], 8).stdout
    return bool(re.search(r"[=<]\s*\d+\s*ms\s+TTL=", out, re.I))  # only a real reply carries TTL, in every language


class DiagnoseSkills:
    ACTIONS = {"renew_network_address"}

    def __init__(self, *, resolve=None, reach=None, shell=None, ping=None, proxy=None, renew=None, load=None,
                 power=None, permission=None):
        self._power = power or battery
        self._permission = permission or _microphone_permission
        self._load = load or _load
        self._resolve = resolve or _resolve
        self._reach = reach or _reach
        self._shell = shell or (lambda script: child_process.powershell(script, 15))
        self._ping = ping or _ping_once
        self._proxy = proxy or proxy_enabled
        self._renew = renew or (lambda: child_process.run([child_process.system32("ipconfig.exe"), "/renew"], 40))

    def dns_check(self, host: str = ""):
        names = [host.strip().lower()] if host.strip() else list(DNS_HOSTS)
        if any(len(name) > MAX_HOST or not _HOST.fullmatch(name) for name in names):
            return no("Give a website name such as example.com.")
        worked = [name for name in names if self._resolve(name)]
        failed = [name for name in names if name not in worked]
        reachable = self._reach()
        if not failed:
            state, said = "ok", f"Names resolve: {', '.join(worked)}."
        elif worked:
            state, said = "partial", f"{', '.join(failed)} did not resolve, but {', '.join(worked)} did."
        elif reachable:
            state = "failing"
            said = "The internet answers by address but no name resolves. Name lookup (DNS) is the problem."
        else:
            state, said = "offline", "Names do not resolve and the internet does not answer by address: no connection."
        return {**reply(said), "dns": state, "reachable": reachable, "resolved": worked, "failed": failed}

    def gateway_check(self):
        address = next((line.strip() for line in self._shell(GATEWAY_SCRIPT).splitlines() if line.strip()), "")
        if not address or address in {"0.0.0.0", "::"}:
            return {**reply("Windows has no route to a router, so there is no network connection."),
                    "gateway": "", "reachable": False}
        reachable = self._ping(address)
        return {**reply(f"The router at {address} " + ("answers." if reachable else "does not answer.")),
                "gateway": address, "reachable": reachable}

    def proxy_state(self, browser: str = ""):
        name = browser.strip().lower()
        flag = self._proxy(name if name in {"chrome", "edge"} else "")
        if flag is None:
            return no("I could not read the proxy settings.")
        said = "A proxy or proxy script is set." if flag else "No proxy is set."
        return {**reply(said), "proxy": flag}

    def app_crashes(self, name: str, days: int = 7):
        program = name.strip().lower().removesuffix(".exe")
        if not _PROGRAM.fullmatch(program) or "'" in program:
            return no("Tell me which program.")
        days = min(max(int(days or 7), 1), CRASH_DAYS)
        script = CRASH_SCRIPT.replace("{days}", str(days)).replace("{program}", program)
        rows = [line.split("|") for line in self._shell(script).splitlines() if line.count("|") == 2]
        crashes = [row for row in rows if row[1] == "1000"]
        hangs = [row for row in rows if row[1] == "1002"]
        modules = sorted({row[2].strip() for row in rows if row[2].strip()})
        if not rows:
            return {**reply(f"Windows logged no crash or freeze of {name} in the last {plural(days, 'day')}."),
                    "crashes": 0, "hangs": 0, "modules": [], "last": ""}
        said = f"{name} crashed {plural(len(crashes), 'time')} and froze {plural(len(hangs), 'time')}"
        said += f" in the last {plural(days, 'day')}." if days > 1 else " today."
        if modules:
            said += " The fault was in " + ", ".join(modules[:3]) + "."
        return {**reply(said), "crashes": len(crashes), "hangs": len(hangs), "modules": modules, "last": rows[0][0]}

    def system_load(self):
        try:
            now = self._load()
        except (OSError, psutil.Error):
            return no("I could not read the processor, memory and disk.")
        said = (f"Processor {now['cpu']:.0f} percent, memory {now['ram']:.0f} percent, {now['free_gb']} GB "
                f"({now['free_percent']:.0f} percent) free on the main drive, up {now['uptime_days']} days.")
        return {**reply(said), **now}

    def hardware_health(self):
        """Drive health as Windows reports it, and the battery. Temperatures need vendor tools, so none are read."""
        disks = [line.split("|") for line in self._shell(DISK_SCRIPT).splitlines() if line.count("|") == 2]
        unhealthy = [row[0].strip() for row in disks if row[1].strip().lower() != "healthy"]
        power = self._power()
        said = []
        if disks:
            said.append(f"{plural(len(disks), 'drive')} reported by Windows, " + (
                f"not healthy: {', '.join(unhealthy)}." if unhealthy else "all healthy."))
        else:
            said.append("Windows did not report drive health.")
        if power:
            said.append(f"Battery {power[0]} percent, " + ("plugged in." if power[1] else "on battery."))
        return {**reply(" ".join(said)), "drives": len(disks), "unhealthy": unhealthy,
                "battery": power[0] if power else -1, "plugged": bool(power and power[1])}

    def microphone_state(self):
        """Whether Windows lets programs use a microphone and whether any capture device is present."""
        permission = self._permission()
        found = self._shell(MICROPHONE_SCRIPT).strip()
        devices = int(found) if found.isdigit() else 0
        said = (f"Windows microphone access is {permission}; " if permission != "unknown"
                else "I could not read Windows' microphone access setting; ") + (
            f"{plural(devices, 'microphone')} connected." if devices else "no microphone is connected.")
        return {**reply(said), "permission": permission, "devices": devices}

    def renew_network_address(self):
        """Asks the router for a fresh address, which can bring back a connection that has a stale one."""
        done = self._renew()
        if getattr(done, "returncode", 1) == 0:
            return reply("Asked the router for a fresh address.")
        return no("Windows could not renew the network address.")

    def tools(self):
        return {
            "dns_check": Tool("Check that website names resolve to addresses, and whether the internet answers "
                              "without them; changes nothing.", self.dns_check, {"host": S}),
            "gateway_check": Tool("Check that the router answers; changes nothing.", self.gateway_check, {}),
            "proxy_state": Tool("Say whether a Windows or browser proxy is set; changes nothing.", self.proxy_state,
                                {"browser": S}),
            "app_crashes": Tool("Count the recent crashes and freezes Windows logged for a program; changes "
                                "nothing.", self.app_crashes, {"name": S, "days": "integer"}, ("name",)),
            "system_load": Tool("Processor and memory use, free disk space and days since the last restart as "
                                "numbers; changes nothing.", self.system_load, {}),
            "hardware_health": Tool("Drive health as Windows reports it and the battery level; changes nothing.",
                                    self.hardware_health, {}),
            "microphone_state": Tool("Whether Windows allows microphone access and a microphone is connected; "
                                     "changes nothing.", self.microphone_state, {}),
            "renew_network_address": Tool("Ask the router for a fresh network address.", self.renew_network_address,
                                          {}, (), True),
        }
