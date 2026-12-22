"""Undo for the few changes Jarvis can reverse exactly, and honesty about the rest.

Before a tool runs, ``before`` reads the state it is about to change. Afterwards, ``record`` keeps a step that puts
that state back. Only changes that can be restored exactly are given a step: sound, brightness, the colour theme, a
window's size and position, the display mode, and an empty folder that Jarvis itself made. Changes that cannot be
reversed (saved files, closed windows, power, sent text) are remembered as such, so that "undo that" says so instead
of silently undoing something older or pretending to have worked. Nothing a user could lose is ever deleted.
"""
import ctypes
import threading
from collections import deque
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path
from typing import NamedTuple

from ..agent.everyday_tools import SAVES
from .skillpack import ACTIONS as SKILL_ACTIONS

HISTORY = 20
MAX_UNDO = 10
SKIP = object()  # the call changes nothing, so there is nothing to undo
VOLUME_KEYS = {"volumeup", "volumedown", "volumemute"}
REVERSIBLE_WINDOW_ACTIONS = {"minimize", "maximize", "restore"}
# State-changing tools with no exact reverse. Remembered, so that an undo does not skip past them.
IRREVERSIBLE = {
    "office_table": "a Word table was added", "office_slide": "a presentation was edited",
    "office_range": "a formula was inserted", "office_design": "Word styles were changed",
    "write_file": "a file was written", "file_task": "a file was changed", "save_document": "a file was saved",
    "save_page_text": "a file was saved", "make_pdf": "a file was made", "make_presentation": "a file was made",
    "make_document": "a file was made", "make_spreadsheet": "a file was made",
    "save_screenshot": "a picture was saved", "run_command": "a command was run", "power": "the power state changed",
    "lock_screen": "the screen was locked", "clipboard": "the clipboard was changed",
    **dict.fromkeys(SKILL_ACTIONS, "that skill changed something"),
    **dict.fromkeys(SAVES, "it was saved to your lists; say remove and the entry to take it out"),
    "input_action": "text was typed or clicked", "press_key": "keys were pressed",
    "control_action": "a control was used",
    "office_add_slide": "the open Office file was edited", "office_restyle": "the open Office file was edited",
    "office_add_text": "the open Office file was edited", "office_set_cell": "the open Office file was edited",
    "office_total": "the open Office file was edited", "office_chart": "the open Office file was edited",
    "office_save": "an Office file was saved", "radio": "a wireless switch changed",
    "office_format": "the open Office file was edited", "rename_selected": "a file was renamed",
    "recycle_selected": "something went to the Recycle Bin; restore it from there",
    "empty_recycle_bin": "the Recycle Bin was emptied", "sort_downloads": "Downloads was sorted; say 'undo the sort'",
    "fill_form": "a form was filled in", "close_popup": "a pop-up was closed", "mouse": "the mouse was clicked",
    "screen_click": "something was clicked", "locate_click": "something was clicked",
    "point_at": "something was clicked", "drag_text": "something was dragged",
    "click_number": "something was clicked",
    "edit_text": "text was edited; press Ctrl+Z in that window to take it back",
    "delete_typed": "the words I typed were erased", "save_file": "a file was saved",
    "steer_click": "something was clicked", "steer_pick": "something was clicked",
    "steer_this": "something was clicked",
    "steer_send": "a message was sent", "steer_reply": "a reply was typed and may have been sent",
    "steer_key": "keys were pressed", "steer_enter": "Enter was pressed",
}
SW_MAXIMIZE, SW_MINIMIZE = 3, 6


class Step(NamedTuple):
    label: str
    restore: Callable | None  # None means this change cannot be reversed
    reason: str = ""
    turn: int = 0  # which spoken order made the change, so that "undo all of that" can take a whole chain back


def _changes_nothing(name: str, args: dict) -> bool:
    """Reading, pointing and previewing forms of tools that otherwise change something."""
    if name == "text_help":
        return not args.get("replace")  # only the clipboard changes, and that holds the answer
    if name == "office_slide":
        return args.get("action") not in {"duplicate", "retitle", "move"}
    if name == "office_range":
        return not args.get("destination")
    if name == "clipboard":
        return args.get("action") == "read"
    if name in {"sort_downloads", "fill_form"}:
        return not args.get("confirm")
    if name == "mouse":
        return args.get("action") in {"position", "move"}
    return name in {"point_at", "click_number"} and args.get("action") == "move"


