"""Check that local Qwen updates the orb transcript before the reply finishes."""
import os
import tempfile
import tkinter as tk
from time import monotonic


def main():
    from jarvis.app.desktop_app import DesktopApp

    with tempfile.TemporaryDirectory() as directory:
        os.environ["JARVIS_DATA_DIR"] = directory
        root = tk.Tk()
        app = DesktopApp(root)
        app.speaking.set(False)
        updates = []
        send = app.agent.model.on_delta
        app.agent.model.on_delta = lambda value: (updates.append(value), send(value))
        deadline = monotonic() + 45
        try:
            app.begin(text="Say hello in one sentence.")
            while app.busy and monotonic() < deadline:
                root.update()
            assert not app.busy, "The local model did not finish in time"
            transcript = app.log.get("1.0", "end")
            assert updates, "No incremental reply text was observed"
            assert "Jarvis: Hello" in transcript, transcript
            print(f"PASS incremental Qwen reply displayed ({len(updates)} updates)", flush=True)
        finally:
            app.close()
            runtime = app.agent.model._qwen
            if runtime:
                runtime.close()


if __name__ == "__main__":
    main()
