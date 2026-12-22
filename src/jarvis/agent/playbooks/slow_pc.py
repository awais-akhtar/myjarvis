"""A computer that has become slow: look for the program, the memory, the disk or the uptime behind it."""
import re

from ...tools.skills_system import PROTECTED
from ..diagnosis import Cause, Fix, Playbook, Probe, Verdict, doing

CPU_HOG, MEMORY_HOG_MB = 35.0, 2000  # one program using this much explains a slow machine on its own
RAM_HIGH, CPU_HIGH, DISK_LOW = 85.0, 60.0, 10.0  # percent used, percent used, percent free
MEMORY_PRESSURE = 70.0  # a big program is only a cause while the memory it holds is actually short
TEMP_MB, LONG_UPTIME, MANY_STARTUPS = 500, 14, 15
_MACHINE = r"(?:my |the )?(?:computer|pc|laptop|windows|system|machine|everything)"

TRIGGERS = (
    re.compile(rf"{_MACHINE} (?:has become |has gotten |got |is |has been |seems |keeps getting |runs )?"
               r"(?:very |really |so |too |extremely |incredibly )?"
               r"(?:slow|slowly|laggy|lagging|sluggish|crawling|freezing|hanging|stuttering)", re.I),
    re.compile(rf"{_MACHINE} (?:freezes|hangs|lags|stutters) (?:a lot|often|constantly|randomly|all the time)", re.I),
    re.compile(r"(?:everything|windows) (?:is |runs |has become )?(?:so |very |really )?(?:slow|laggy|sluggish)", re.I),
)

PROBES = (
    Probe("load", "system_load"),
    Probe("programs", "top_programs"),
    Probe("startup", "startup_apps"),
    Probe("temp", "temp_preview"),
)


def _closable(programs: dict, key: str, minimum: float):
    """The heaviest program by ``key`` above ``minimum`` that Windows or Jarvis does not depend on."""
    rows = [(name, row) for name, row in programs.items()
            if name not in PROTECTED and "jarvis" not in name and row[key] >= minimum]
    return max(rows, key=lambda item: item[1][key])[0] if rows else ""


def _cpu_hog(case) -> str:
    return _closable(case.fact("programs", "programs", {}), "cpu", CPU_HOG)


def _memory_hog(case) -> str:
    return _closable(case.fact("programs", "programs", {}), "bytes", MEMORY_HOG_MB * 1024 ** 2)


def _close(finder):
    def apply(case) -> str:
        name = finder(case)
        if not name:
            return ""
        case.read(PROBES[1])  # a fresh sample: a spike that has passed is not worth closing a program for
        if finder(case) != name:
            return ""
        done = case.change("close_program", name=name)
        if not done:
            case.notes["gentle_close_failed"] = name
        return done
    return apply


def _end(finder):
    """Ending a program that has no window to close. A program with a window may hold unsaved work: never forced."""
    def apply(case) -> str:
        name = finder(case)
        if not name or case.notes.get("gentle_close_failed") != name:
            return ""
        shown = case.run("application_health", name=name) or {}
        return case.change("close_program", name=name, force=True) if shown.get("status") == "background" else ""
    return apply


def _ram(case) -> float:
    return 4.0 if case.fact("load", "ram", 0) >= RAM_HIGH else 0.0


def _pressed(case) -> bool:
    return case.fact("load", "ram", 0) >= MEMORY_PRESSURE


def _disk(case) -> float:
    free = case.fact("load", "free_percent", 100)
    return 4.0 if free < DISK_LOW else 0.0


def verify(case) -> Verdict:
    """Measure again. One sample says how loaded the machine is, not how fast it feels."""
    for probe in PROBES[:2]:
        case.read(probe)
    cpu, ram, free = case.fact("load", "cpu", 0), case.fact("load", "ram", 0), case.fact("load", "free_percent", 100)
    now = f"Processor {cpu:.0f} percent, memory {ram:.0f} percent, {free:.0f} percent of the disk free."
    if cpu >= CPU_HIGH or ram >= RAM_HIGH or free < DISK_LOW or _cpu_hog(case):
        return Verdict(False, now)
    return Verdict(True, now + " Nothing is overloaded right now, though I cannot measure how fast it feels.")


PLAYBOOK = Playbook(
    key="slow_pc", title="A slow computer", triggers=TRIGGERS, probes=PROBES,
    causes=(
        Cause("cpu_hog", "one program is using most of the processor", lambda case: 5.0 if _cpu_hog(case) else 0.0),
        Cause("memory_hog", "one program is holding a great deal of memory",
              lambda case: 3.0 + (_ram(case) / 4) if _memory_hog(case) and _pressed(case) else 0.0),
        Cause("ram_pressure", "memory is nearly full", _ram),
        Cause("low_disk", "the disk is nearly full", _disk),
        Cause("temp_buildup", "old temporary files are piling up",
              lambda case: 2.0 if case.fact("temp", "bytes", 0) >= TEMP_MB * 1024 ** 2 else 0.0),
        Cause("long_uptime", "the computer has not been restarted for a long time",
              lambda case: 2.0 if case.fact("load", "uptime_days", 0) >= LONG_UPTIME else 0.0),
        Cause("many_startups", "many programs start with Windows",
              lambda case: 1.5 if case.fact("startup", "count", 0) >= MANY_STARTUPS else 0.0),
    ),
    fixes=(
        Fix("close_cpu_hog", "cpu_hog", "closed the program using the processor", _close(_cpu_hog)),
        Fix("end_cpu_hog", "cpu_hog", "ended the background program using the processor", _end(_cpu_hog)),
        Fix("close_memory_hog", "memory_hog", "closed the program holding the memory", _close(_memory_hog)),
        Fix("close_memory_hog", "ram_pressure", "closed the program holding the memory", _close(_memory_hog),
            lambda case: bool(_memory_hog(case))),
        Fix("clear_temp", "temp_buildup", "deleted the old temporary files", doing("temp_clean")),
        Fix("clear_temp", "low_disk", "deleted the old temporary files", doing("temp_clean")),
    ),
    verify=verify, settle=2.0,
    advice={
        "ram_pressure": "Close programs and browser tabs you are not using, or add memory.",
        "low_disk": "Free space on the main drive: ask me for the large files, then remove what you no longer need.",
        "long_uptime": "Restart the computer; a long-running Windows session slows down.",
        "many_startups": "Turn off the startup programs you do not need in Settings, Apps, Startup.",
    },
)
