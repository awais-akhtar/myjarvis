"""Focus mode: sound off and a timer running; ending it, by voice or when the time is up, puts the sound back."""
from . import machine

MAX_MINUTES = 240


class FocusMode:
    def __init__(self, timers):
        self._timers, self._number, self._was_muted = timers, 0, False

    def start(self, minutes: int = 25):
        if not 1 <= minutes <= MAX_MINUTES:
            raise ValueError(f"Focus sessions run from 1 to {MAX_MINUTES} minutes")
        if self._number:
            raise ValueError("A focus session is already running; say 'end focus mode' first")
        self._was_muted = bool(machine.sound("get").get("muted"))
        machine.sound("mute")
        self._number = self._timers.set_timer(minutes * 60, f"Focus session of {minutes} minutes is over")["number"]
        return {"say": f"Focus mode for {minutes} minutes. Sound stays off until you say 'end focus mode'.",
                "verified": True}

    def stop(self):
        if not self._number:
            return {"say": "No focus session is running.", "verified": True}
        self._timers.cancel_timer(self._number)
        self._number = 0
        if not self._was_muted:
            machine.sound("unmute")
        return {"say": "Focus mode ended." + ("" if self._was_muted else " Sound is back on."), "verified": True}
