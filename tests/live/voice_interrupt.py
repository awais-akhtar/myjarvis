"""Say “stop” while a reply plays; verify capture and task cancellation."""
import argparse
import threading
import time

from jarvis.voice.synthesis import speak_interruptible


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout", type=int, default=30)
    args = parser.parse_args()
    stop = threading.Event()
    finished = threading.Event()
    result = {"error": None}

    def play():
        try:
            speak_interruptible(
                "Jarvis is speaking. Interrupt this reply whenever you are ready. " * 8, stop)
        except Exception as exc:
            result["error"] = str(exc)
        finally:
            finished.set()

    worker = threading.Thread(target=play, daemon=True)
    print("The reply will play. Say: stop", flush=True)
    worker.start()
    deadline = time.monotonic() + args.timeout
    while not finished.wait(0.1) and time.monotonic() < deadline:
        pass
    if not finished.is_set():
        stop.set()
        raise SystemExit("Timed out waiting for spoken stop; playback was cancelled for cleanup.")
    if result["error"]:
        raise SystemExit(result["error"])
    if not stop.is_set():
        raise SystemExit("Reply finished without a recognized spoken stop.")
    print("PASS spoken stop cancelled reply playback", flush=True)


if __name__ == "__main__":
    main()
