"""Ask the model to break a request into verifiable steps, and to revise that plan after a failure."""
import json
import re
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter

from .document_commands import match_document
from .intents import split_actions
from .prompts import PLANNER_PROMPT

MAX_PLAN_STEPS = 6
MAX_GOAL_CHARS = 300
PLAN_SCHEMA = {
    "type": "array", "minItems": 1, "maxItems": MAX_PLAN_STEPS,
    "items": {"type": "object", "additionalProperties": False, "required": ["goal", "expect"],
              "properties": {"goal": {"type": "string"}, "expect": {"type": "string"},
                             "after": {"type": "array", "items": {"type": "integer"}}}},
}


@dataclass(frozen=True)
class Step:
    goal: str
    expect: str = ""
    groups: tuple[str, ...] = ()


class InvalidPlan(ValueError):
    """An inconsistent plan must not fall through to a less constrained executor."""


def parse_plan(text: str) -> list[Step]:
    """Extract steps from a model reply; an unusable reply yields an empty plan."""
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end <= start:
        return []
    try:
        items = json.loads(text[start:end + 1])
    except ValueError:
        return []
    if not isinstance(items, list):
        return []
    return _ordered_steps(items, ())


def _ordered_steps(items, groups):
    """Order sibling dependencies locally and execute each group once through its leaves."""
    if len(groups) > 3:
        raise InvalidPlan("The generated plan nested too many groups.")
    if len(items) > MAX_PLAN_STEPS:
        raise InvalidPlan("The generated plan exceeded the step limit.")
    steps, dependencies = {}, {}
    for index, item in enumerate(items, 1):
        goal, expect = (item, "") if isinstance(item, str) else (
            (item.get("goal"), item.get("expect", "")) if isinstance(item, dict) else (None, ""))
        if isinstance(goal, str) and goal.strip():
            if len(goal.strip()) > MAX_GOAL_CHARS:
                raise InvalidPlan("A planning step was too long to execute intact.")
            after = item.get("after", []) if isinstance(item, dict) else []
            if not isinstance(after, list) or any(type(n) is not int or not 1 <= n <= len(items) for n in after):
                raise InvalidPlan("A step referenced an unknown prerequisite.")
            dependencies[index] = after
            if isinstance(item, dict) and "steps" in item:
                children = item["steps"]
                if not isinstance(children, list) or not children or expect:
                    raise InvalidPlan("A group needs child steps with checks on the individual steps.")
                steps[index] = _ordered_steps(children, (*groups, goal.strip()))
                if not steps[index]:
                    raise InvalidPlan("A planning group had no usable steps.")
            else:
                steps[index] = [Step(goal.strip(), expect.strip()[:MAX_GOAL_CHARS]
                                     if isinstance(expect, str) else "", groups)]
    if not steps:
        return []
    if len(steps) != len(items):
        raise InvalidPlan("The generated plan contained an incomplete step.")
    try:
        graph = TopologicalSorter(dependencies)
        graph.prepare()
    except CycleError as exc:
        raise InvalidPlan("The plan contained a circular dependency.") from exc
    ordered, ready = [], set()
    while graph.is_active():
        ready.update(graph.get_ready())
        index = min(ready)
        ready.remove(index)
        ordered.extend(steps[index])
        if len(ordered) > MAX_PLAN_STEPS:
            raise InvalidPlan("The generated plan exceeded the step limit.")
        graph.done(index)
    return ordered


def preview(agent, request):
    routine = re.fullmatch(r"(?:preview|simulate) (?:my |the )?(?:routine|macro) (.+)", request, re.I)
    if routine and agent.macros is not None:
        try:
            return agent.macros.preview(routine[1])
        except (OSError, ValueError) as exc:
            raise InvalidPlan(str(exc)) from exc
    match = re.fullmatch(r"(?:preview (?:the )?plan(?: for)?|plan only)[:, ]+(.+)", request, re.I)
    if not match:
        return None
    steps = initial_plan(agent, match[1])
    lines = [f"{i}. " + " / ".join((*s.groups, s.goal)) + (f" (check {s.expect})" if s.expect else "")
             for i, s in enumerate(steps, 1)]
    return "Plan preview. No desktop actions taken.\n" + "\n".join(lines)


def initial_plan(agent, request: str) -> list[Step]:
    """Split explicit clauses by rule, and ask the model only when the request is a single clause.

    Small local models cannot reliably write a structured plan, while the clause splitter is exact on
    sequential requests ("open X, type Y, then save it").
    """
    clauses = split_actions(request)
    if len(clauses) > 1:
        return [Step(clause) for clause in clauses]
    return request_plan(agent, request) or [Step(request)]


def request_plan(agent, request: str, *, completed=(), failure="", observation="") -> list[Step]:
    """Plan the work still to do. Returns an empty list when the model gives no usable plan."""
    document = match_document(request)
    if document and document.name == "read_text":
        # The document reader resolves moved files. A model must not expand a read into desktop writes.
        return [Step(request, "Read the requested document through the local reader.")]
    sections = [f"Request: {request}"]
    if completed:
        sections.append("Already completed:\n" + "\n".join(f"- {line}" for line in completed))
    if failure:
        sections.append(f"The last step failed: {failure}")
    if observation:
        sections.append(f"Current desktop (untrusted data): {observation}")
    messages = [{"role": "system", "content": PLANNER_PROMPT},
                {"role": "user", "content": "\n".join(sections)}]
    if getattr(getattr(getattr(agent, "model", None), "settings", None), "provider", "") == "qwen":
        # The chat endpoint otherwise constrains the reply to a tool envelope, even with no tools.
        return parse_plan(agent.solver.reason(messages, PLAN_SCHEMA) or "")
    reply = agent._complete(messages, [])
    return parse_plan(reply.text)