# ---- reading what is about to change ----------------------------------------------------------------------------

def _sound_state() -> dict:
    from . import machine
    endpoint = machine._endpoint()
    return {"level": round(endpoint.GetMasterVolumeLevelScalar() * 100), "muted": bool(endpoint.GetMute())}


def _restore_sound(state: dict) -> bool:
    from . import machine
    if "app" in state:
        volume = machine.app_mixer(state["app"], state["instance"]).SimpleAudioVolume
        volume.SetMasterVolume(state["level"] / 100, None)
        volume.SetMute(state["muted"], None)
        return bool(volume.GetMute()) == state["muted"] and abs(volume.GetMasterVolume() * 100 - state["level"]) < 1
    endpoint = machine._endpoint()
    endpoint.SetMasterVolumeLevelScalar(state["level"] / 100, None)
    endpoint.SetMute(state["muted"], None)
    return (abs(round(endpoint.GetMasterVolumeLevelScalar() * 100) - state["level"]) <= 1
            and bool(endpoint.GetMute()) == state["muted"])


def _brightness_state() -> int:
    from . import system
    return system.brightness("get")["brightness"]


def _restore_brightness(level: int) -> bool:
    from . import system
    return bool(system.brightness("set", level)["verified"])


def _theme_state() -> list:
    from . import machine
    return machine._theme_values()


def _write_theme(values: list) -> list:
    """Put both colour settings back exactly as they were, then tell running programs."""
    import winreg

    from . import machine
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, machine.THEME_KEY, 0, winreg.KEY_SET_VALUE) as key:
        for name, value in zip(("AppsUseLightTheme", "SystemUsesLightTheme"), values, strict=True):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, value)
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "ImmersiveColorSet", 0x0002, 2000, None)
    return machine._theme_values()


def _restore_theme(values: list) -> bool:
    return _write_theme(values) == values


class _Placement(ctypes.Structure):
    _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT), ("showCmd", wintypes.UINT),
                ("ptMinPosition", wintypes.POINT), ("ptMaxPosition", wintypes.POINT),
                ("rcNormalPosition", wintypes.RECT)]


def _placement(handle: int) -> _Placement | None:
    """A window's size, position and minimized or maximized state, or None if the window has gone."""
    user32 = ctypes.windll.user32
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.GetWindowPlacement.argtypes = [wintypes.HWND, ctypes.POINTER(_Placement)]
    if not user32.IsWindow(handle):
        return None
    found = _Placement(length=ctypes.sizeof(_Placement))
    return found if user32.GetWindowPlacement(handle, ctypes.byref(found)) else None


def _restore_placement(handle: int, before: _Placement) -> bool:
    user32 = ctypes.windll.user32
    user32.SetWindowPlacement.argtypes = [wintypes.HWND, ctypes.POINTER(_Placement)]
    if _placement(handle) is None:
        raise RuntimeError("that window has been closed")
    if not user32.SetWindowPlacement(handle, ctypes.byref(before)):
        raise RuntimeError("Windows refused to move the window back")
    after = _placement(handle)
    return after is not None and after.showCmd == before.showCmd


def _window_states(handles: list[int]):
    states = {handle: _placement(handle) for handle in handles}
    return states if states and all(states.values()) else None


def _restore_windows(states: dict) -> bool:
    return all([_restore_placement(handle, state) for handle, state in states.items()])


def _handles_of(names: list[str]) -> list[int]:
    from . import desktop, focus
    windows = desktop.list_windows()
    handles = [focus.match_window(name.strip(), windows) for name in names]
    return [h for h in handles if h] if all(handles) else []


def _display_mode_guess() -> str:
    """The display mode now in force, worked out from where the monitors are. Windows has no direct read."""
    from . import screens
    found = screens.monitors()
    if len(found) < 2:
        return "main only"
    return "duplicate" if len({(m["left"], m["top"]) for m in found}) == 1 else "extend"


