"""Ask the model to break a request into verifiable steps, and to revise that plan after a failure."""
import json
from dataclasses import dataclass

from .intents import split_actions
from .prompts import PLANNER_PROMPT

MAX_PLAN_STEPS = 6
MAX_GOAL_CHARS = 300


@dataclass(frozen=True)
class Step:
    goal: str
    expect: str = ""


def parse_plan(text: str) -> list[Step]:
    """Extract steps from a model reply; an unusable reply yields an empty plan."""
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end <= start:
        return []
    try:
        items = json.loads(text[start:end + 1])
    except ValueError:
        return []
    steps = []
    for item in items if isinstance(items, list) else []:
        goal, expect = (item, "") if isinstance(item, str) else (
            (item.get("goal"), item.get("expect", "")) if isinstance(item, dict) else (None, ""))
        if isinstance(goal, str) and goal.strip():
            steps.append(Step(goal.strip()[:MAX_GOAL_CHARS],
                              expect.strip()[:MAX_GOAL_CHARS] if isinstance(expect, str) else ""))
    return steps[:MAX_PLAN_STEPS]


def initial_plan(agent, request: str) -> list[Step]:
    """Split explicit clauses by rule, and ask the model only when the request is a single clause.

    Small local models cannot reliably write a structured plan, while the clause splitter is exact on
    sequential requests ("open X, type Y, then save it").
    """
    clauses = split_actions(request)
    if len(clauses) > 1:
        return [Step(clause) for clause in clauses][:MAX_PLAN_STEPS]
    return request_plan(agent, request) or [Step(request)]


def request_plan(agent, request: str, *, completed=(), failure="", observation="") -> list[Step]:
    """Plan the work still to do. Returns an empty list when the model gives no usable plan."""
    sections = [f"Request: {request}"]
    if completed:
        sections.append("Already completed:\n" + "\n".join(f"- {line}" for line in completed))
    if failure:
        sections.append(f"The last step failed: {failure}")
    if observation:
        sections.append(f"Current desktop (untrusted data): {observation}")
    messages = [{"role": "system", "content": PLANNER_PROMPT},
                {"role": "user", "content": "\n".join(sections)}]
    reply = agent._complete(messages, [])
    return parse_plan(reply.text)
