"""Timers and alarms held in memory while Jarvis runs, announced with a Windows notification.

Nothing is written to disk or scheduled with Windows, so a timer ends with the program. A reminder that must
survive a restart belongs in the reminder store instead.
"""
import contextlib
import threading
from datetime import datetime, timedelta

from ..app.notifications import notify_reminder

MAX_SECONDS = 24 * 3600
MAX_RUNNING = 20


class TimerBoard:
    def __init__(self, notify=notify_reminder, clock=datetime.now, factory=threading.Timer):
        self._notify, self._clock, self._factory = notify, clock, factory
        self._running: dict[int, tuple] = {}  # number -> (thread, label, due)
        self._lock = threading.Lock()
        self._last = 0

    def set_timer(self, seconds: int, label: str = "", then=None):
        """Announce ``label`` after ``seconds``; ``then`` (not a tool argument) also runs when it rings."""
        if not 1 <= seconds <= MAX_SECONDS:
            raise ValueError("Timers run from one second to 24 hours")
        return self._start(self._clock() + timedelta(seconds=seconds), seconds, label.strip() or "Timer", then)

    def set_alarm(self, time: str, label: str = ""):
        """Announce ``label`` at the next occurrence of a 24-hour ``HH:MM``."""
        try:
            wanted = datetime.strptime(time, "%H:%M")
        except ValueError:
            raise ValueError("Give the time as HH:MM, for example 17:00") from None
        now = self._clock()
        due = now.replace(hour=wanted.hour, minute=wanted.minute, second=0, microsecond=0)
        if due <= now:
            due += timedelta(days=1)
        return self._start(due, (due - now).total_seconds(), label.strip() or "Alarm")

    def running(self, number: int) -> bool:
        with self._lock:
            return number in self._running

    def _start(self, due: datetime, seconds: float, label: str, then=None):
        with self._lock:
            if len(self._running) >= MAX_RUNNING:
                raise ValueError(f"There are already {MAX_RUNNING} timers; cancel one first")
            self._last += 1
            number = self._last
            thread = self._factory(seconds, self._ring, args=(number, then))
            thread.daemon = True
            self._running[number] = (thread, label, due)
            thread.start()
        day = "" if due.date() == self._clock().date() else " tomorrow"
        return {"number": number, "verified": True,
                "say": f"{label}: set for {due:%H:%M:%S}{day}. It rings while Jarvis is running."}

    def _ring(self, number: int, then=None):
        with self._lock:
            entry = self._running.pop(number, None)
        if entry:
            if then:
                with contextlib.suppress(Exception):  # the announcement must still be made
                    then()
            self._notify(entry[1], "Jarvis timer")

    def list_timers(self):
        with self._lock:
            entries = sorted(self._running.items(), key=lambda item: item[1][2])
        lines = [f"{number}: {label} at {due:%H:%M:%S}" for number, (_, label, due) in entries]
        return {"count": len(lines), "say": "\n".join(lines) or "No timers are running.", "verified": True}

    def cancel_timer(self, number: int = 0):
        """Cancel one timer by number, or the only one running; ``-1`` cancels all."""
        with self._lock:
            if number == -1:
                chosen = list(self._running)
            elif number:
                chosen = [number] if number in self._running else []
            elif len(self._running) > 1:
                raise ValueError("Several timers are running; say which number, or cancel all timers")
            else:
                chosen = list(self._running)
            for key in chosen:
                self._running.pop(key)[0].cancel()
        if not chosen:
            return {"cancelled": 0, "say": "There is no such timer.", "verified": True}
        said = "Timer cancelled." if len(chosen) == 1 else f"Cancelled {len(chosen)} timers."
        return {"cancelled": len(chosen), "say": said, "verified": True}
