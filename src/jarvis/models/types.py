"""Value types exchanged between the agent loop and model providers."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Call:
    id: str
    name: str
    arguments: dict


@dataclass
class Reply:
    text: str
    calls: list[Call]


def require_arguments(value) -> dict:
    """Return tool arguments, rejecting anything that is not a JSON object."""
    if not isinstance(value, dict):
        raise ValueError("Tool arguments must be an object")
    return value
