"""One engine for every repair: look, rank the likely causes, fix the likeliest, check, and try the next if it failed.

A playbook is plain data for one kind of trouble: the questions to ask the machine (probes, each an ordinary read-only
tool), the causes the answers can point to and how strongly, the fixes that belong to each cause, and one check that
measures the trouble again. The engine does the rest the same way for all of them:

1. read every probe, then measure the trouble before touching anything, so "it works now" is never reported as a fix;
2. score each cause from what was seen, add what past repairs on this machine taught about its fixes, and drop the
   causes the evidence rules out;
3. try each fix of the likeliest cause, check after every one with a fresh measurement, and move to the next cause when
   a fix did not help, never trying the same fix twice;
4. stop at once when the person says stop or declines a step, and say so.

Every change goes through ``Agent.execute``, so approval, permissions, undo and the audit log apply exactly as to a
spoken command. Only a fresh measurement can make the report say "fixed".
"""
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import NamedTuple

from ..models.types import Call
from ..security.redaction import redact_text
from .outcomes import was_refused

MAX_FIXES = 4  # attempts in one repair, so a bad guess cannot go on forever
SETTLE_SCALE = 1.0  # multiplies every playbook's settle time; the tests set it to zero
LEARNED_WEIGHT = 1.5  # how far a fix's track record on this machine can move a cause up or down
CLEAR = 0.6  # a cause this far ahead of the rest is called likely; closer ones are only possible


class Result(NamedTuple):
    fixed: bool  # only true when a fresh measurement after a change said so
    report: str
    cause: str  # the key of the likeliest cause, or "" when none could be named


class Declined(Exception):
    """The person (or their permissions) said no, so no other way round it is tried."""


@dataclass(frozen=True)
class Verdict:
    """What a fresh measurement says: True fixed, False still broken, None cannot be told."""
    ok: bool | None
    say: str
    blocked: bool = False


@dataclass(frozen=True)
class Probe:
    key: str
    tool: str
    args: Callable[["Case"], dict] = lambda case: {}
    when: Callable[["Case"], bool] = lambda case: True


@dataclass(frozen=True)
class Cause:
    key: str
    label: str
    score: Callable[["Case"], float]  # how strongly the facts point here; zero or less rules it out


@dataclass(frozen=True)
class Fix:
    key: str
    cause: str
    label: str
    apply: Callable[["Case"], str]  # what was done, or "" when nothing could be; raises Declined on a refusal
    when: Callable[["Case"], bool] = lambda case: True


@dataclass(frozen=True)
class Playbook:
    key: str
    title: str
    triggers: tuple[re.Pattern, ...]  # a goal that matches one is this kind of trouble; (?P<subject>...) names the app
    probes: tuple[Probe, ...]
    causes: tuple[Cause, ...]
    fixes: tuple[Fix, ...]
    verify: Callable[["Case"], Verdict]
    advice: dict = field(default_factory=dict)  # cause key -> what to tell the person when no fix is safe to try
    settle: float = 1.0  # seconds a change needs to take effect before it is measured again


class Case:
    """The facts and the work of one repair."""

    def __init__(self, agent, playbook: Playbook, subject: str, goal: str, record, delegate=None):
        self.agent, self.playbook, self.subject, self.goal = agent, playbook, subject, goal
        self.record, self.delegate = record, delegate
        self.facts: dict[str, dict] = {}
        self.notes: dict = {}  # what the playbook itself wants to remember during the repair
        self.reuse = False  # true while the first check may use what the probes just read instead of reading again

    def run(self, tool: str, **args) -> dict | None:
        """One tool through the agent, so approval, permissions and undo apply. None when it gave nothing usable."""
        self.agent.stop.check()
        result = self.agent.execute(Call("repair", tool, args))
        self.agent.stop.check()
        if not isinstance(result, dict) or result.get("held"):
            return None
        if was_refused(str(result.get("error", ""))):
            raise Declined(str(result["error"]))
        return result

    def read(self, probe: Probe) -> dict | None:
        if self.reuse and probe.key in self.facts:
            return self.facts[probe.key]
        result = self.run(probe.tool, **probe.args(self))
        if result is not None and not result.get("error"):
            self.facts[probe.key] = result
            self.record(f"{probe.key}: {result.get('say', '')}"[:300])
        else:
            self.facts.pop(probe.key, None)
        return self.facts.get(probe.key)

    def fact(self, key: str, name: str, default=None):
        return self.facts.get(key, {}).get(name, default)

    def change(self, tool: str, **args) -> str:
        """A tool that changes something. What it said when it worked, "" when it did not."""
        result = self.run(tool, **args)
        if result is None or result.get("error") or result.get("verified") is False:
            self.record(f"{tool} did not work: {(result or {}).get('error') or (result or {}).get('say', '')}"[:300])
            return ""
        return str(result.get("say", "Done."))

    def hand_over(self, kind: str) -> tuple[bool, str]:
        """Run one of the older recovery kinds (restart an application, for example) as a step of this repair."""
        return self.delegate(kind, self.record) if self.delegate else (False, "That recovery is not available here.")


