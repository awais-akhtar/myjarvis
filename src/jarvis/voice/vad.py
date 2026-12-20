"""Energy-based voice activity detection, used to skip Whisper on pure noise.

Frames are 20 ms of 16 kHz mono PCM16. A frame counts as speech when its RMS exceeds a multiple of the
rolling noise floor, which adapts to the room instead of relying on a fixed level.
"""
import numpy as np

FRAME = 320  # 20 ms at 16 kHz
MIN_RMS = 200.0  # absolute floor so digital silence never counts as speech
FLOOR_MARGIN = 3.0


def _frame_rms(pcm: bytes) -> np.ndarray:
    samples = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype=np.int16).astype(np.float32)
    count = len(samples) // FRAME
    if count == 0:
        return np.empty(0, dtype=np.float32)
    return np.sqrt((samples[: count * FRAME].reshape(count, FRAME) ** 2).mean(axis=1))


class NoiseFloor:
    """Rolling estimate of background level: a slow average of the quietest frames."""

    def __init__(self, initial: float = 100.0, rate: float = 0.05):
        self.level, self.rate = initial, rate

    def update(self, pcm: bytes) -> float:
        rms = _frame_rms(pcm)
        if rms.size:
            quiet = float(np.percentile(rms, 20))
            self.level += self.rate * (quiet - self.level)
        return self.level


_floor = NoiseFloor()


def speech_ratio(pcm16_bytes: bytes, floor: NoiseFloor | None = None) -> float:
    """Fraction of frames louder than the noise floor margin, 0.0 to 1.0."""
    rms = _frame_rms(pcm16_bytes)
    if not rms.size:
        return 0.0
    level = (floor or _floor).level
    return float((rms > max(MIN_RMS, level * FLOOR_MARGIN)).mean())


def is_speech(pcm16_bytes: bytes, threshold: float = 0.15, floor: NoiseFloor | None = None) -> bool:
    """True when enough frames are speech; otherwise the clip also trains the noise floor."""
    ratio = speech_ratio(pcm16_bytes, floor)
    if ratio < threshold:
        (floor or _floor).update(pcm16_bytes)
        return False
    return True
