"""Microphone capture, playback and level adjustment for 16 kHz mono PCM."""
import wave
from array import array
from pathlib import Path

from ..config import FROZEN, _data_dir


def record_test_audio(stop_event, seconds=8, progress=None):
    """Capture a local microphone test and return its WAV path."""
    import sounddevice as sd
    frames = []
    with sd.RawInputStream(samplerate=16000, blocksize=1600, channels=1, dtype="int16") as stream:
        for _ in range(seconds * 10):
            if stop_event.is_set():
                raise InterruptedError("Recording stopped")
            data, _ = stream.read(1600)
            frames.append(bytes(data))
            if progress and len(frames) % 10 == 0:
                progress(seconds - len(frames) // 10)
    base = _data_dir() if FROZEN else Path.cwd()  # an installed app may start in a folder it cannot write
    path = base / "recordings" / "microphone-test.wav"
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"".join(frames))
    return path


def play_recording(path, stop_event):
    """Play a saved microphone test until completion or stop."""
    import numpy as np
    import sounddevice as sd
    with wave.open(str(path), "rb") as wav:
        rate = wav.getframerate()
        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16)
    try:
        sd.play(samples, rate)
        while sd.get_stream().active and not stop_event.wait(0.05):
            pass
    finally:
        sd.stop()


def prepare_pcm(data: bytes) -> bytes:
    """Apply bounded digital gain to quiet 16-bit microphone frames."""
    samples = array("h", data)
    peak = max((abs(v) for v in samples), default=0)
    if peak < 60:
        return data
    gain = min(12.0, 12000 / peak)
    if gain <= 1:
        return data
    return array("h", (max(-32768, min(32767, round(v * gain))) for v in samples)).tobytes()
