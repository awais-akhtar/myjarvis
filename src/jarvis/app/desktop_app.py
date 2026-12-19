"""Windows desktop interface for the shared assistant runtime."""
import os
import queue
import threading
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

from ..agent.commands import match_command, match_front_command, strip_address
from ..agent.intents import COMPUTER_WORDS, split_actions
from ..agent.listening import is_command, wants_to_exit, wants_to_stop
from ..agent.navigation_commands import NAVIGATION_TOOLS
from ..agent.router import route_command
from ..config import VOSK_MODEL, WHISPER_MODEL, Settings
from ..tools.actions import routine_query
from .factory import create_agent
from .notifications import notify_reminder
from .side_overlay import SideOverlay
from .tray import Tray
from .voice_orb import VoiceOrb

FOLLOW_UP_SECONDS = 6
IDLE_LIMIT_SECONDS = 45  # this long with nothing said, and the wake word is needed again
ROUTINE_VOICE = NAVIGATION_TOOLS | {"read_screen", "understand_screen", "describe_screen", "show_numbers",
                                    "find_on_screen", "system_info", "open_folder"}


def _routine(call):
    return bool(call and (call.name in ROUTINE_VOICE or
                          (call.name == "run_command" and routine_query(call.arguments["argv"]))))


class DesktopApp:
    def __init__(self, root):
        self.root = root
        self.events = queue.Queue()
        self.busy = False
        self.last_voice = ""
        self.session_end = ""
        self.voice_path = tk.StringVar(value=os.getenv(
            "JARVIS_VOICE_MODEL", str(VOSK_MODEL) if VOSK_MODEL.is_dir() else ""))
        self.speaking = tk.BooleanVar(value=True)
        self.routine = tk.BooleanVar(value=False)
        self.status = tk.StringVar(value="Ready")
        self.settings = Settings.load()
        self._partial_start = None
        self.agent = create_agent(self.settings, self.request_approval)
        self.agent.model.on_delta = lambda value: self.events.put(("partial", value))
        self.daily_briefing = tk.BooleanVar(value=self.agent.store.briefing_enabled())
        self.agent.progress = lambda name: self.events.put(("status", "Running · " + name.replace("_", " ")))
        hotkey = self.agent.stop.start_hotkey()
        root.title("Jarvis")
        root.geometry("780x550")
        root.protocol("WM_DELETE_WINDOW", self.close)
        frame = ttk.Frame(root, padding=12)
        frame.pack(fill="both", expand=True)
        self.orb = VoiceOrb(frame, self.orb_click, self.status)
        self.orb.pack()
        ttk.Label(frame, text=f"{self.settings.provider} · {self.settings.model}").pack(anchor="w")
        self.log = tk.Text(frame, state="disabled", wrap="word")
        self.log.pack(fill="both", expand=True, pady=8)
        row = ttk.Frame(frame)
        row.pack(fill="x")
        self.entry = ttk.Entry(row)
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<Return>", lambda _: self.submit())
        self.send = ttk.Button(row, text="Send", command=self.submit)
        self.send.pack(side="left", padx=4)
        ttk.Button(row, text="Stop", command=self.stop).pack(side="left")
        controls = ttk.Frame(frame)
        controls.pack(fill="x", pady=8)
        ttk.Button(controls, text="Voice model", command=self.choose_model).pack(side="left")
        self.mic = ttk.Button(controls, text="Record voice", command=self.record)
        self.mic.pack(side="left", padx=4)
        self.handsfree = ttk.Button(controls, text="Hands-free", command=self.listen_handsfree)
        self.handsfree.pack(side="left", padx=4)
        self.test_mic = ttk.Button(controls, text="Test microphone", command=self.test_microphone)
        self.test_mic.pack(side="left", padx=4)
        ttk.Checkbutton(controls, text="Speak responses", variable=self.speaking).pack(side="left")
        ttk.Checkbutton(controls, text="Allow routine controls", variable=self.routine,
                        command=self.set_routine).pack(side="left", padx=4)
        ttk.Label(controls, textvariable=self.status).pack(side="right")
        if not hotkey:
            self.append("Global stop hotkey unavailable. Use the Stop button.")
        else:
            self.append("Global stop hotkey: Ctrl+S.")
        self.entry.focus_set()
        self.overlay = SideOverlay(self)
        self.tray = Tray(self.events)
        self.tray.start()
        self._last_reminder_poll = 0.0
        root.withdraw()
        root.after(50, self.poll)

    def orb_click(self):
        if not self.busy:
            self.record(navigation=True)
        elif self.status.get().lower().startswith(("recording", "listening", "mic on", "starting mic", "transcribing")):
            self.stop()
        else:
            self.agent.stop.toggle_pause()

    def set_routine(self):
        self.agent.controls.routine_enabled = self.routine.get()

    def show_last_voice(self):
        messagebox.showinfo("Last voice command", self.last_voice or "No command heard in this session.",
                            parent=self.overlay.window)

    def set_daily_briefing(self):
        self.agent.store.set_briefing_enabled(self.daily_briefing.get())

    def _end_partial(self):
        """Close a streamed reply line that never received its final text."""
        if self._partial_start is not None:
            self._partial_start = None
            self._write("\n")

    def show_memories(self):
        """Show saved facts and let the user remove a selected fact."""
        self.overlay.show()
        dialog = tk.Toplevel(self.root)
        dialog.title("Jarvis memories")
        dialog.geometry("520x330")
        frame = ttk.Frame(dialog, padding=12)
        frame.pack(fill="both", expand=True)
        facts = tk.Listbox(frame, selectmode="browse")
        facts.pack(fill="both", expand=True)

        def refresh():
            facts.delete(0, "end")
            for fact in self.agent.store.memories(limit=1000):
                facts.insert("end", fact)

        def forget_selected():
            selected = facts.curselection()
            if not selected:
                return
            fact = facts.get(selected[0])
            if messagebox.askyesno("Forget memory", f"Remove this saved fact?\n\n{fact}", parent=dialog):
                self.agent.store.forget(fact)
                refresh()

        ttk.Button(frame, text="Forget selected", command=forget_selected).pack(anchor="e", pady=(8, 0))
        refresh()
        dialog.transient(self.root)
        dialog.lift()

    def append(self, text):
        self._end_partial()
        self._write(text + "\n")

    def _write(self, text, start=None):
        """Add text to the transcript, first removing everything from `start` when given."""
        self.log.configure(state="normal")
        if start is not None:
            self.log.delete(start, "end-1c")
        self.log.insert("end", text)
        self.log.see("end")
        self.log.configure(state="disabled")

    def choose_model(self):
        path = filedialog.askdirectory(title="Select the extracted Vosk model directory")
        if path:
            self.voice_path.set(path)
            self.append("Voice model selected.")

    def submit(self):
        if self.busy:
            return
        text = self.entry.get().strip()
        if text:
            self.entry.delete(0, "end")
            self.begin(text=text)

    def record(self, *, navigation=False, handsfree=False):
        if self.busy:
            return
        if not handsfree:
            self.begin(voice=str(WHISPER_MODEL), navigation=navigation)
            return
        if not self.voice_path.get():
            self.choose_model()
        if self.voice_path.get():
            self.begin(voice=self.voice_path.get(), navigation=navigation, handsfree=handsfree)

    def listen_handsfree(self):
        self.record(handsfree=True)

    def test_microphone(self):
        if self.busy:
            return
        self.lock_controls("Speaking")

        def work():
            from ..voice.audio import play_recording, record_test_audio
            from ..voice.synthesis import speak
            stop = self.agent.stop.event
            try:
                speak("After the prompt, say Jarvis, test microphone. Recording starts now.", stop)
                if stop.is_set():
                    return
                self.events.put(("status", "Recording · 8 seconds"))
                path = record_test_audio(
                    stop, progress=lambda left: self.events.put(("status", f"Recording · {left}s left")))
                self.events.put(("text", f"Microphone recording saved: {path}"))
                self.events.put(("status", "Playing recording"))
                play_recording(path, stop)
            except Exception as exc:
                self.events.put(("text", f"Microphone test: {exc}"))
            finally:
                self.events.put(("done", None))

        threading.Thread(target=work, daemon=True).start()

    def begin(self, text=None, voice=None, handsfree=False, navigation=False):
        self.lock_controls("Starting mic" if voice else "Working")
        if text:
            self.append("You: " + text)
        speak_replies = self.speaking.get()

        def work():
            try:
                if navigation:
                    self.follow_up(voice, speak_replies)
                    return
                if handsfree:  # always on: no wake word, commands are recognised by rule
                    self.follow_up(voice, speak_replies, always=True)
                    return
                request = text
                if voice:
                    request = self.listen_turn(voice)
                    if request:
                        self.run_spoken(request, speak_replies)
                    return
                if request:
                    self.respond(request, speak_replies, interruptible=bool(voice))
            except InterruptedError:
                self.events.put(("text", "Execution stopped."))
            except Exception as exc:
                self.events.put(("text", "Error: " + str(exc)))
            finally:
                self.events.put(("done", None))

        threading.Thread(target=work, daemon=True).start()

    def lock_controls(self, status):
        """Mark the app busy, clear stop and pause state, and disable the input controls."""
        self.busy = True
        self.session_end = ""
        self.agent.stop.event.clear()
        self.agent.stop.paused.clear()
        for button in (self.send, self.mic, self.handsfree, self.test_mic):
            button.configure(state="disabled")
        self.status.set(status)

    def unlock_controls(self):
        self.busy = False
        for button in (self.send, self.mic, self.handsfree, self.test_mic):
            button.configure(state="normal")
        if self.agent.stop.event.is_set() and not self.session_end:
            self.session_end = "Stopped"
        self.status.set(self.session_end or "Ready")

    def listen_turn(self, voice):
        from ..voice.recognition import listen_for

        def progress(left):
            self.events.put(("status", f"Mic on · {left}s" if left else "Transcribing"))

        self.events.put(("status", "Starting mic"))
        return listen_for(voice, self.agent.stop.event, seconds=FOLLOW_UP_SECONDS, progress=progress)

    def voice_stopped(self, transcript):
        self.events.put(("heard", transcript))
        self.events.put(("ended", "Voice stop"))

    def respond(self, request, speak_reply, interruptible=False):
        """Run one request, log the reply and optionally read it aloud."""
        self.events.put(("reply_begin", None))
        if interruptible:
            from ..voice.synthesis import monitor_stop
            self.events.put(("status", "Working · listening for stop"))
            with monitor_stop(self.agent.stop.event, self.voice_stopped):
                response = self.agent.run(request)
        else:
            response = self.agent.run(request)
        self.events.put(("reply_final", response))
        if speak_reply and not self.agent.stop.event.is_set():
            from ..voice.synthesis import speak, speak_interruptible
            self.events.put(("status", "Speaking"))
            if interruptible:
                speak_interruptible(response, self.agent.stop.event, self.voice_stopped)
            else:
                speak(response, self.agent.stop.event)

    def run_spoken(self, request, speak_replies):
        """Show a transcript, have it reviewed unless it only moves around with routine controls on, and run it."""
        text = strip_address(request).strip(" .!?")
        if wants_to_stop(request):
            self.voice_stopped(request)
            self.agent.stop.event.set()
            return
        self.events.put(("heard", request))
        if wants_to_exit(request):
            self.agent.stop.event.set()
            self.events.put(("tray", "exit"))
            return
        parts = split_actions(text)
        routine = self.agent.controls.routine_enabled
        if (routine and len(parts) == 1 and COMPUTER_WORDS.search(text)
                and not match_command(text) and not match_front_command(text, 0)):
            from ..voice.synthesis import monitor_stop
            with monitor_stop(self.agent.stop.event, self.voice_stopped):
                translated = route_command(self.agent, text)
            if self.agent.stop.event.is_set():
                return
            if translated and _routine(match_command(translated)):
                request = translated
                parts = [translated]
        routine = routine and all(_routine(match_command(part)) for part in parts)
        if routine or self.review_voice(request):
            self.respond(request, speak_replies, interruptible=True)

    def follow_up(self, voice, speak_replies, always=False):
        """Keep listening with no name needed. Always-on mode acts only on speech that is plainly a command."""
        stop = self.agent.stop.event
        if speak_replies and not always:
            from ..voice.synthesis import speak_interruptible
            self.events.put(("status", "Speaking"))
            speak_interruptible("What next?", stop, self.voice_stopped)
        quiet = 0
        while not stop.is_set() and (always or quiet < IDLE_LIMIT_SECONDS):
            request = self.listen_turn(voice)
            if stop.is_set():
                return
            if not request:
                quiet += FOLLOW_UP_SECONDS
                continue
            if wants_to_stop(request) or wants_to_exit(request):
                self.run_spoken(request, speak_replies)
                return
            known = self.agent.macros.library.names() if self.agent.macros is not None else ()
            if always and not is_command(request, known):
                continue  # overheard talk is not a command
            quiet = 0
            self.run_spoken(request, speak_replies)
        if not stop.is_set():
            self.events.put(("ended", "Idle timeout"))

    def review_voice(self, request):
        """Require review of a spoken transcript before it can trigger actions."""
        answer = {"approved": False, "event": threading.Event()}
        self.events.put(("review", (request, answer)))
        while not answer["event"].wait(0.1):
            if self.agent.stop.event.is_set():
                return False
        return answer["approved"] and not self.agent.stop.event.is_set()

    def request_approval(self, name, arguments):
        import json
        answer = {"approved": False, "event": threading.Event()}
        self.events.put(("approval", (name, json.dumps(arguments, ensure_ascii=False)[:4000], answer)))
        while not answer["event"].wait(0.1):
            if self.agent.stop.event.is_set():
                return False
        return answer["approved"]

    def poll(self):
        import time

        if not self.busy and time.monotonic() - self._last_reminder_poll >= 1.0:
            self._last_reminder_poll = time.monotonic()
            now = datetime.now().astimezone()
            for reminder_id, message in self.agent.store.due_reminders(now):
                self.append(f"Reminder {reminder_id}: {message}")
                self.overlay.window.bell()
                threading.Thread(target=notify_reminder, args=(message,), daemon=True).start()
                self.agent.store.mark_reminder_delivered(reminder_id, now)
            if self.daily_briefing.get() and self.agent.store.claim_daily_briefing(now):
                from ..agent.personal import handle_personal

                briefing = handle_personal("morning briefing", self.agent.store, now)
                self.append("Jarvis briefing: " + briefing)
                threading.Thread(target=notify_reminder,
                                 args=(briefing, "Jarvis morning briefing"), daemon=True).start()
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "heard":
                    self.last_voice = value
                    self.append(f"[{datetime.now():%H:%M:%S}] You: {value}")
                elif kind == "ended":
                    self.session_end = value
                    self.append(f"[{datetime.now():%H:%M:%S}] {value}")
                elif kind == "text":
                    self.append(value)
                elif kind == "reply_begin":
                    self._write("Jarvis: ")
                    self._partial_start = self.log.index("end-1c")
                elif kind == "partial" and self._partial_start is not None:
                    self._write(value, self._partial_start)
                elif kind == "reply_final":
                    start, self._partial_start = self._partial_start, None
                    self._write(("" if start else "Jarvis: ") + value + "\n", start)
                elif kind == "status":
                    self.status.set(value)
                elif kind == "review":
                    request, answer = value
                    if not self.agent.stop.event.is_set():
                        answer["approved"] = messagebox.askyesno(
                            "Review voice transcript",
                            f"Heard:\n{request}\n\nSend this to Jarvis?",
                            parent=self.overlay.window, default="no")
                    answer["event"].set()
                elif kind == "done":
                    self._end_partial()
                    self.unlock_controls()
                elif kind == "tray":
                    if value == "show":
                        self.overlay.show()
                    elif value == "record":
                        self.record()
                    elif value == "pause" and self.busy:
                        self.agent.stop.toggle_pause()
                    elif value == "stop":
                        self.stop()
                    elif value == "exit":
                        self.close()
                        return
                elif kind == "approval":
                    name, arguments, answer = value
                    if not self.agent.stop.event.is_set():
                        answer["approved"] = messagebox.askyesno(
                            "Approve action", f"{name}\n\n{arguments}", parent=self.overlay.window)
                    answer["event"].set()
        except queue.Empty:
            pass
        if self.busy and self.agent.stop.event.is_set():
            self.status.set("Stopping")
        self.overlay.update()
        self.root.after(50, self.poll)

    def stop(self):
        if not self.busy:
            return
        self.agent.stop.stop()
        self.status.set("Stopping")

    def close(self):
        self.agent.stop.stop()
        self.tray.stop()
        self.root.destroy()


def main():
    root = tk.Tk()
    try:
        DesktopApp(root)
    except Exception as exc:
        messagebox.showerror("Jarvis configuration", str(exc), parent=root)
        root.destroy()
        return
    root.mainloop()


if __name__ == "__main__":
    main()