def _restore_display(mode: str) -> bool:
    from . import machine
    machine.display_mode(mode)
    return False  # Windows applies this a moment later and gives no answer, so it is never reported as verified


def _folder_listing() -> tuple[str, set] | None:
    from . import explorer
    window = explorer._current(required=False)
    if window is None:
        return None
    path = str(window.Document.Folder.Self.Path)
    return (path, {p.name for p in Path(path).iterdir()}) if Path(path).is_dir() else None


def _remove_empty_folder(path: Path) -> bool:
    if not path.is_dir():
        raise RuntimeError("the folder is already gone")
    if any(path.iterdir()):
        raise RuntimeError(f"{path.name} now has things in it, so I left it alone")
    path.rmdir()
    return not path.exists()


# ---- one capturer and one step builder per tool -----------------------------------------------------------------

def _capture(name: str, args: dict):
    """The state that ``name`` is about to change, or SKIP when the call changes nothing."""
    if name in {"sound", "volume"} and args.get("app") and args.get("action") != "get":
        from . import machine
        session = machine.app_mixer(args["app"])
        volume = session.SimpleAudioVolume
        return {"app": args["app"], "instance": session.InstanceIdentifier,
                "muted": bool(volume.GetMute()), "level": round(volume.GetMasterVolume() * 100)}
    if name in {"sound", "volume"} or (name == "media_key" and args.get("key") in VOLUME_KEYS):
        return SKIP if args.get("action") == "get" else _sound_state()
    if name == "brightness":
        return SKIP if args.get("action") == "get" else _brightness_state()
    if name == "theme":
        return _theme_state()
    if name == "power_plan":
        from . import machine
        return machine.active_power_plan() if args.get("plan") else SKIP
    if name == "display_mode":
        return _display_mode_guess()
    if name == "new_folder":
        return _folder_listing()
    if name == "window_action":
        if args.get("action") in {"focus", "repaint"}:
            return SKIP
        return _window_states([args["handle"]]) if args.get("action") in REVERSIBLE_WINDOW_ACTIONS else None
    if name == "window_state":
        if args.get("action") == "focus":
            return SKIP
        if args.get("action") == "close":
            return None
        from . import window_voice
        return _window_states([int(window_voice.find_window(args.get("name", ""))["handle"])])
    if name == "move_window_to_screen":
        return _window_states([args["handle"]])
    if name == "arrange_apps":
        return _window_states(_handles_of([args.get("first", ""), args.get("second", "")]))
    return SKIP


def _step(name: str, args: dict, state, result) -> Step:
    if name == "window_state" and args.get("action") == "close":
        return Step("closing that window", None, "a closed window cannot be reopened as it was")
    if state is None:
        return Step(name.replace("_", " "), None, "I could not read what it was before")
    if name in {"sound", "volume", "media_key"}:
        return Step(f"the sound ({state['level']} percent{', muted' if state['muted'] else ''})",
                    lambda: _restore_sound(state))
    if name == "brightness":
        return Step(f"brightness ({state} percent)", lambda: _restore_brightness(state))
    if name == "theme":
        return Step("the colour theme", lambda: _restore_theme(state))
    if name == "power_plan":
        from . import machine
        return Step("the power plan", lambda: machine.restore_power_plan(state))
    if name == "display_mode":
        return Step(f"the display mode ({state}, as far as I can tell)", lambda: _restore_display(state))
    if name == "new_folder":
        return _folder_step(state)
    if name in {"window_action", "window_state", "move_window_to_screen", "arrange_apps"}:
        return Step("the window position" if len(state) == 1 else "the window positions",
                    lambda: _restore_windows(state))
    return Step(name, None, "it has no exact reverse")


def _folder_step(before: tuple[str, set]) -> Step:
    """Undoing a new folder removes it only if this call made it, and only while it is still empty."""
    after = _folder_listing()
    if after is None or after[0] != before[0]:
        return Step("the new folder", None, "I could not tell which folder it was")
    made = [n for n in after[1] - before[1] if (Path(before[0]) / n).is_dir()]
    if len(made) != 1:
        return Step("the new folder", None, "I could not tell which folder it was")
    path = Path(before[0]) / made[0]
    return Step(f"the new folder {made[0]}", lambda: _remove_empty_folder(path))


