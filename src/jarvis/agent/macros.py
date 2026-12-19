"""Record what Jarvis does, name it, and replay it later through the normal approval path.

Replay never calls a tool directly: every step goes through ``agent.execute`` again, so each step asks for the
same approval it did the first time. Nothing that runs commands, powers the computer off or handles the clipboard
is recorded, and typed text that looks like a password is left out for the user to type.
"""
import json
import re
import time
from datetime import datetime
from pathlib import Path

from ..models.types import Call
from .intents import ACTION_TOOLS

MACRO_TOOLS = {"macro_start", "macro_stop", "macro_run", "macro_list", "macro_delete"}
NEVER = {"run_command", "power", "clipboard", "lock_screen", "ask_larger_model"} | MACRO_TOOLS
PASTE_KEYS = {"ctrl+v", "shift+insert", "win+v"}
TEXT_ARGUMENTS = ("text", "value", "name")
SECRET_WORDS = re.compile(r"pass(?:word|code|wd)|secret|token|api[ _-]?key|\bpin\b|card number|cvv|one[- ]time", re.I)
MAX_STEPS, MAX_NAME = 200, 40
STEP_PAUSE_SECONDS = 0.5


def looks_secret(text: str) -> bool:
    """Whether typed text resembles a password: named as one, or a long run of mixed character kinds."""
    if SECRET_WORDS.search(text):
        return True
    if re.search(r"[\\/]", text) or re.fullmatch(r"https?://\S+", text) or re.search(r"\s", text.strip()):
        return False  # a path, a link or ordinary words
    kinds = [re.search(pattern, text) for pattern in (r"[a-z]", r"[A-Z]", r"\d", r"[^A-Za-z0-9]")]
    return len(text) >= 8 and sum(bool(kind) for kind in kinds) >= 3


def clean_name(name: str) -> str:
    name = re.sub(r"\s+", " ", name.strip().strip("'\".,")).lower()
    if not re.fullmatch(rf"[a-z0-9][a-z0-9 _-]{{0,{MAX_NAME - 1}}}", name):
        raise ValueError("Give the recording a short name of letters and numbers")
    return name


class Library:
    """Recordings kept as one small JSON file each, under the app's data folder."""

    def __init__(self, data_dir):
        self.folder = Path(data_dir) / "macros"

    def _path(self, name: str) -> Path:
        return self.folder / (re.sub(r"[^a-z0-9]+", "-", clean_name(name)).strip("-") + ".json")

    def names(self) -> list[str]:
        if not self.folder.is_dir():
            return []
        found = []
        for path in sorted(self.folder.glob("*.json")):
            try:
                found.append(json.loads(path.read_text(encoding="utf-8"))["name"])
            except (OSError, ValueError, KeyError):
                continue
        return found

    def save(self, name: str, steps: list[dict]):
        path = self._path(name)
        if path.exists():
            raise ValueError(f"A recording called '{clean_name(name)}' already exists; delete it or pick another name")
        self.folder.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        record = {"name": clean_name(name), "created": datetime.now().isoformat(timespec="seconds"), "steps": steps}
        temporary.write_text(json.dumps(record, indent=1), encoding="utf-8")
        temporary.replace(path)  # a half-written file is never left under the real name

    def load(self, name: str) -> list[dict]:
        path = self._path(name)
        if not path.is_file():
            raise ValueError(f"I have no recording called '{clean_name(name)}'")
        try:
            steps = json.loads(path.read_text(encoding="utf-8"))["steps"]
        except (OSError, ValueError, KeyError) as exc:
            raise ValueError(f"The recording '{clean_name(name)}' is damaged") from exc
        if not isinstance(steps, list) or not all(isinstance(s, dict) and "tool" in s for s in steps):
            raise ValueError(f"The recording '{clean_name(name)}' is damaged")
        return steps

    def delete(self, name: str):
        path = self._path(name)
        if not path.is_file():
            raise ValueError(f"I have no recording called '{clean_name(name)}'")
        path.unlink()


