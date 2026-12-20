"""The orb on screen: it plays the sequence that matches what Jarvis is doing."""
import base64
import queue
import threading
import time
import tkinter as tk

from .orb_render import FRAMES, render_frames

KEY = (1, 2, 3)  # the floating window treats exactly this colour as see-through
PANEL = (16, 24, 39)
TEXT_COLOURS = {"idle": "#dbe8ff", "listening": "#7dffd0", "busy": "#ffb8ee", "paused": "#ffc579"}


def state_of(status: str) -> str:
    """Which look a status line calls for."""
    status = status.lower()
    if status.startswith(("listening", "hearing", "recording")):
        return "listening"
    if status in {"stopped", "voice stop", "stopping", "paused"}:
        return "paused"
    if status.startswith(("speaking", "working", "thinking", "transcribing")):
        return "busy"
    return "idle"


class VoiceOrb(tk.Canvas):
    def __init__(self, parent, command, status, compact=False):
        self.compact = compact
        super().__init__(parent, width=140 if compact else 260, height=140 if compact else 250,
                         bg="#010203" if compact else "#101827",
                         highlightthickness=0, cursor="hand2", takefocus=True)
        self.status = status
        self.command = command
        self.size = 118 if compact else 230
        self.frames = {}  # state -> pictures, filled in as they are drawn
        self.pending = queue.Queue()
        self.wanted = queue.Queue()
        self.requested = set()
        self.index = 0
        centre = (70, 59) if compact else (130, 115)
        self.picture = self.create_image(*centre)
        if compact:
            self.create_rectangle(8, 119, 132, 139, fill="#101827", outline="")
        self.caption = self.create_text(70 if compact else 130, 129 if compact else 239,
                                        font=("Segoe UI", -13 if compact else -15))
        self.bind("<Button-1>", lambda _: self.command())
        self.bind("<Return>", lambda _: self.command())
        threading.Thread(target=self._draw, daemon=True).start()
        self._request("idle")
        self._animate()

    def _request(self, state):
        if state not in self.requested:
            self.requested.add(state)
            self.wanted.put(state)

    def _draw(self):
        """Draws each look once, in the background, the first time it is needed."""
        while True:
            state = self.wanted.get()
            try:
                for frame in render_frames(self.size, state, self.compact, KEY if self.compact else PANEL):
                    self.pending.put((state, frame))
                    time.sleep(0.002)  # let the window and a running command take their turns
            except Exception as exc:
                self.pending.put((state, exc))

    def _animate(self):
        if not self.winfo_viewable() and self.frames:
            self.after(400, self._animate)  # hidden: nothing to draw
            return
        for _ in range(3):  # decode a few pictures per tick so the window stays responsive
            try:
                state, frame = self.pending.get_nowait()
            except queue.Empty:
                break
            if isinstance(frame, Exception):
                self.itemconfigure(self.caption, text="Orb renderer unavailable", fill="white")
                return
            self.frames.setdefault(state, []).append(tk.PhotoImage(master=self, data=base64.b64encode(frame)))
        status = self.status.get()
        state = state_of(status)
        self._request(state)
        frames = self.frames.get(state) or self.frames.get("idle")
        if frames:
            self.itemconfigure(self.picture, image=frames[self.index % len(frames)])
            following = self.index + (2 if state == "busy" else 1)
            # While a look is still being drawn, wait at its newest picture: wrapping early would jump backwards.
            self.index = following % FRAMES if len(frames) == FRAMES else min(following, len(frames) - 1)
        self.itemconfigure(self.caption, text=status, fill=TEXT_COLOURS[state])
        self.after(50, self._animate)
