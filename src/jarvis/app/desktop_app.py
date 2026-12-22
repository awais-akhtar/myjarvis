"""Windows desktop interface for the shared assistant runtime."""
import contextlib
import queue
import sqlite3
import threading
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk

from ..agent.commands import match_command, match_front_command, strip_address
from ..agent.intents import split_actions
from ..agent.listening import is_command, wants_to_exit, wants_to_stop
from ..agent.navigation_commands import NAVIGATION_TOOLS
from ..agent.wake import WAKE_ONLY
from ..config import WHISPER_MODEL, Settings
from ..tools.actions import routine_query
from .dashboard import build
from .factory import create_agent
from .hang_watch import watch as watch_for_hangs
from .live_view import LiveView
from .notifications import notify_reminder
from .side_overlay import SideOverlay
from .tray import Tray

TURN_PAUSES = {"Quick": 4, "Natural": 6, "Relaxed": 11}
ROUTINE_VOICE = NAVIGATION_TOOLS | {"read_screen", "understand_screen", "describe_screen", "show_numbers",
                                    "find_on_screen", "system_info", "open_folder", "steer_scroll"}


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
        self.turn_pause = tk.StringVar(value="Natural")
        self.review = tk.BooleanVar(value=False)
        self.review_transcripts = self.review.get()
        self.speaking = tk.BooleanVar(value=True)
        self.speak_enabled = True
        self.speaking.trace_add("write", self._update_voice_settings)
        self.review.trace_add("write", self._update_voice_settings)
        self.routine = tk.BooleanVar(value=False)
        self.allow_all = tk.BooleanVar(value=False)  # never saved: every start asks again
        self.allow_everything = False  # the worker thread reads this plain copy of the tick
        self.status = tk.StringVar(value="Ready")
        self.settings = Settings.load()
        self._partial_start = None
        self.agent = create_agent(self.settings, self.request_approval)
        self.live_view = LiveView(self)
        self.agent.extras.start_background()
        threading.Thread(target=self._warm_up, daemon=True).start()
        from ..voice.synthesis import use as use_voice
        use_voice(self.agent.extras.voice)
        watch_for_hangs(root, self.settings.data_dir / "hangs.log")
        self.agent.model.on_delta = lambda value: self.events.put(("partial", value))
        self.daily_briefing = tk.BooleanVar(value=self.agent.store.briefing_enabled())
        self.agent.progress = lambda name: self.events.put(("status", "Running · " + name.replace("_", " ")))
        hotkey = self.agent.stop.start_hotkey()
        root.title("Jarvis  |  Command Center")
        root.geometry("1120x740")
        root.minsize(960, 640)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._build_window()
        if not hotkey:
            self.append("Global stop hotkey unavailable. Use the Stop button.")
        else:
            self.append("Global stop hotkey: Ctrl+S.")
        takeover = self.agent.takeover
        takeover.on_takeover = lambda why: self.events.put(
            ("text", "You took over with the " + ("mouse" if why == "mouse" else "Escape key") + ", so I stopped."))
        if takeover.enabled and takeover.start():
            self.append("Taking over: move the mouse or press Escape twice while I work and I stop at once.")
        self.entry.focus_set()
        self.overlay = SideOverlay(self)
        self.tray = Tray(self.events)
        self.tray.start()
        self._last_reminder_poll = 0.0
        root.after(50, self.poll)

    def _build_window(self):
        build(self, TURN_PAUSES)

    def orb_click(self):
        if not self.busy:
            self.record(navigation=True)
        elif self.status.get() in {"Listening", "Hearing you", "Starting mic", "Transcribing"} or (
                self.status.get().startswith("Recording")):
            self.stop()
        else:
            self.agent.stop.toggle_pause()

    def set_routine(self):
        self.agent.controls.routine_enabled = self.routine.get() or self.allow_everything

    def set_allow_all(self):
        """Turn every permission box off or on. Turning them off is itself confirmed once."""
        wanted = self.allow_all.get()
        if wanted and not messagebox.askyesno(
                "Allow everything",
                "Jarvis will act without asking, including deleting, sending, shutting down and running commands. "
                "A misheard word or text on a web page could trigger one.\n\nTurn permission boxes off until "
                "Jarvis is closed?", parent=self.overlay.window, default="no"):
            self.allow_all.set(False)
            wanted = False
        self.allow_everything = wanted
        self.set_routine()

    def _update_voice_settings(self, *_):
        self.speak_enabled = self.speaking.get()
        self.review_transcripts = self.review.get()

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
        self.begin(voice=str(WHISPER_MODEL), navigation=navigation, handsfree=handsfree)

    def listen_handsfree(self):
        self.record(handsfree=True)

    def test_microphone(self):
        if self.busy:
            return
        self.lock_controls("Speaking")

        def work():
            stop = self.agent.stop.event
            try:
                from ..voice.audio import play_recording, record_test_audio
                from ..voice.synthesis import speak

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
        self._update_voice_settings()
        self.silence_blocks = TURN_PAUSES[self.turn_pause.get()]

        def work():
            try:
                if voice:
                    self.follow_up(voice, speak_replies, always=handsfree, single=not (navigation or handsfree))
                elif text:
                    self.respond(text, speak_replies)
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
        for button in self.session_buttons:
            button.configure(state="disabled")
        self.pace.configure(state="disabled")
        self.status.set(status)

    def unlock_controls(self):
        self.busy = False
        for button in self.session_buttons:
            button.configure(state="normal")
        if self.agent.stop.event.is_set() and not self.session_end:
            self.session_end = "Stopped"
        self.pace.configure(state="readonly")
        self.status.set(self.session_end or "Ready")

    def listen_turn(self, voice):
        from ..voice.recognition import listen_for

        self.events.put(("status", "Starting mic"))
        return listen_for(voice, self.agent.stop.event, silence_blocks=self.silence_blocks,
                          captions=self.agent.store.preference("voice_captions") == "1",
                          vocabulary=self.agent.store.preference("voice_vocabulary"),
                          progress=lambda state: self.events.put(("status", state)),
                          level=lambda value: self.events.put(("level", value)))

    def voice_corrected(self, transcript) -> bool:
        """"No, the other one" said while Jarvis works: keep it, and stop what is running so it can be redone."""
        if not self.agent.interrupted.submit(transcript):
            return False
        self.agent.stop.stop()
        return True

    def voice_stopped(self, transcript):
        self.events.put(("heard", transcript))
        self.events.put(("ended", "Voice stop"))

    def respond(self, request, speak_reply, interruptible=False):
        """Run one request, log the reply and optionally read it aloud."""
        self.events.put(("reply_begin", None))
        if interruptible:
            from ..voice.synthesis import monitor_stop
            self.events.put(("status", "Working · listening for stop or a correction"))
            response = self.agent.run_correctable(
                request, lambda: monitor_stop(self.agent.stop.event, self.voice_stopped, self.voice_corrected),
                lambda fix: self.events.put(("heard", fix)))
        else:
            response = self.agent.run(request)
        self.events.put(("reply_final", response))
        extras = self.agent.extras
        extras.voice.last_reply = response
        if speak_reply and not self.agent.stop.event.is_set() and not extras.voice.muted:
            from ..voice.synthesis import speak, speak_interruptible
            self.events.put(("status", "Speaking"))
            extras.echo.remember(response)  # so the microphone never mistakes Jarvis's own voice for a command
            extras.echo.mark_speaking_start()
            try:
                if interruptible:
                    speak_interruptible(response, self.agent.stop.event, self.voice_stopped)
                else:
                    speak(response, self.agent.stop.event)
            finally:
                extras.echo.mark_speaking_end()

    def run_spoken(self, request, speak_replies):
        """Review speech according to the session mode. Tool approvals always apply."""
        text = strip_address(request).strip(" .!?")
        if wants_to_stop(request):
            self.voice_stopped(request)
            self.agent.stop.event.set()
            return
        self.events.put(("heard", request))
        self.agent.extras.voice.last_heard = request
        if wants_to_exit(request):
            self.agent.stop.event.set()
            self.events.put(("tray", "exit"))
            return
        routine = self.agent.controls.routine_enabled and all(
            _routine(match_command(part)) for part in split_actions(text))
        if not self.review_transcripts or routine or self.review_voice(request):
            self.respond(request, speak_replies, interruptible=True)

    def follow_up(self, voice, speak_replies, always=False, single=False):
        """Continue the conversation or filter for commands until the user ends the session."""
        from ..voice.recognition import AudioRetry

        stop = self.agent.stop.event
        addressed = False
        try:
            while not stop.is_set():
                try:
                    request = self.listen_turn(voice)
                except AudioRetry as exc:
                    self.events.put(("text", str(exc)))
                    if single:
                        return
                    continue
                if stop.is_set():
                    return
                if not request:
                    continue
                extras = self.agent.extras
                if extras.echo.speaking or extras.echo.is_echo(request):
                    continue  # Jarvis heard itself
                if extras.dictation.active and not wants_to_stop(request):
                    say = extras.dictation.process(request)  # dictation types the words, and handles its own stop
                    if say:
                        self.events.put(("text", say))
                    continue
                if always and not extras.gate.accept(request):
                    continue  # silence hallucinations such as "thank you"
                if WAKE_ONLY.fullmatch(request.strip()):
                    addressed = True
                    self.events.put(("heard", request))
                    continue
                if wants_to_stop(request) or wants_to_exit(request):
                    self.run_spoken(request, speak_replies)
                    return
                known = self.agent.macros.library.names() if self.agent.macros is not None else ()
                if always and not addressed and not (
                        is_command(request, known)
                        or match_front_command(strip_address(request).strip(" .!?"), 0)):
                    continue  # overheard talk is not a command
                addressed = False
                try:
                    self.run_spoken(request, self.speak_enabled)
                except InterruptedError:
                    raise
                except Exception as exc:
                    if single:
                        raise
                    self.events.put(("text", "Error: " + str(exc)))  # one failed command does not end the session
                if single and not extras.dictation.active:
                    return
        finally:
            if stop.is_set():
                self.agent.extras.dictation.active = False  # or the next command would be typed, not obeyed

    def review_voice(self, request):
        """Require review of a spoken transcript before it can trigger actions."""
        if self.allow_everything:
            return True
        answer = {"approved": False, "event": threading.Event()}
        self.events.put(("review", (request, answer)))
        while not answer["event"].wait(0.1):
            if self.agent.stop.event.is_set():
                return False
        return answer["approved"] and not self.agent.stop.event.is_set()

    def _warm_up(self):
        """Load the speech and language models now, so the first order does not wait for them."""
        with contextlib.suppress(Exception):  # a missing model is reported when it is first needed
            self.agent.model.warm_up()

    def request_approval(self, name, arguments):
        import json
        sensitive = {"ask_larger_model", "radio", "sound", "compare_browser_connection", "restart_application",
                     "restart_service"}
        if (self.allow_everything and name not in sensitive
                and getattr(getattr(self, "agent", None), "solving", False) is not True):
            self.events.put(("text", f"Allowed automatically: {name}"))
            return True
        answer = {"approved": False, "event": threading.Event()}
        self.events.put(("approval", (name, json.dumps(arguments, ensure_ascii=False)[:4000], answer)))
        while not answer["event"].wait(0.1):
            if self.agent.stop.event.is_set():
                return False
        return answer["approved"] and not self.agent.stop.event.is_set()

    def poll(self):
        closing = False
        try:
            closing = self._poll_once()
        finally:
            if not closing:
                self.root.after(50, self.poll)  # one failed update must not freeze the window for good

    def _poll_once(self):
        """Deliver reminders and queued events; True once the window has been closed."""
        import time

        # Also during a session: hands-free can stay on all day. A reply being streamed is not interrupted.
        if self._partial_start is None and time.monotonic() - self._last_reminder_poll >= 1.0:
            self._last_reminder_poll = time.monotonic()
            with contextlib.suppress(sqlite3.Error):  # a locked database is tried again a second later
                self._deliver_reminders(datetime.now().astimezone())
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
                elif kind == "level":
                    self.show_level(value)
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
                        return True
                elif kind == "approval":
                    name, arguments, answer = value
                    if not self.agent.stop.event.is_set():
                        answer["approved"] = messagebox.askyesno(
                            "Approve action", f"{name}\n\n{arguments}", parent=self.overlay.window, default="no")
                    answer["event"].set()
        except queue.Empty:
            pass
        if self.busy and self.agent.stop.event.is_set():
            self.status.set("Stopping")
        self.overlay.update()
        return False

    def _deliver_reminders(self, now):
        for reminder_id, message in self.agent.store.due_reminders(now):
            self.append(f"Reminder {reminder_id}: {message}")
            self.overlay.window.bell()
            threading.Thread(target=notify_reminder, args=(message,), daemon=True).start()
            self.agent.store.mark_reminder_delivered(reminder_id, now)
        if self.daily_briefing.get() and self.agent.store.claim_daily_briefing(now):
            from ..agent.personal import handle_personal

            briefing = handle_personal("morning briefing", self.agent.store, now, planner=self.agent.extras.planner)
            self.append("Jarvis briefing: " + briefing)
            threading.Thread(target=notify_reminder,
                             args=(briefing, "Jarvis morning briefing"), daemon=True).start()

    def stop(self):
        if hasattr(self, "live_view"):
            self.live_view.close()
        if not self.busy:
            return
        self.agent.stop.stop()
        self.status.set("Stopping")

    def close(self):
        self.agent.stop.stop()  # running work stops first, then its helpers are shut down
        self.agent.takeover.close()
        try:
            self.live_view.close()
            with contextlib.suppress(Exception):  # a failing helper must not leave the window impossible to close
                self.agent.extras.shutdown()
            self.tray.stop()
        finally:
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

