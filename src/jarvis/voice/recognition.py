"""Offline speech recognition: Whisper transcription and Vosk wake-word detection."""
import contextlib
import json
import os
import re
import time
from collections import deque
from functools import lru_cache

from ..agent.wake import WAKE, after_wake
from ..config import VOSK_MODEL, WHISPER_MODEL
from .audio import prepare_pcm


@lru_cache(maxsize=1)
def _whisper_model():
    from faster_whisper import WhisperModel
    path = WHISPER_MODEL
    if not (path / "model.bin").is_file():
        raise RuntimeError("Local Whisper model is missing. Install models/whisper-small-en first.")
    return WhisperModel(str(path), device="cpu", compute_type="int8",
                        cpu_threads=min(8, os.cpu_count() or 1), local_files_only=True)


# Words the recogniser should expect; naming them makes it far likelier to write "Jarvis" than "Charvis".
VOCABULARY = "Jarvis, open my computer. Jarvis, scroll down. Jarvis, go on C drive. Jarvis, undo that."


def transcribe_pcm(data, vocabulary=""):
    """Transcribe a complete microphone turn using local CPU Whisper."""
    import numpy as np
    samples = np.frombuffer(prepare_pcm(data), dtype=np.int16).astype(np.float32) / 32768
    if not samples.size or float(np.max(np.abs(samples))) < 0.002:
        return ""
    segments, _ = _whisper_model().transcribe(
        samples, language="en", beam_size=3, vad_filter=True,
        condition_on_previous_text=False, initial_prompt=(VOCABULARY + " " + vocabulary.replace("\n", ", ")).strip())
    return " ".join(segment.text.strip() for segment in segments).strip()


@lru_cache(maxsize=1)
def _speech_model(path):
    from vosk import Model
    return Model(path)


def listen(model_path: str):
    import sounddevice as sd
    from vosk import KaldiRecognizer
    model = _speech_model(model_path)
    recognizer = KaldiRecognizer(model, 16000)
    import queue
    chunks = queue.Queue(maxsize=240)

    def receive(data, frames, timing, status):
        with contextlib.suppress(queue.Full):
            chunks.put_nowait(bytes(data))

    input("Press Enter to start recording.")
    with sd.RawInputStream(samplerate=16000, blocksize=4000, channels=1,
                           dtype="int16", callback=receive):
        input("Recording. Press Enter to finish.")
    segments = []
    while not chunks.empty():
        if recognizer.AcceptWaveform(prepare_pcm(chunks.get_nowait())):
            segments.append(json.loads(recognizer.Result()).get("text", ""))
    segments.append(json.loads(recognizer.FinalResult()).get("text", ""))
    return " ".join(s for s in segments if s)


class AudioRetry(RuntimeError):
    """One turn was unusable; listening again is the right answer."""


BLOCK = 2048  # 128 ms at 16 kHz, four Silero frames
MAX_SPEECH_BLOCKS = 235  # roughly 30 seconds of uninterrupted speech


