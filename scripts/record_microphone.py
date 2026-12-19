"""Record and replay a microphone test locally with visible status."""
import queue
import threading
import tkinter as tk
import wave
from pathlib import Path
from tkinter import ttk

import sounddevice as sd

RATE = 16000
SECONDS = 8
OUTPUT = Path(__file__).resolve().parents[1] / "recordings" / "microphone-test.wav"


def main():
    root = tk.Tk()
    root.title("Jarvis microphone recorder")
    root.geometry("460x230")
    events = queue.Queue()
    status = tk.StringVar(value="Ready to record")
    ttk.Label(root, textvariable=status, font=("Segoe UI", 14)).pack(pady=16)
    level = ttk.Progressbar(root, maximum=32768, length=380)
    level.pack(pady=8)
    ttk.Label(root, text="Say: Jarvis, test microphone").pack(pady=8)
    buttons = ttk.Frame(root)
    buttons.pack(pady=12)

    def capture():
        try:
            import array
            frames = []
            with sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16",
                                   blocksize=1600) as stream:
                for index in range(SECONDS * 10):
                    data, _ = stream.read(1600)
                    frame = bytes(data)
                    frames.append(frame)
                    peak = max((abs(v) for v in array.array("h", frame)), default=0)
                    events.put(("level", (peak, SECONDS - index / 10)))
            OUTPUT.parent.mkdir(parents=True, exist_ok=True)
            with wave.open(str(OUTPUT), "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(RATE)
                wav.writeframes(b"".join(frames))
            events.put(("saved", str(OUTPUT)))
        except Exception as exc:
            events.put(("error", str(exc)))

    def record():
        record_button.config(state="disabled")
        play_button.config(state="disabled")
        status.set("Recording now…")
        threading.Thread(target=capture, daemon=True).start()

    def playback():
        try:
            import numpy as np
            with wave.open(str(OUTPUT), "rb") as wav:
                samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16)
            sd.play(samples, RATE)
            sd.wait()
            events.put(("played", ""))
        except Exception as exc:
            events.put(("error", str(exc)))

    def play():
        status.set("Playing recording…")
        play_button.config(state="disabled")
        record_button.config(state="disabled")
        threading.Thread(target=playback, daemon=True).start()

    record_button = ttk.Button(buttons, text="Record 8 seconds", command=record)
    record_button.pack(side="left", padx=6)
    play_button = ttk.Button(buttons, text="Play recording", command=play,
                             state="normal" if OUTPUT.exists() else "disabled")
    play_button.pack(side="left", padx=6)

    def poll():
        try:
            while True:
                kind, value = events.get_nowait()
                if kind == "level":
                    peak, remaining = value
                    level["value"] = peak
                    status.set(f"● RECORDING — {remaining:.1f}s remaining")
                else:
                    level["value"] = 0
                    status.set("Recording saved. Press Play recording." if kind == "saved"
                               else "Playback finished." if kind == "played" else f"Error: {value}")
                    record_button.config(state="normal")
                    play_button.config(state="normal" if OUTPUT.exists() else "disabled")
        except queue.Empty:
            pass
        root.after(80, poll)

    poll()
    root.mainloop()


if __name__ == "__main__":
    main()
