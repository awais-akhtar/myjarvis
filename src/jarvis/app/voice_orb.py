"""Animated rendering of the voice orb artwork."""
import base64
import queue
import threading
import tkinter as tk
import xml.etree.ElementTree as ET
from pathlib import Path

SVG = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG)


def render_frames(size=220):
    """Render the source artwork with independently rotating light blades."""
    from resvg_py import svg_to_bytes
    root = ET.fromstring(Path(__file__).with_name("voice_orb.svg").read_text(encoding="utf-8"))
    paths = root.findall(f".//{{{SVG}}}path")
    defs = root.find(f"{{{SVG}}}defs")
    blur = ET.SubElement(defs, f"{{{SVG}}}filter",
                         {"id": "orb-blur", "x": "-25%", "y": "-25%", "width": "150%", "height": "150%"})
    ET.SubElement(blur, f"{{{SVG}}}feGaussianBlur", {"stdDeviation": "3"})
    for path in paths:
        path.set("filter", "url(#orb-blur)")
    for frame in range(36):
        for index, path in enumerate(paths):
            direction = -1 if index in (1, 3) else 1
            angle = direction * frame * 10 + index * 17
            path.set("transform", f"rotate({angle} 120 120)")
        yield svg_to_bytes(svg_string=ET.tostring(root, encoding="unicode"),
                           width=size, height=size, skip_system_fonts=True)


class VoiceOrb(tk.Canvas):
    def __init__(self, parent, command, status, compact=False):
        self.compact = compact
        super().__init__(parent, width=140 if compact else 260, height=140 if compact else 250,
                         bg="#010203" if compact else "#101827",
                         highlightthickness=0, cursor="hand2", takefocus=True)
        self.status = status
        self.command = command
        self.frames = []
        self.pending = queue.Queue()
        self.index = 0
        self.bind("<Button-1>", lambda _: self.command())
        self.bind("<Return>", lambda _: self.command())

        def load():
            try:
                for frame in render_frames(116 if compact else 220):
                    self.pending.put(frame)
            except Exception as exc:
                self.pending.put(exc)

        threading.Thread(target=load, daemon=True).start()
        self._animate()

    def _animate(self):
        try:
            while True:
                frame = self.pending.get_nowait()
                if isinstance(frame, Exception):
                    self.delete("all")
                    self.create_text(130, 110, text="Orb renderer unavailable", fill="white")
                    break
                self.frames.append(tk.PhotoImage(data=base64.b64encode(frame)))
        except queue.Empty:
            pass
        if self.frames:
            self.delete("all")
            self.create_image(70 if self.compact else 130, 60 if self.compact else 112,
                              image=self.frames[self.index % len(self.frames)])
            state = self.status.get().lower()
            colour = "#e6f4ff"
            if state.startswith(("listening", "hearing", "recording")):
                colour = "#65ffca"
            elif state in {"stopped", "voice stop", "stopping", "paused"}:
                colour = "#ffc579"
            if self.compact:
                self.create_rectangle(1, 117, 139, 139, fill="#101827", outline="")
            self.create_text(70 if self.compact else 130, 128 if self.compact else 237,
                             text=self.status.get(), fill=colour,
                             font=("Segoe UI", -13 if self.compact else -15))
            self.index += 2 if "speaking" in state or "working" in state else 1
        self.after(100, self._animate)
