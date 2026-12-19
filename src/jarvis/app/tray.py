"""Windows tray menu for the existing desktop orb."""
import threading


def _image():
    from PIL import Image, ImageDraw

    canvas = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    draw.ellipse((3, 3, 61, 61), fill="#173850", outline="#65dbfa", width=3)
    draw.ellipse((13, 13, 51, 51), outline="#299fcb", width=4)
    draw.ellipse((23, 23, 41, 41), fill="#a8f4ff")
    return canvas


class Tray:
    """Post menu actions to Tk's queue; pystray callbacks never touch Tk widgets."""

    def __init__(self, events):
        import pystray

        self.icon = pystray.Icon(
            "jarvis", _image(), "Jarvis",
            pystray.Menu(
                pystray.MenuItem("Show Jarvis", lambda *_: events.put(("tray", "show")), default=True),
                pystray.MenuItem("Voice command", lambda *_: events.put(("tray", "record"))),
                pystray.MenuItem("Pause or resume", lambda *_: events.put(("tray", "pause"))),
                pystray.MenuItem("Stop task", lambda *_: events.put(("tray", "stop"))),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Exit Jarvis", lambda *_: events.put(("tray", "exit"))),
            ),
        )
        self.thread = threading.Thread(target=self.icon.run, daemon=True)

    def start(self):
        self.thread.start()

    def stop(self):
        self.icon.stop()
