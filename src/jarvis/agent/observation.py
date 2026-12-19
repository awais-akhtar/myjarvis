"""Snapshots of the desktop used to judge what a step changed."""
from dataclasses import dataclass

from ..models.types import Call
from .dialogs import BLOCKING_SCREEN, CREDENTIAL_SCREEN, Screen

MAX_LISTED_WINDOWS = 15
PROTECTED_DESKTOP_MARKER = "protected desktop"
# Containers that can hold a modal screen inside an application window.
DIALOG_CONTROL_TYPES = {"Window", "Pane", "Dialog"}


@dataclass(frozen=True)
class Observation:
    active_title: str
    active_handle: int | None
    windows: dict
    blocking: tuple = ()

    def handoff_screen(self) -> str | None:
        """Name of a blocking screen that Jarvis must leave to the user, if any."""
        return next((s.name for s in self.blocking if CREDENTIAL_SCREEN.search(s.name)), None)

    def describe(self) -> str:
        titles = list(self.windows.values())[:MAX_LISTED_WINDOWS]
        blocked = f" Blocking screens: {[s.name for s in self.blocking]}." if self.blocking else ""
        return (f"Foreground window: {self.active_title!r} (handle {self.active_handle}). "
                f"Open windows: {titles}.{blocked}")

    def focus_note(self, expected_handle) -> str | None:
        """A warning when the foreground window is not the one the last step targeted."""
        if not expected_handle or self.active_handle == expected_handle:
            return None
        return f"Focus moved to {self.active_title!r}. Refocus the target window before acting on it."

    def appeared_since(self, earlier: "Observation | None") -> list[str]:
        """Titles of windows that exist now but did not in ``earlier``."""
        known = earlier.windows if earlier else {}
        return [title for handle, title in self.windows.items() if handle not in known]


def observe(agent):
    """Return ``(observation, error)``; exactly one of them is None."""
    active = agent.execute(Call("observe", "active_window", {}))
    windows = agent.execute(Call("observe", "list_windows", {}))
    for result in (active, windows):
        if isinstance(result, dict) and "error" in result:
            return None, result["error"]
    if not isinstance(active, dict) or not isinstance(windows, list):
        return None, "Desktop state is unavailable."
    title, handle = active.get("title", ""), active.get("handle")
    popups = [Screen(w["title"], w["handle"]) for w in windows if "owner" in w]
    return Observation(title, handle, {w["handle"]: w["title"] for w in windows},
                       tuple(dict.fromkeys(popups + _blocking_screens(agent, handle)))), None


def _blocking_screens(agent, handle) -> list[Screen]:
    """Modal screens drawn inside the window ``handle``, which the window list cannot show."""
    if not (isinstance(handle, int) and handle):
        return []
    observed = agent.execute(Call("observe", "inspect_window", {"handle": handle}))
    controls = observed.get("controls", []) if isinstance(observed, dict) else []
    return [Screen(c["name"], handle) for c in controls
            if c.get("type") in DIALOG_CONTROL_TYPES and BLOCKING_SCREEN.search(c.get("name", ""))]


def requires_manual_handoff(error: str | None) -> bool:
    """Whether Windows has switched to a screen that only the user may operate."""
    return bool(error) and PROTECTED_DESKTOP_MARKER in error
