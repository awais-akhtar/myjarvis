"""A microphone that nothing can hear: Windows' privacy switch, a missing device, or a device with no signal."""
import re

from ..diagnosis import Cause, Playbook, Probe, Verdict

_APP = r"(?: (?:in|on|with|for) (?P<subject>[\w][\w .+()-]{1,40}))?$"
TRIGGERS = (
    re.compile(rf"(?:my |the )?(?:mic|microphone)(?: input)? (?:is |isn't |is not |doesn't |does not |stopped |won't )?"
               rf"(?:working|work|recording|picking up|muted|dead|silent|not working|not recording){_APP}", re.I),
    re.compile(rf"(?:(?:nobody|no one) can|(?:people|they|everyone|others|anyone) (?:can't|cannot|can not|couldn't)) "
               rf"hear me{_APP}", re.I),
    re.compile(rf"(?:my )?(?:mic|microphone) (?:has )?no (?:sound|signal|input){_APP}", re.I),
)

PROBES = (Probe("state", "microphone_state"), Probe("signal", "self_check", lambda case: {"only": "microphone"}))


def _signal_failed(case) -> bool:
    return any(row.get("status") == "fail" for row in case.fact("signal", "results", []))


def _blocked(case) -> float:
    return 6.0 if case.fact("state", "permission") == "deny" else 0.0


def _missing(case) -> float:
    return 6.0 if case.fact("state", "devices", 1) == 0 else 0.0


def _silent(case) -> float:
    return 3.0 if _signal_failed(case) and not (_blocked(case) or _missing(case)) else 0.0


def _app_side(case) -> float:
    return 2.0 if case.subject and not (_blocked(case) or _missing(case) or _signal_failed(case)) else 0.0


def verify(case) -> Verdict:
    for probe in PROBES:
        case.read(probe)
    if _blocked(case) or _missing(case) or _signal_failed(case):
        return Verdict(False, case.fact("state", "say", "The microphone is not available."))
    return Verdict(True, "Windows allows the microphone, a device is connected and it opened.")


PLAYBOOK = Playbook(
    key="microphone", title="A microphone nobody can hear", triggers=TRIGGERS, probes=PROBES,
    causes=(
        Cause("blocked", "Windows is blocking microphone access", _blocked),
        Cause("missing", "no microphone is connected", _missing),
        Cause("silent", "the microphone is connected but gave no signal", _silent),
        Cause("app_side", "Windows allows the microphone, so the program's own input setting is the likely fault",
              _app_side),
    ),
    fixes=(),
    verify=verify,
    advice={
        "blocked": "Turn on Settings, Privacy and security, Microphone, Let apps access your microphone. "
                   "I will not change a privacy setting myself.",
        "missing": "Plug the microphone in or pair it, then ask me again.",
        "silent": "Check the microphone's mute switch and pick it as the input device in Settings, System, Sound.",
        "app_side": "In the program's own audio settings, pick this microphone as the input and turn its mute off.",
    },
)
