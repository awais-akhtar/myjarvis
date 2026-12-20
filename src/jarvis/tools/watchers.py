"""Watching the screen in the background and acting when words appear or go away.

Each watcher reads the window in front every few seconds. It can tell the user, or click the words it was watching
for; a click is approved once, when the watch is set up, and shows its target in the question. Watchers end when
they have acted, when their time is up, or when cancelled, and never outlive the program.
"""
import threading
import time

from ..app.notifications import notify_reminder
from . import desktop, pointing, reading, screenmap

POLL_SECONDS = 2.0
FOCUS_PAUSE_SECONDS = 0.4
MAX_WATCHERS, MAX_MINUTES, DEFAULT_MINUTES = 3, 60, 20
ACTIONS = ("tell", "click")
CONDITIONS = ("appears", "disappears")


class WatchBoard:
    def __init__(self, notify=notify_reminder, look=None, click=pointing.point_at, clock=time.monotonic):
        self._notify, self._click, self._clock = notify, click, clock
        self._look = look or self._words_on_screen
        self._watchers: dict[int, dict] = {}
        self._lock = threading.Lock()
        self._last = 0

    @staticmethod
    def _words_on_screen(text: str, handle: int) -> bool:
        if screenmap.mentions(text, handle):  # the tree answers in a tenth of a second; a picture is the fallback
            return True
        image, _ = reading._capture(handle)
        return bool(reading.find_phrase(reading.recognise(reading._png(image)), text))

    def watch(self, text: str, condition: str = "appears", action: str = "tell", minutes: int = DEFAULT_MINUTES,
              target: str = ""):
        """Watch the window in front for ``text`` to appear or disappear; then tell the user or click ``target``."""
        text = text.strip()
        if not text or condition not in CONDITIONS or action not in ACTIONS:
            raise ValueError("Say what to watch for, and whether to tell you or click it")
        if action == "click" and condition == "disappears":
            raise ValueError("Words that have gone cannot be clicked")
        with self._lock:
            if len(self._watchers) >= MAX_WATCHERS:
                raise ValueError(f"I am already watching for {MAX_WATCHERS} things; stop one first")
            self._last += 1
            number = self._last
            entry = {"handle": reading._target(0), "text": text, "condition": condition, "action": action,
                     "cancel": threading.Event(),
                     "until": self._clock() + min(max(minutes, 1), MAX_MINUTES) * 60,
                     "target": target.strip() or text}
            self._watchers[number] = entry
        threading.Thread(target=self._run, args=(number, entry), daemon=True).start()
        verb = "tell you" if action == "tell" else f"click '{target.strip() or text}'"
        return {"number": number, "verified": True,
                "say": f"Watching for '{text}' to {condition[:-1] if condition == 'appears' else 'disappear'}; "
                       f"I will {verb}. Say 'stop watching' to cancel."}

    def _run(self, number: int, entry: dict):
        seen_before = None
        while not entry["cancel"].is_set() and self._clock() < entry["until"]:
            try:
                here = self._look(entry["text"], entry["handle"])
            except Exception:  # a window changing or closing; try again on the next look
                here = None
            if here is not None:
                if entry["condition"] == "appears" and here:
                    return self._act(number, entry)
                if entry["condition"] == "disappears" and seen_before and not here:
                    return self._act(number, entry)
                seen_before = seen_before or here
            entry["cancel"].wait(POLL_SECONDS)
        self._finish(number)
        if not entry["cancel"].is_set():
            self._notify(f"I stopped watching for '{entry['text']}': it did not happen in time.", "Jarvis")

    def _act(self, number: int, entry: dict):
        self._finish(number)
        if entry["cancel"].is_set():  # "stop watching" arrived while the screen was being read
            return
        if entry["action"] == "click":
            try:
                desktop.window_action(entry["handle"], "focus")  # the watched window, wherever the user has gone
                time.sleep(FOCUS_PAUSE_SECONDS)
                self._click(entry["target"], handle=entry["handle"])
                self._notify(f"'{entry['text']}' appeared and I clicked '{entry['target']}'.", "Jarvis")
            except Exception as exc:
                self._notify(f"'{entry['text']}' appeared but I could not click '{entry['target']}': {exc}"[:200],
                             "Jarvis")
        else:
            gone = "appeared" if entry["condition"] == "appears" else "is gone"
            self._notify(f"'{entry['text']}' {gone}.", "Jarvis")

    def _finish(self, number: int):
        with self._lock:
            self._watchers.pop(number, None)

    def list_watches(self):
        with self._lock:
            lines = [f"{n}: '{w['text']}' {w['condition']}, then {w['action']}" for n, w in self._watchers.items()]
        return {"count": len(lines), "say": "\n".join(lines) or "I am not watching for anything.", "verified": True}

    def stop_watching(self):
        with self._lock:
            watchers = list(self._watchers.values())
            self._watchers.clear()
        for entry in watchers:
            entry["cancel"].set()
        return {"stopped": len(watchers), "say": "Stopped watching." if watchers else "I was not watching.",
                "verified": True}
