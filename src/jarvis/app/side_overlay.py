"""A movable, topmost voice control for the Windows desktop."""
import tkinter as tk

from .voice_orb import VoiceOrb


class SideOverlay:
    def __init__(self, app):
        self.app = app
        self.window = tk.Toplevel(app.root)
        self.window.title("Jarvis Orb")
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.configure(bg="#010203")
        self.window.attributes("-transparentcolor", "#010203")
        self.label = tk.StringVar(value="Ready")
        self.orb = VoiceOrb(self.window, app.orb_click, self.label, compact=True)
        self.orb.pack()
        self.window.update_idletasks()
        x = self.window.winfo_screenwidth() - 150
        y = max(0, (self.window.winfo_screenheight() - 140) // 2)
        self.window.geometry(f"140x140+{x}+{y}")
        self.menu = tk.Menu(self.window, tearoff=False)
        self.menu.add_command(label="Voice command", command=app.record)
        self.menu.add_command(label="Start conversation", command=lambda: app.record(navigation=True))
        self.menu.add_command(label="Hands-free commands", command=app.listen_handsfree)
        self.menu.add_command(label="Last voice command", command=app.show_last_voice)
        self.menu.add_command(label="Text command", command=self.show)
        self.menu.add_command(label="Pause / resume", command=app.orb_click)
        self.menu.add_command(label="Stop task / listening", command=app.stop)
        self.menu.add_checkbutton(label="Allow routine controls", variable=app.routine,
                                  command=app.set_routine)
        self.menu.add_checkbutton(label="Allow everything, never ask", variable=app.allow_all,
                                  command=app.set_allow_all)
        self.menu.add_separator()
        self.menu.add_command(label="Test microphone", command=app.test_microphone)
        self.menu.add_command(label="Review memories", command=app.show_memories)
        self.menu.add_checkbutton(label="Daily morning briefing", variable=app.daily_briefing,
                                  command=app.set_daily_briefing)
        self.menu.add_command(label="Show main window", command=self.show)
        self.menu.add_command(label="Exit Jarvis", command=app.close)
        self.menu.add_separator()
        self.menu.add_command(label="Right-drag to move", state="disabled")
        self.orb.bind("<ButtonPress-3>", self.drag_start)
        self.orb.bind("<B3-Motion>", self.drag_move)
        self.orb.bind("<ButtonRelease-3>", self.drag_end)

    def popup(self, event):
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    def drag_start(self, event):
        self.moved = False
        self.drag_offset = (event.x_root - self.window.winfo_x(),
                            event.y_root - self.window.winfo_y())

    def drag_move(self, event):
        self.moved = True
        dx, dy = self.drag_offset
        self.window.geometry(f"+{event.x_root-dx}+{event.y_root-dy}")

    def drag_end(self, event):
        if not self.moved:
            self.popup(event)

    def show(self):
        self.app.root.deiconify()
        self.app.root.lift()

    def update(self):
        if not self.app.busy:
            self.label.set(self.app.session_end or "Ready · click")
        elif self.app.agent.stop.paused.is_set():
            self.label.set("Paused")
        else:
            self.label.set(self.app.status.get()[:22])
