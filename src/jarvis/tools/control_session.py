"""Snapshot-scoped Windows UI Automation targets."""
import time
from dataclasses import dataclass
from uuid import uuid4

# Kinds that cannot be pressed, selected or toggled; same-named labels and containers are ignored for those actions.
NON_INTERACTIVE_KINDS = {"Text", "Group", "Pane", "Custom", "ToolBar", "TitleBar", "Window", "Document"}
POINTER_ACTIONS = {"invoke", "select", "toggle", "set_text", "expand", "collapse"}
MAX_CONTROLS = 180
SEARCH_LIMIT = 1000


def fits_action(action: str, kind: str) -> bool:
    """Whether a control of ``kind`` can sensibly receive ``action``."""
    if action == "set_text":
        return kind == "Edit"
    if action == "focus":
        return True
    return kind not in NON_INTERACTIVE_KINDS


@dataclass
class Target:
    wrapper: object
    handle: int
    runtime_id: tuple
    name: str
    kind: str
    password: bool


class ControlSession:
    """Resolve actions against the most recent observed control tree."""

    def __init__(self):
        self.targets = {}
        self.routine_enabled = False
        self.pointer = None  # callable(x, y) that glides the visible pointer; None leaves the mouse alone
        self.highlight = None  # callable(left, top, right, bottom, name) that outlines the control about to be used

    def requires_named_approval(self, arguments):
        if not self.routine_enabled:
            return True
        name = arguments.get("name", "").casefold()
        action = arguments.get("action")
        if action == "set_text" and name in {"search", "find", "search box"}:
            return False
        if action == "invoke" and name in {"search", "find", "back", "previous"}:
            return False
        return not (action in {"focus", "expand", "collapse"} and name)

    def act_named(self, handle: int, name: str, action: str, text: str = "", within: str = ""):
        """Act on the one control called ``name``, optionally searching only inside the container ``within``.

        Same-named controls of a kind that cannot take the action are ignored, so a text label never
        competes with its edit field. Inside ``within``, identical buttons are equivalent and the first is used.
        """
        action = {"click": "invoke", "type": "set_text"}.get(action, action)
        observation = self._observe_scoped(handle, name, within)
        matches = [c for c in observation["controls"] if c["name"].casefold() == name.casefold()]
        matches = [c for c in matches if fits_action(action, c["type"])] or matches
        if within and matches:
            matches = matches[:1]
        if len(matches) != 1:
            scope = f" inside {within!r}" if within else ""
            raise ValueError(f"Expected one control named {name!r}{scope}; found {len(matches)}")
        return self.act(matches[0]["ref"], action, text)

    def _observe_scoped(self, handle: int, query: str, within: str):
        if not within:
            return self.observe(handle, query)
        outer = self.observe(handle, within)
        containers = [c for c in outer["controls"] if c["name"].casefold() == within.casefold()]
        if containers:
            root = self.targets[containers[0]["ref"]].wrapper
        elif outer["title"].casefold() == within.casefold():
            root = self._window(handle)  # the dialog is itself the window being searched
        else:
            raise ValueError(f"No container named {within!r} was found")
        return {"handle": handle, "title": outer["title"], "controls": self._collect(root, handle, query)}

    def inspect(self, handle: int, query: str = "", within: str = ""):
        """Observe a window, or only the container called ``within`` inside it."""
        return self._observe_scoped(handle, query, within)

    def observe(self, handle: int, query: str = ""):
        # UI Automation providers can briefly fail while a window changes focus.
        for attempt in range(3):
            try:
                return self._observe(handle, query)
            except Exception:
                if attempt == 2:
                    raise
                time.sleep(0.15 * (attempt + 1))

    def _observe(self, handle: int, query: str = ""):
        from .desktop_access import require_interactive_desktop
        require_interactive_desktop()
        window = self._window(handle)
        controls = self._collect(window, handle, query)
        return {"handle": handle, "title": window.window_text(), "controls": controls}

    @staticmethod
    def _window(handle: int):
        from pywinauto import Desktop
        return Desktop(backend="uia").window(handle=handle)

    def _collect(self, root, handle: int, query: str):
        """Register the visible controls under ``root`` as the current action targets."""
        revision = uuid4().hex[:8]
        targets = {}
        controls = []
        for wrapper in root.descendants()[:SEARCH_LIMIT if query else MAX_CONTROLS]:
            try:
                info = wrapper.element_info
                if not wrapper.is_visible():
                    continue
                element = info.element
                runtime_id = tuple(element.GetRuntimeId() or ())
                if not runtime_id:
                    continue
                name = info.name or ""
                kind = info.control_type or ""
                if query and query.casefold() not in name.casefold():
                    continue
                password = bool(element.CurrentIsPassword)
                if not name and kind not in {"Edit", "Button", "CheckBox", "ComboBox"}:
                    continue
                ref = f"{revision}:{len(targets)}"
                targets[ref] = Target(wrapper, handle, runtime_id, name, kind, password)
                controls.append({"ref": ref, "name": name, "type": kind,
                                 "enabled": wrapper.is_enabled(), "password": password})
                if len(controls) >= MAX_CONTROLS:
                    break
            except Exception:
                continue
        self.targets = targets
        return controls

    def verify_text(self, handle: int, text: str):
        """Check visible result labels, excluding editable fields and passwords."""
        if not text.strip():
            raise ValueError("Expected result text cannot be empty.")
        deadline = time.monotonic() + 3
        while True:
            observation = self.observe(handle, text)
            matched = any(c["type"] == "Text" and not c["password"]
                          and text.casefold() in c["name"].casefold()
                          for c in observation["controls"])
            if matched or time.monotonic() >= deadline:
                return {"handle": handle, "verified": matched}
            time.sleep(0.15)

    def act(self, ref: str, action: str, text: str = ""):
        target = self.targets.get(ref)
        if target is None:
            raise ValueError("Control reference expired. Observe the window again.")
        wrapper = target.wrapper
        try:
            current = tuple(wrapper.element_info.element.GetRuntimeId() or ())
            if (current != target.runtime_id or not wrapper.is_visible() or not wrapper.is_enabled()
                    or wrapper.element_info.element.CurrentIsPassword):
                raise ValueError("Control changed. Observe the window again.")
        except (AttributeError, RuntimeError, OSError) as exc:
            raise ValueError("Control is no longer available. Observe the window again.") from exc
        if target.password:
            raise ValueError("Password controls require manual entry.")
        if action in POINTER_ACTIONS:
            self._show_pointer(target)
        previous_state = None
        if action == "toggle":
            previous_state = wrapper.get_toggle_state()
        if action == "focus":
            wrapper.set_focus()
        elif action == "invoke":
            try:
                wrapper.invoke()
            except Exception as exc:
                from pywinauto.uia_defines import NoPatternInterfaceError
                if not isinstance(exc, NoPatternInterfaceError):
                    raise
                self._click_visible(target)
        elif action == "select":
            wrapper.select()
        elif action == "toggle":
            wrapper.toggle()
        elif action == "expand":
            wrapper.expand()
        elif action == "collapse":
            wrapper.collapse()
        elif action == "set_text":
            if target.kind != "Edit":
                raise ValueError("Text entry requires an edit control.")
            wrapper.set_edit_text(text)
        else:
            raise ValueError("Unsupported control action.")
        result = {"performed": action, "target": target.name, "say": f"Done: {action.replace('_', ' ')} {target.name}."}
        if action in {"toggle", "select", "expand", "collapse"}:
            deadline = time.monotonic() + 0.6
            while True:
                try:
                    if action == "toggle":
                        verified = wrapper.get_toggle_state() != previous_state
                    elif action == "select":
                        verified = wrapper.is_selected()
                    else:
                        verified = wrapper.is_expanded() == (action == "expand")
                except Exception:
                    verified = False
                if verified or time.monotonic() >= deadline:
                    result["state_verified"] = verified
                    break
                time.sleep(0.05)
        if action == "set_text":
            try:
                result["value_verified"] = wrapper.get_value() == text
            except Exception:
                result["value_verified"] = False
        self.targets = {}
        try:
            result["observed"] = self.observe(target.handle)
        except Exception as exc:
            result["observation_error"] = str(exc)[:300]
        return result

    def _show_pointer(self, target):
        """Let a person watch where Jarvis is about to act. Purely cosmetic, so any failure is ignored."""
        if self.pointer is None:
            return
        try:
            rect = target.wrapper.rectangle()
            if rect.width() > 0 and rect.height() > 0:
                if self.highlight is not None:
                    self.highlight(rect.left, rect.top, rect.right, rect.bottom, target.name)
                self.pointer((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2)
        except (AttributeError, OSError, ValueError, RuntimeError, TypeError):
            pass

    @staticmethod
    def _click_visible(target):
        """Click a UIA control only when it owns the foreground hit target."""
        from pywinauto import Desktop

        from . import desktop
        desktop.window_action(target.handle, "focus")
        rect = target.wrapper.rectangle()
        if rect.width() <= 0 or rect.height() <= 0:
            raise ValueError("Control has no clickable area.")
        x, y = (rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2
        hit = Desktop(backend="uia").from_point(x, y)
        for _ in range(6):
            if tuple(hit.element_info.element.GetRuntimeId() or ()) == target.runtime_id:
                target.wrapper.click_input(coords=(x - rect.left, y - rect.top))
                return
            hit = hit.parent()
            if hit is None:
                break
        raise ValueError("Another control covers the requested target.")
