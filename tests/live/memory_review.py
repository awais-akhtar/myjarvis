"""Check that the orb's review window shows a saved fact and closes cleanly."""
import os
import tempfile
import tkinter as tk


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


def main():
    from jarvis.app.desktop_app import DesktopApp

    with tempfile.TemporaryDirectory() as directory:
        os.environ["JARVIS_DATA_DIR"] = directory
        root = tk.Tk()
        app = DesktopApp(root)
        try:
            app.agent.store.remember("Jarvis memory review fixture")
            app.show_memories()
            dialogs = [w for w in root.winfo_children()
                       if isinstance(w, tk.Toplevel) and w.title() == "Jarvis memories"]
            assert len(dialogs) == 1
            lists = [w for w in descendants(dialogs[0]) if isinstance(w, tk.Listbox)]
            assert len(lists) == 1 and lists[0].get(0) == "Jarvis memory review fixture"
            root.update()
            print("PASS saved fact visible in memory review window", flush=True)
        finally:
            app.close()


if __name__ == "__main__":
    main()
