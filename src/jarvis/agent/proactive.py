"""Opt-in, rate-limited notices about the machine and the person's habits. They only inform; they never act.

Rules run on a slow tick (default 30 s). Each rule has a cooldown (default 2 h) and all rules share a cap of
4 notices per day, so a flapping condition cannot nag. State (on/off, last notice per rule, day count) is kept in
``data_dir/proactive.json`` so a restart does not reset the limits. Off by default, and habits (habits.py) are only
recorded while the tips are on. Reminders and timers are not
rules here, and pending Windows updates are skipped because there is no reliable local signal for them.
"""
import contextlib
import ctypes
import json
import shutil
import threading
from datetime import datetime, timedelta
from pathlib import Path

from ..util.idle import idle_seconds
from .habits import Habits, opened

COOLDOWN = timedelta(hours=2)
DAILY_CAP = 4
TICK_SECONDS = 30
QUIET_SECONDS = 5  # a tip waits until the person has paused this long, so it never lands mid-sentence
BATTERY_LIMIT = 15
DISK_LIMIT_GB = 5


def battery() -> tuple[int, bool] | None:
    """(percent, plugged in), or None when there is no battery or it cannot be read."""
    try:
        import psutil
        info = psutil.sensors_battery()
        return (int(info.percent), bool(info.power_plugged)) if info else None
    except Exception:
        pass

    class Status(ctypes.Structure):
        _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte),
                    ("saver", ctypes.c_ubyte), ("life", ctypes.c_ulong), ("full", ctypes.c_ulong)]
    try:
        status = Status()
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)) or status.flag & 128 \
                or status.percent > 100:
            return None
        return status.percent, status.ac == 1
    except Exception:
        return None


def pressure(interval=None):
    import psutil
    return {"cpu": psutil.cpu_percent(interval=interval), "ram": psutil.virtual_memory().percent}


def disk_free_gb(drive: str = "C:\\") -> float | None:
    try:
        return shutil.disk_usage(drive).free / 1024 ** 3
    except OSError:
        return None


class Proactive:
    def __init__(self, notify, clock=datetime.now, directory: Path | None = None, probes=None, idle=idle_seconds):
        self._notify, self._clock, self._idle = notify, clock, idle
        self._path = Path(directory) / "proactive.json" if directory else None
        self._probes = probes or {"battery": battery, "disk": disk_free_gb, "pressure": pressure}
        self._busy = {"cpu": 0, "ram": 0}
        self.enabled, self._last, self._day, self._count = False, {}, "", 0
        self.habits, self._lock = Habits(), threading.RLock()
        try:
            data = json.loads(self._path.read_text(encoding="utf-8")) if self._path else {}
            self.enabled = bool(data.get("enabled"))
            self._last = {k: datetime.fromisoformat(v) for k, v in data.get("last", {}).items()}
            self._day, self._count = data.get("day", ""), int(data.get("count", 0))
            self.habits = Habits(data.get("habits"))
        except (OSError, ValueError, TypeError):
            pass

    def _save(self):
        if self._path:
            with self._lock:  # the tick thread and the agent both save
                self._path.parent.mkdir(parents=True, exist_ok=True)
                self._path.write_text(json.dumps({
                    "enabled": self.enabled, "last": {k: v.isoformat() for k, v in self._last.items()},
                    "day": self._day, "count": self._count, "habits": self.habits.saved()}), encoding="utf-8")

    def note(self, tool: str, arguments: dict):
        """Count an app or website the person opened, while the tips are on."""
        if self.enabled and (name := opened(tool, arguments)):
            with self._lock:
                self.habits.add(name, self._clock())
                self._save()

    def proactive_tips(self, action: str = "status"):
        """Turn the tips on or off, say what is on or usual now, or forget habits."""
        if action == "usual":
            with self._lock:
                names = self.habits.usual(self._clock())
            if names:
                return {"summary": f"Around this time you usually open {', '.join(names[:3])}."}
            why = "" if self.enabled else " I only learn habits while proactive tips are on."
            return {"summary": "I know no habit for this time of day that you have not already started." + why}
        if action == "forget":
            with self._lock:
                self.habits = Habits()
                self._save()
            return {"summary": "I forgot which apps and websites you usually open."}
        if action in ("on", "off"):
            self.enabled = action == "on"
            self._busy = dict.fromkeys(self._busy, 0)
            self._save()
        elif action != "status":
            raise ValueError("Action must be on, off, status, usual or forget")
        rules = (f"battery under {BATTERY_LIMIT}%, disk under {DISK_LIMIT_GB} GB, sustained CPU or memory pressure "
                 "and apps or websites you usually open at this hour")
        return {"summary": f"Proactive tips are {'on' if self.enabled else 'off'}. Rules: {rules}. "
                           f"At most {DAILY_CAP} a day, each at most every 2 hours."}

    def _due(self):
        with self._lock:
            usual = self.habits.usual(self._clock())
        if usual:
            yield "habit", f"You usually open {usual[0]} around now. Say open {usual[0]} if you want it."
        if (power := self._probes["battery"]()) and power[0] < BATTERY_LIMIT and not power[1]:
            yield "battery", f"Battery is at {power[0]} percent and not charging."
        if (free := self._probes["disk"]()) is not None and free < DISK_LIMIT_GB:
            yield "disk", f"Only {free:.1f} gigabytes are free on C."
        if "pressure" in self._probes:
            sample = self._probes["pressure"]()
            for key, label in (("cpu", "CPU"), ("ram", "Memory")):
                self._busy[key] = self._busy[key] + 1 if sample[key] >= 90 else 0
                if self._busy[key] >= 3:
                    yield key, f"{label} usage reached 90% or more in three consecutive checks."

    def tick(self) -> list[str]:
        """Evaluate the rules once; return the messages sent."""
        if not self.enabled or self._idle() < QUIET_SECONDS:
            return []
        now, sent = self._clock(), []
        if self._day != now.date().isoformat():
            self._day, self._count = now.date().isoformat(), 0
        for rule, message in self._due():
            if self._count >= DAILY_CAP:
                break
            if rule in self._last and now - self._last[rule] < COOLDOWN:
                continue
            self._last[rule], self._count = now, self._count + 1
            self._notify(message)
            sent.append(message)
        if sent:
            self._save()
        return sent

    def run(self, stop: threading.Event, interval: float = TICK_SECONDS):
        """Tick until ``stop`` is set; meant for a daemon thread."""
        while not stop.wait(interval):
            with contextlib.suppress(Exception):  # a failing probe must never take the app down
                self.tick()
