"""Watching the screen in the background and acting when words appear or go away.

Each watcher reads the window in front every few seconds. It can tell the user, or click the words it was watching
for; a click is approved once, when the watch is set up, and shows its target in the question. Watchers end when
they have acted, when their time is up, or when cancelled, and never outlive the program.
"""
import math
import threading
import time
from pathlib import Path

from ..app.notifications import notify_reminder
from ..util.files import PARTIAL, is_link
from . import desktop, pointing, reading, screenmap

POLL_SECONDS = 2.0
FOCUS_PAUSE_SECONDS = 0.4
MAX_WATCHERS, MAX_MINUTES, DEFAULT_MINUTES = 3, 60, 20
ACTIONS = ("tell", "click")
CONDITIONS = ("appears", "disappears")


class WatchBoard:
    def __init__(self, notify=notify_reminder, look=None, click=pointing.point_at, clock=time.monotonic,
                 *, downloads=None):
        self._downloads = downloads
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

    def watch_condition(self, condition: str, threshold: int):
        """One-shot read-only conditions share cancellation and deadlines with screen watches."""
        from ..agent.proactive import battery
        from ..util.idle import idle_seconds

        if condition == "idle" and 1 <= threshold < MAX_MINUTES:
            label = f"idle for {threshold} minutes"

            def probe():
                seconds = idle_seconds()
                return f"The computer has been {label}." if math.isfinite(seconds) and seconds >= threshold * 60 else ""
        elif condition in {"above", "below"} and 0 <= threshold <= 100:
            if (condition, threshold) in {("above", 100), ("below", 0)} or battery() is None:
                raise ValueError("That battery condition cannot be measured on this computer.")
            label = f"battery {condition} {threshold}%"

            def probe():
                reading = battery()
                if reading is None:
                    return ""
                met = reading[0] > threshold if condition == "above" else reading[0] < threshold
                return f"Battery is at {reading[0]}%, {condition} {threshold}%." if met else ""
        else:
            raise ValueError("Choose a battery percentage or 1 to 59 idle minutes.")
        number, = self._start(MAX_MINUTES, [dict(text=label, condition="met", action="tell", probe=probe)])
        return {"number": number, "verified": True, "say": f"Watching for {label} for up to an hour."}

    def watch_download(self, minutes: int = DEFAULT_MINUTES):
        """Follow every in-progress browser download by metadata, without reading or opening the files."""
        folder = self._downloads or Path.home() / "Downloads"
        pending = sorted(p for p in folder.iterdir() if p.suffix.lower() in PARTIAL and p.suffix.lower() != ".tmp"
                         and not is_link(p) and p.is_file())
        if not pending:
            raise ValueError("I see no browser download in progress in Downloads.")
        for source in pending:
            if source.with_suffix("").exists() or source.with_suffix("").suffix.lower() in PARTIAL:
                raise ValueError(f"I cannot reliably identify the completed file for {source.name}.")
        probes = [self._download_probe(source, named=len(pending) > 1) for source in pending]
        numbers = self._start(minutes, [dict(text="download", condition="finishes", action="tell", probe=probe)
                                        for probe in probes])
        say = ("Watching the download for completion or a stall." if len(numbers) == 1
               else f"Watching {len(numbers)} downloads for completion or a stall.")
        return {"number": numbers[0], "numbers": numbers, "verified": True, "say": say}

    def _download_probe(self, source: Path, named: bool):
        """One watch on one partial file. With several downloads each message says which file it is about."""
        final = source.with_suffix("")
        label = f"{final.name}: " if named else ""
        previous, changed = source.stat(), self._clock()

        def progress():
            nonlocal previous, changed
            if not source.exists():
                if final.is_file() and not is_link(final) and final.stat().st_size >= max(1, previous.st_size):
                    return label + "The browser replaced the partial download with a completed file."
                return label + "The partial download disappeared. I could not confirm completion."
            current = source.stat()
            if (previous.st_size, previous.st_mtime_ns) != (current.st_size, current.st_mtime_ns):
                previous, changed = current, self._clock()
            if self._clock() - changed >= 120:
                return label + "The download has shown no progress for two minutes. It may be paused or stalled."
            return ""

        return progress

    def watch(self, text: str, condition: str = "appears", action: str = "tell", minutes: int = DEFAULT_MINUTES,
              target: str = ""):
        """Watch the window in front for ``text`` to appear or disappear; then tell the user or click ``target``."""
        text = text.strip()
        if not text or condition not in CONDITIONS or action not in ACTIONS:
            raise ValueError("Say what to watch for, and whether to tell you or click it")
        if action == "click" and condition == "disappears":
            raise ValueError("Words that have gone cannot be clicked")
        number, = self._start(minutes, [dict(handle=reading._target(0), text=text, condition=condition,
                                             action=action, target=target.strip() or text)])
        verb = "tell you" if action == "tell" else f"click '{target.strip() or text}'"
        return {"number": number, "verified": True,
                "say": f"Watching for '{text}' to {condition[:-1] if condition == 'appears' else 'disappear'}; "
                       f"I will {verb}. Say 'stop watching' to cancel."}

    def _start(self, minutes, entries):
        with self._lock:
            if len(self._watchers) + len(entries) > MAX_WATCHERS:
                raise ValueError(f"Only {MAX_WATCHERS} simultaneous watches are supported. No new watches started.")
            until = self._clock() + min(max(minutes, 1), MAX_MINUTES) * 60
            numbers = []
            for entry in entries:
                self._last += 1
                entry.update(cancel=threading.Event(), until=until)
                self._watchers[self._last] = entry
                numbers.append(self._last)
        for number, entry in zip(numbers, entries, strict=True):
            threading.Thread(target=self._run, args=(number, entry), daemon=True).start()
        return numbers

    def _run(self, number: int, entry: dict):
        seen_before = None
        while not entry["cancel"].is_set() and self._clock() < entry["until"]:
            try:
                if "probe" in entry:
                    if message := entry["probe"]():
                        self._finish(number)
                        if not entry["cancel"].is_set():
                            self._notify(message, "Jarvis")
                        return
                    here = None
                else:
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
        try:
            self._deliver(entry)
        finally:
            self._finish(number)

    def _deliver(self, entry):
        if entry["cancel"].is_set():
            return
        if entry["action"] == "click":
            try:
                if entry["cancel"].wait(FOCUS_PAUSE_SECONDS):
                    return
                if desktop.active_window()["handle"] != entry["handle"]:
                    raise ValueError("The foreground window changed.")
                if not self._look(entry["text"], entry["handle"]):
                    raise ValueError("The trigger is no longer visible.")
                if entry["cancel"].is_set() or desktop.active_window()["handle"] != entry["handle"]:
                    return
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
            for entry in watchers:
                entry["cancel"].set()
            self._watchers.clear()
        return {"stopped": len(watchers), "say": "Stopped watching." if watchers else "I was not watching.",
                "verified": True}
