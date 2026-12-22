"""A user-set permission policy that can only make Jarvis MORE careful than its built-in approvals.

``check`` answers one question before a tool runs: does the policy add a restriction? It never removes one.
A tool that already needs approval keeps needing it whatever the policy says, because the loop still applies
``Tool.approval`` after this check. So "trusted-routine" is the same as "normal" here: it exists as a named tier
so the loop can offer routine shortcuts later, but it cannot silence a prompt today.

Stop (Ctrl+S, see ``agent/stop.py``) is separate and is never affected by this policy.
Settings live in ``data_dir/permissions.json``; a damaged file falls back to the defaults.
"""
import json
from dataclasses import dataclass
from pathlib import Path

from .everyday_tools import SAVES
from .intents import ACTION_TOOLS

TIERS = ("ask-everything", "normal", "trusted-routine")  # increasing trust
GROUPS = {"power controls": {"power", "lock_screen"},
          "file deletion": {"recycle_selected", "empty_recycle_bin", "macro_delete"}}
ALLOWED, NEEDS_APPROVAL, DENIED = "allowed", "needs_approval", "denied"


@dataclass(frozen=True)
class Decision:
    kind: str
    reason: str = ""


class PermissionPolicy:
    def __init__(self, directory: Path):
        self._path = Path(directory) / "permissions.json"
        self.tier, self.denied_apps, self.disabled = "normal", [], []
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            self.tier = data["tier"] if data.get("tier") in TIERS else "normal"
            self.denied_apps = [str(a).lower() for a in data.get("denied_apps", [])]
            self.disabled = [g for g in data.get("disabled", []) if g in GROUPS]
        except (OSError, ValueError, AttributeError):
            pass

    def _save(self):
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps({"tier": self.tier, "denied_apps": self.denied_apps,
                                          "disabled": self.disabled}), encoding="utf-8")

    def check(self, call, window_title: str = "") -> Decision:
        for group in self.disabled:
            if call.name in GROUPS[group]:
                return Decision(DENIED, f"{group} are turned off in your permissions")
        title = window_title.lower()
        for app in self.denied_apps:
            if title and app in title and call.name in ACTION_TOOLS:
                return Decision(DENIED, f"you told me never to touch {app}")
        if self.tier == "ask-everything" and (call.name in ACTION_TOOLS or call.name in SAVES):
            return Decision(NEEDS_APPROVAL, "your permissions ask before every action")
        return Decision(ALLOWED)

    def loosens(self, arguments: dict) -> bool:
        """True when the requested change removes a restriction, so the loop must ask the user first."""
        action, value = arguments.get("action", ""), arguments.get("value", "").lower().strip()
        if action == "tier":
            return value in TIERS and TIERS.index(value) > TIERS.index(self.tier)
        return action in ("allow_app", "enable")

    def permissions(self, action: str, value: str = ""):
        """Show or change the policy. Actions: show, tier, deny_app, allow_app, disable, enable."""
        value = value.lower().strip()
        if action == "tier":
            if value not in TIERS:
                raise ValueError("Tier must be ask-everything, normal or trusted-routine")
            self.tier = value
        elif action == "deny_app" and value:
            if value not in self.denied_apps:
                self.denied_apps.append(value)
        elif action == "allow_app" and value:
            self.denied_apps = [a for a in self.denied_apps if a != value]
        elif action in ("disable", "enable"):
            if value not in GROUPS:
                raise ValueError("Groups are: " + ", ".join(GROUPS))
            self.disabled = [g for g in self.disabled if g != value]
            if action == "disable":
                self.disabled.append(value)
        elif action != "show":
            raise ValueError("Unknown permissions action")
        if action != "show":
            self._save()
        return {"tier": self.tier, "never touch": self.denied_apps or "nothing", "disabled": self.disabled or "nothing"}
