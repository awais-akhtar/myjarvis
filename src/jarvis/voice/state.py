"""Mutable voice settings and the last things said and heard, behind the voice tools."""

RATE_RANGE, RATE_STEP = (90, 300), 25
VOLUME_RANGE, VOLUME_STEP = (0.1, 1.0), 0.1


class VoiceState:
    def __init__(self, rate: int = 175, volume: float = 0.8):
        self.rate, self.volume = rate, volume
        self.listening, self.muted = True, False
        self.last_reply = self.last_heard = ""

    def setting(self, name: str, change: str) -> dict:
        """Apply a spoken setting change; values are clamped to usable ranges."""
        up = change in ("up", "on")
        if name == "rate":
            self.rate = _clamp(self.rate + (RATE_STEP if up else -RATE_STEP), *RATE_RANGE)
            return _done(f"Speaking rate is now {self.rate} words per minute.")
        if name == "volume":
            self.volume = round(_clamp(self.volume + (VOLUME_STEP if up else -VOLUME_STEP), *VOLUME_RANGE), 2)
            return _done(f"Volume is now {round(self.volume * 100)} percent.")
        if name == "listening":
            self.listening = up
            return _done("Listening again." if up else "I have stopped listening.")
        if name == "muted":
            self.muted = up
            return _done("Quiet mode on." if up else "Quiet mode off.")
        return {"say": f"I do not have a voice setting called {name}.", "verified": False}

    def repeat(self) -> dict:
        say = self.last_reply or "I have not said anything yet."
        return {"say": say, "verified": True}

    def heard(self) -> dict:
        say = f"I heard: {self.last_heard}" if self.last_heard else "I have not heard anything yet."
        return {"say": say, "verified": True}


def _clamp(value, low, high):
    return max(low, min(high, value))


def _done(say: str) -> dict:
    return {"say": say, "verified": True}
