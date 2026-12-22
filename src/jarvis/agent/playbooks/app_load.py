"""A program that is slow, hogs the processor or memory, freezes, or keeps crashing: any program, found by name."""
import math
import re

from ...tools.skills_system import executable_name
from ..diagnosis import Cause, Declined, Fix, Playbook, Probe, Verdict
from ..outcomes import was_refused

HEAVY_MB, BIG_MB = 1500, 800  # memory a program may use before it is a likely cause, and before it is a possible one
HEAVY_CPU, BIG_CPU = 30.0, 15.0  # percent of all processors
MACHINE = (r"(?<![\w'])(?!(?:my |the )?(?:computer|pc|laptop|windows|system|machine|internet|network|wi-?fi|phone|"
           r"everything)\b)")
_NAME = r"(?:my |the )?(?P<subject>[\w][\w .+()-]{1,40}?)"
_VERY = r"(?:very |really |so |too |extremely )?"

TRIGGERS = (
    re.compile(rf"{MACHINE}{_NAME} (?:is |has been |keeps |seems |got |has gotten |has become )?{_VERY}"
               r"(?:slow|laggy|lagging|sluggish|crawling|using too much (?:memory|ram|cpu|processor)|"
               r"eating (?:all )?(?:my )?(?:memory|ram|cpu)|hogging)", re.I),
    re.compile(rf"{MACHINE}{_NAME} (?:keeps|keep) (?:crashing|freezing|closing|quitting|hanging|restarting)", re.I),
    re.compile(rf"{MACHINE}{_NAME} crashes (?:a lot|often|every time|constantly|again and again)", re.I),
)

PROGRAMS = Probe("programs", "top_programs", lambda case: {"name": case.subject})
HEALTH = Probe("health", "application_health", lambda case: {"name": case.subject})
PROBES = (PROGRAMS, HEALTH, Probe("crashes", "app_crashes", lambda case: {"name": case.subject, "days": 14}))


def _mine(case) -> dict:
    """What top_programs measured for this program, summed over its processes."""
    programs = case.fact("programs", "programs")
    if not isinstance(programs, dict):
        return {}
    sample = programs.get(executable_name(case.subject).removesuffix(".exe"))
    if isinstance(sample, dict) and all(type(v) in (int, float) and math.isfinite(v) and v >= 0
                                        for v in (sample.get("bytes"), sample.get("cpu"))):
        return sample
    return {}


def _mb(case) -> float:
    return _mine(case).get("bytes", 0) / 1024 ** 2


def _cpu(case) -> float:
    return _mine(case).get("cpu", 0.0)


def _trouble(case) -> int:
    return case.fact("crashes", "crashes", 0) + case.fact("crashes", "hangs", 0)


def _heavy_memory(case) -> float:
    return 4.0 if _mb(case) >= HEAVY_MB else 2.0 if _mb(case) >= BIG_MB else 0.0


def _heavy_cpu(case) -> float:
    return 4.0 if _cpu(case) >= HEAVY_CPU else 2.0 if _cpu(case) >= BIG_CPU else 0.0


def _hung(case) -> float:
    return 6.0 if case.fact("health", "status") == "hung" else 0.0


def _crashing(case) -> float:
    return 4.0 if _trouble(case) >= 2 else 1.0 if _trouble(case) == 1 else 0.0


def _wait(case) -> str:
    done, report = case.hand_over(f"hung:{case.subject}")
    return report if done else ""


def _restart(case) -> str:
    done, report = case.hand_over(f"restart:{case.subject}")
    if not done and was_refused(report):
        raise Declined(report)
    case.notes["restarted"] = done
    return report if done else ""


def verify(case) -> Verdict:
    """Measure the program again: responding, and no longer heavy. Crashes in the log cannot be measured away."""
    for probe in (PROGRAMS, HEALTH):
        case.read(probe)
    name = case.subject
    status = case.fact("health", "status", "unknown")
    if status == "hung":
        return Verdict(False, f"{name} is still not responding.")
    if status == "absent":
        return Verdict(None, f"{name} is not running in a visible window.", blocked=True)
    if status not in ("visible", "minimized", "offscreen"):
        return Verdict(None, f"I cannot identify one responsive {name} window ({status}).", blocked=True)
    if not _mine(case):
        return Verdict(None, f"I could not measure CPU and memory for {name}.", blocked=True)
    if _mb(case) >= BIG_MB or _cpu(case) >= BIG_CPU:
        return Verdict(False, f"{name} uses {_mb(case):.0f} MB and {_cpu(case):.0f} percent of the processor.")
    now = f"{name} uses {_mb(case):.0f} MB and {_cpu(case):.0f} percent of the processor and responds."
    if _trouble(case) >= 2:
        return Verdict(None if case.notes.get("restarted") else False,
                       now + f" Windows logged {_trouble(case)} crashes or freezes lately; one that happens now and "
                       "then cannot be measured in one sitting.")
    return Verdict(True, now)


PLAYBOOK = Playbook(
    key="app_load", title="A program that is slow, heavy or unstable", triggers=TRIGGERS, probes=PROBES,
    causes=(
        Cause("hung", "the program is not responding", _hung),
        Cause("heavy_memory", "the program has grown very large in memory", _heavy_memory),
        Cause("heavy_cpu", "the program is using a lot of the processor", _heavy_cpu),
        Cause("crashing", "the program keeps crashing", _crashing),
    ),
    fixes=(
        Fix("wait_for_app", "hung", "waited for the program to answer", _wait),
        Fix("restart_app", "hung", "closed and reopened the program", _restart),
        Fix("restart_app", "heavy_memory", "closed and reopened the program to free its memory", _restart),
        Fix("restart_app", "heavy_cpu", "closed and reopened the program", _restart),
        Fix("restart_app", "crashing", "closed and reopened the program", _restart),
    ),
    verify=verify, settle=3.0,
    advice={
        "crashing": "Update or reinstall the program; the crash log names the part that failed.",
    },
)