def listen_for(model_path: str, stop_event, progress=None, silence_blocks=6, level=None, *,
               captions=False, vocabulary=""):
    """Wait for speech, retaining its onset, and decode only after a natural pause."""
    import numpy as np
    import sounddevice as sd
    from faster_whisper.vad import get_vad_model

    vad = get_vad_model()
    preview = None
    previewed = 0
    if captions and progress and VOSK_MODEL.is_dir():
        with contextlib.suppress(Exception):  # a failed optional decoder must not disable Whisper
            from vosk import KaldiRecognizer
            preview = KaldiRecognizer(_speech_model(str(VOSK_MODEL)), 16000)
    recent = deque(maxlen=8)
    frames = []
    quiet = 0
    with sd.RawInputStream(samplerate=16000, blocksize=BLOCK, channels=1, dtype="int16") as stream:
        while not stop_event.is_set():
            data, overflow = stream.read(BLOCK)
            if overflow and frames:
                raise AudioRetry("Microphone audio was interrupted. Please repeat the request.")
            if not recent and progress:
                progress("Listening")
            if level:
                level(float(np.max(np.abs(np.frombuffer(data, dtype=np.int16).astype(np.float32)))) / 32768)
            recent.append(bytes(data))
            audio = np.frombuffer(b"".join(recent), dtype=np.int16).astype(np.float32) / 32768
            audio *= min(10.0, 0.85 / max(float(np.max(np.abs(audio))), 0.001))
            probability = float(np.max(vad(audio).reshape(-1)[-4:]))
            if not frames:
                if probability < 0.5:
                    continue
                frames.extend(recent)
                if progress:
                    progress("Hearing you")
                continue
            frames.append(recent[-1])
            if preview and len(frames) % 4 == 0:
                try:
                    preview.AcceptWaveform(b"".join(frames[previewed:]))
                    previewed = len(frames)
                    caption = json.loads(preview.PartialResult()).get("partial", "")
                    if caption:
                        progress("Draft · " + caption[-90:])
                except (RuntimeError, ValueError):
                    preview = None
            quiet = quiet + 1 if probability < 0.32 else 0
            # Give long multi-clause commands a little more room at a natural pause.
            extra_pause = min(3, len(frames) // 48) if silence_blocks == 6 else 0
            if quiet >= silence_blocks + extra_pause:
                break
            if len(frames) >= MAX_SPEECH_BLOCKS:
                raise AudioRetry("Long continuous audio. Please pause between requests.")
    if stop_event.is_set():
        raise InterruptedError("Recording stopped")
    if progress:
        progress("Transcribing")
    return transcribe_pcm(b"".join(frames), vocabulary=vocabulary)


def listen_wake(model_path: str, stop_event):
    """Wait locally for the wake word and its following command."""
    import sounddevice as sd
    from vosk import KaldiRecognizer
    recognizer = KaldiRecognizer(_speech_model(model_path), 16000)
    armed_blocks = 0
    frames = deque(maxlen=48)
    with sd.RawInputStream(samplerate=16000, blocksize=4000, channels=1, dtype="int16") as stream:
        while not stop_event.is_set():
            data, _overflow = stream.read(4000)
            frames.append(bytes(data))
            if armed_blocks:
                armed_blocks -= 1
            if recognizer.AcceptWaveform(prepare_pcm(bytes(data))):
                text = json.loads(recognizer.Result()).get("text", "").strip()
                wake = WAKE.search(text)
                if wake:
                    transcript = transcribe_pcm(b"".join(frames))
                    command = after_wake(transcript)
                    if command:
                        return command
                    armed_blocks = 32
                elif armed_blocks and text:
                    return transcribe_pcm(b"".join(frames))
                frames.clear()
    raise InterruptedError("Listening stopped")


def listen_for_interrupt(stop_event, finished_event, on_correction=None):
    """Listen for stop during a voice command or reply; ``on_correction(text)`` is offered anything else heard.

    It returns the words of a stop, or None when ``on_correction`` took what was said (the work then stops itself)."""
    import numpy as np
    import sounddevice as sd

    model = _whisper_model()
    frames = deque(maxlen=15)
    last_check = 0.0
    with sd.RawInputStream(samplerate=16000, blocksize=3200, channels=1, dtype="int16") as stream:
        while not (stop_event.is_set() or finished_event.is_set()):
            data, _overflow = stream.read(3200)
            frames.append(prepare_pcm(bytes(data)))
            if len(frames) < 8 or time.monotonic() - last_check < 0.8:
                continue
            last_check = time.monotonic()
            samples = np.frombuffer(b"".join(frames), dtype=np.int16).astype(np.float32) / 32768
            segments, _ = model.transcribe(
                samples, language="en", beam_size=1, vad_filter=True,
                condition_on_previous_text=False)
            transcript = " ".join(segment.text.strip() for segment in segments)
            if not finished_event.is_set() and stop_requested(transcript):
                stop_event.set()
                return transcript
            if on_correction is not None and not finished_event.is_set() and on_correction(transcript):
                return None


def stop_requested(transcript: str) -> bool:
    """Recognize a spoken stop word regardless of whether the wake word was spoken."""
    return bool(re.search(r"\bstop\b", transcript, re.I))