def _learned(case: Case, fix: Fix) -> float:
    """-0.5 to +0.5: how well this fix has worked on this machine before; zero until it has been tried a few times."""
    rate = case.agent.store.repair_rate(case.playbook.key, fix.key, case.subject)
    if rate is None and case.subject and case.playbook.key != "app_load":
        rate = case.agent.store.repair_rate(case.playbook.key, fix.key)
    return 0.0 if rate is None else rate - 0.5


def rank(case: Case) -> list[tuple[float, Cause]]:
    """The causes the facts support, strongest first, each lifted or lowered a little by what its fixes did before."""
    scored = []
    for cause in case.playbook.causes:
        score = cause.score(case)
        fixes = [f for f in case.playbook.fixes if f.cause == cause.key]
        if score > 0 and fixes:
            score += LEARNED_WEIGHT * max(_learned(case, f) for f in fixes)
        scored.append((score, cause))
    return sorted(scored, key=lambda pair: -pair[0])


def _confidence(ranked: list[tuple[float, Cause]]) -> str:
    live = [score for score, _ in ranked if score > 0]
    if not live:
        return "none"
    margin = live[0] - (live[1] if len(live) > 1 else 0)
    return "likely" if margin >= CLEAR * live[0] else "possible"


def _say_cause(ranked: list[tuple[float, Cause]]) -> str:
    live = [cause for score, cause in ranked if score > 0]
    if not live:
        return "I could not point to a cause."
    said = f"{_confidence(ranked).capitalize()} cause: {live[0].label}."
    if len(live) > 1:
        said += f" Also possible: {', '.join(cause.label for cause in live[1:3])}."
    return said


def run(agent, playbook: Playbook, subject: str, goal: str, record, delegate=None) -> Result:
    """Diagnose and repair one problem. The report says only what was seen and measured."""
    case = Case(agent, playbook, subject, redact_text(goal), record, delegate)
    try:
        for probe in playbook.probes:
            if probe.when(case):
                case.read(probe)
        case.reuse = True
        before = playbook.verify(case)
        case.reuse = False
        record(f"Before any change: {before.say}")
        if before.blocked:
            return Result(False, before.say + " I changed nothing.", "")
        if before.ok:
            return Result(False, f"I could not reproduce the problem: {before.say} I changed nothing. "
                                 "If it comes back, tell me what you see when it happens.", "")
        ranked = rank(case)
        record(_say_cause(ranked))
        top = next((cause.key for score, cause in ranked if score > 0), "")
        tried: list[str] = []
        attempted: set[str] = set()
        for score, cause in ranked:
            for fix in (f for f in playbook.fixes if score > 0 and f.cause == cause.key and f.when(case)):
                if fix.key in attempted:
                    continue
                if len(tried) >= MAX_FIXES:
                    return Result(False, _unresolved(case, ranked, tried), top)
                attempted.add(fix.key)
                record(f"Trying: {fix.label}.")
                if not fix.apply(case):  # it could not be done, which says nothing about whether it would have helped
                    tried.append(f"{fix.label} (could not be done)")
                    continue
                if agent.stop.event.wait(playbook.settle * SETTLE_SCALE):
                    raise InterruptedError("Stopped")
                outcome = playbook.verify(case)
                if outcome.ok is not None:
                    agent.store.record_repair(playbook.key, subject, cause.key, fix.key, outcome.ok)
                tried.append(f"{fix.label} ({'worked' if outcome.ok else 'did not help'})")
                record(f"{fix.label}: {outcome.say}")
                if outcome.ok:
                    return Result(True, f"Fixed. {_say_cause(ranked)} I {fix.label}. {outcome.say}", top)
                if outcome.ok is None:
                    return Result(False, f"I {fix.label}, but I cannot measure whether that fixed it. {outcome.say} "
                                         f"{_say_cause(ranked)}", top)
        return Result(False, _unresolved(case, ranked, tried), top)
    except Declined as refusal:
        agent.store.count("repair_declined")
        return Result(False, f"I stopped because a step was declined ({refusal}). Nothing further was changed.", "")


def _unresolved(case: Case, ranked: list[tuple[float, Cause]], tried: list[str]) -> str:
    said = [_say_cause(ranked)]
    if tried:
        said.append("Tried: " + "; ".join(tried) + ".")
    live = [cause for score, cause in ranked if score > 0]
    advice = [case.playbook.advice[c.key] for c in live if c.key in case.playbook.advice]
    if advice:
        said.append("What I would do next: " + advice[0])
    said.append("It is still not fixed.")
    return " ".join(said)


def classify(playbooks, goal: str) -> tuple[Playbook, str] | None:
    """The playbook whose trigger matches what the person said, and the program or thing it is about."""
    text = re.sub(r"^(?:please |can you |could you )?(?:fix|repair|solve|help me fix|help me with)\s+", "",
                  " ".join(goal.strip().rstrip(".?!").replace("’", "'").split()), flags=re.I)
    for playbook in playbooks:
        for trigger in playbook.triggers:
            if match := trigger.search(text):
                return playbook, (match.groupdict().get("subject") or "").strip()
    return None


def doing(tool: str, **args) -> Callable[[Case], str]:
    """A fix that is one tool call with fixed arguments."""
    return lambda case: case.change(tool, **args)