class Recorder:
    """Collects the tool calls Jarvis makes while a recording is on."""

    def __init__(self, title_of=None):
        self.active = False
        self.steps: list[dict] = []
        self.skipped: list[str] = []
        self.title_of = title_of  # window handle -> title, so a replay can find the window again

    def start(self):
        if self.active:
            raise ValueError("Already recording")
        self.active, self.steps, self.skipped = True, [], []

    def add(self, call: Call, result=None):
        """Note one finished call. Failures, read-only calls and anything private are left out."""
        if not self.active or call.name not in ACTION_TOOLS - NEVER:
            return
        if isinstance(result, dict) and "error" in result:
            return
        arguments = dict(call.arguments)
        if call.name == "press_key" and str(arguments.get("key", "")).lower() in PASTE_KEYS:
            self.skipped.append(f"{call.name} (paste)")
            return
        if any(isinstance(arguments.get(k), str) and looks_secret(arguments[k]) for k in TEXT_ARGUMENTS):
            self.skipped.append(f"{call.name} (looks like a password)")
            return
        if len(self.steps) >= MAX_STEPS:
            raise ValueError(f"A recording holds at most {MAX_STEPS} steps")
        step = {"tool": call.name, "arguments": arguments}
        if isinstance(arguments.get("handle"), int) and self.title_of:
            step["window"] = self.title_of(arguments["handle"]) or ""
        self.steps.append(step)

    def stop(self) -> tuple[list[dict], list[str]]:
        if not self.active:
            raise ValueError("I am not recording")
        self.active = False
        return self.steps, self.skipped


def _handle_for(agent, title: str) -> int:
    """The one open window whose title is (or contains) the recorded one."""
    windows = agent.execute(Call("macro", "list_windows", {}))
    if not isinstance(windows, list):
        raise ValueError("I could not list the open windows")
    wanted = title.casefold()
    matches = [w for w in windows if w["title"].casefold() == wanted] or [
        w for w in windows if wanted and wanted in w["title"].casefold()]
    if len(matches) != 1:
        raise ValueError(f"I need exactly one open window called '{title}'; I found {len(matches)}")
    return matches[0]["handle"]


def replay(agent, library: Library, name: str, recorder: Recorder | None = None) -> dict:
    """Run a recording step by step through ``agent.execute``, stopping at the first step that fails."""
    if recorder is not None and recorder.active:
        raise ValueError("Stop recording before running one")
    steps = library.load(name)
    for number, step in enumerate(steps, 1):
        agent.stop.check()
        tool = step["tool"]
        if tool in NEVER or tool not in ACTION_TOOLS:
            return {"say": f"Stopped at step {number}: '{tool}' cannot be replayed.", "verified": False}
        arguments = dict(step.get("arguments", {}))
        try:
            if step.get("window") and "handle" in arguments:
                arguments["handle"] = _handle_for(agent, step["window"])
        except ValueError as exc:
            return {"say": f"Stopped at step {number} of {len(steps)}: {exc}.", "verified": False}
        result = agent.execute(Call("macro", tool, arguments))
        if isinstance(result, dict) and "error" in result:
            return {"say": f"Stopped at step {number} of {len(steps)} ({tool}): {result['error']}", "verified": False}
        time.sleep(STEP_PAUSE_SECONDS)  # let the screen settle before the next step looks at it
    return {"say": f"Ran '{clean_name(name)}': {len(steps)} steps.", "verified": True}


class MacroBoard:
    """What the five macro tools share: one library, one recorder and, once known, the agent that replays."""

    def __init__(self, data_dir):
        self.library = Library(data_dir)
        self.recorder = Recorder(self._title_of)
        self.agent = None  # set once the agent exists; replay needs it

    def _title_of(self, handle: int) -> str:
        if self.agent is None:
            return ""
        windows = self.agent.execute(Call("macro", "list_windows", {}))
        return next((w["title"] for w in windows if w["handle"] == handle), "") if isinstance(windows, list) else ""

    def start(self):
        self.recorder.start()
        return {"say": "Recording. Say 'stop recording and call it' and a name when you are done.", "verified": True}

    def stop(self, name: str = ""):
        if not self.recorder.active:
            raise ValueError("I am not recording")
        if not name.strip():
            raise ValueError("Say 'stop recording and call it' and a name; I am still recording")
        clean_name(name)
        if not self.recorder.steps:
            self.recorder.stop()
            return {"say": "Nothing was recorded, so I saved nothing.", "verified": True}
        self.library.save(name, self.recorder.steps)  # a name clash keeps the recording going
        steps, skipped = self.recorder.stop()
        said = f"Saved '{clean_name(name)}' with {len(steps)} steps."
        if skipped:
            left_out = ", ".join(skipped)
            said += f" Left out {len(skipped)} private or unsafe steps ({left_out}); you will do those yourself."
        return {"say": said, "verified": True}

    def run(self, name: str):
        if self.agent is None:
            raise RuntimeError("Replay is not ready yet")
        return replay(self.agent, self.library, name, self.recorder)

    def list_macros(self):
        names = self.library.names()
        said = ("My recordings: " + ", ".join(names) + ".") if names else "I have no recordings yet."
        return {"names": names, "say": said, "verified": True}

    def delete(self, name: str):
        self.library.delete(name)
        return {"say": f"Deleted '{clean_name(name)}'.", "verified": True}