class UndoLog:
    """The last few changes, newest last. Everything here is in memory only."""

    def __init__(self, history: int = HISTORY):
        self._steps: deque[Step] = deque(maxlen=history)
        self._pending: tuple[str, object] | None = None
        self._lock = threading.Lock()
        self._makers: dict[str, Callable] = {}  # tools that know how to take their own change back
        self.turn = 0

    def register(self, names, maker: Callable):
        """``maker(args, result)`` returns (label, restore) for a change that has just happened, or None."""
        for name in names:
            self._makers[name] = maker

    def new_turn(self):
        self.turn += 1

    def before(self, name: str, args: dict):
        """Call just before a tool runs. Never raises: a state that cannot be read makes the change not undoable."""
        if name == "undo":
            return
        if _changes_nothing(name, args):
            with self._lock:
                self._pending = None
            return
        if name in self._makers:
            with self._lock:
                self._pending = (name, SKIP)
            return
        if name in IRREVERSIBLE:
            state = SKIP  # nothing to read; the step recorded afterwards is a marker
        else:
            try:
                state = _capture(name, args)
            except Exception:
                state = None
        with self._lock:
            self._pending = None if state is SKIP and name not in IRREVERSIBLE else (name, state)

    def record(self, name: str, args: dict, result):
        """Call after a tool returns. A call that failed or changed nothing leaves no step."""
        with self._lock:
            pending, self._pending = self._pending, None
        if name == "undo" or pending is None or pending[0] != name:
            return
        if isinstance(result, dict) and result.get("error"):
            return
        try:
            if name in self._makers:
                made = self._makers[name](args, result)
                if made is None:
                    return
                step = Step(made[0], made[1])
            elif name in IRREVERSIBLE:
                step = Step(name.replace("_", " "), None, IRREVERSIBLE[name])
            else:
                step = _step(name, args, pending[1], result)
        except Exception:
            step = Step(name.replace("_", " "), None, "I could not keep what it was before")
        with self._lock:
            self._steps.append(step._replace(turn=self.turn))

    def undo(self, count: int = 1, whole: bool = False):
        """Reverse the last ``count`` changes, newest first, and say plainly what was and was not put back.

        With ``whole``, everything the latest spoken order changed is taken back, which is a whole chain."""
        if whole:
            with self._lock:
                latest = self._steps[-1].turn if self._steps else 0
                count = sum(1 for step in self._steps if step.turn == latest) if self._steps else 1
        count = min(max(int(count), 1), MAX_UNDO)
        done, notes, failed = [], [], False
        for _ in range(count):
            with self._lock:
                step = self._steps.pop() if self._steps else None
            if step is None:
                notes.append("There is nothing more to undo." if done else "There is nothing to undo.")
                break
            if step.restore is None:
                notes.append(f"I cannot undo {step.label}: {step.reason}. I have not touched anything older.")
                break
            try:
                ok = step.restore()
            except Exception as exc:
                notes.append(f"I could not undo {step.label}: {str(exc)[:150]}.")
                failed = True
                break
            done.append(step.label + ("" if ok is not False else " (asked, not confirmed)"))
        say = (f"Undone: {', '.join(done)}. " if done else "") + " ".join(notes)
        return {"undone": len(done), "say": say.strip(), "verified": bool(done) and not failed and not notes
                and not any("not confirmed" in label for label in done)}

    def rollback_turn(self, turn):
        """Only undo the current transaction. A failed first action must leave older history intact."""
        with self._lock:
            if self.turn != turn or not self._steps or self._steps[-1].turn != turn:
                return ""
        return self.undo(whole=True)["say"]

    def undo_previous_order(self):
        """Take back what the order before the current one changed, and nothing older; a no-op if it changed nothing."""
        with self._lock:
            changed = bool(self._steps) and self._steps[-1].turn == self.turn - 1
        return self.undo(whole=True) if changed else {"undone": 0, "say": "", "verified": True}

    def __len__(self) -> int:
        return len(self._steps)
