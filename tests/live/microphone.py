"""Measure live microphone input without saving or transmitting audio."""
import argparse
import array
import json
import re
import wave
from pathlib import Path

import sounddevice as sd
from vosk import KaldiRecognizer, Model

from jarvis.config import VOSK_MODEL
from jarvis.voice.audio import prepare_pcm
from jarvis.voice.recognition import transcribe_pcm


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=str(VOSK_MODEL))
    parser.add_argument("--seconds", type=int, default=5)
    parser.add_argument("--device", type=int)
    parser.add_argument("--expected", default="")
    parser.add_argument("--file", type=Path, help="Transcribe an existing 16 kHz mono WAV recording")
    args = parser.parse_args()
    if not args.file and not 1 <= args.seconds <= 30:
        parser.error("--seconds must be between 1 and 30")
    if args.file:
        with wave.open(str(args.file), "rb") as recording:
            if recording.getframerate() != 16000 or recording.getnchannels() != 1:
                parser.error("The recording must be 16 kHz mono WAV")
            audio = recording.readframes(recording.getnframes())
        samples = array.array("h", audio)
        transcript = transcribe_pcm(audio)
        peak = max((abs(sample) for sample in samples), default=0)
        words = len(transcript.split())
        print(f"Recording: {args.file}; peak {peak}/32768; transcript: {transcript!r}")
        _check(args.expected, transcript, peak, words)
        return
    recognizer = KaldiRecognizer(Model(args.model), 16000)
    peak = 0
    segments = []
    overflows = 0
    print(f"Speak now for {args.seconds} seconds. Audio stays in memory.", flush=True)
    with sd.RawInputStream(device=args.device, samplerate=16000, blocksize=4000,
                           channels=1, dtype="int16") as stream:
        for _ in range(args.seconds * 4):
            data, overflow = stream.read(4000)
            overflows += bool(overflow)
            samples = array.array("h", bytes(data))
            peak = max(peak, max((abs(v) for v in samples), default=0))
            if recognizer.AcceptWaveform(prepare_pcm(bytes(data))):
                segments.append(json.loads(recognizer.Result()).get("text", ""))
    segments.append(json.loads(recognizer.FinalResult()).get("text", ""))
    words = sum(len(s.split()) for s in segments)
    print(f"Peak amplitude: {peak}/32768; recognized words: {words}; overflows: {overflows}")
    transcript = " ".join(segments)
    _check(args.expected, transcript, peak, words)


def _check(expected, transcript, peak, words):
    if peak < 100:
        raise SystemExit("No meaningful microphone signal detected.")
    if not words:
        raise SystemExit("Signal detected, but no speech was recognized.")
    if expected:
        actual = set(re.findall(r"[a-z0-9]+", transcript.lower()))
        required = set(re.findall(r"[a-z0-9]+", expected.lower()))
        print("Expected words recognized:", len(actual & required), "/", len(required))
        if not required.issubset(actual):
            raise SystemExit("Speech detected, but the test phrase was only partially recognized.")
    print("PASS microphone capture and local speech recognition")


if __name__ == "__main__":
    main()
