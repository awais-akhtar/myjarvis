"""Regression tests for faults found while reviewing the app, voice and front ends."""
import json
import sys
import threading
import unittest
from datetime import datetime
from unittest.mock import MagicMock, patch

from jarvis.app import cli, desktop_app
from jarvis.app.desktop_app import DesktopApp
from jarvis.voice import synthesis
from jarvis.voice.echo import EchoGuard, Gate
from jarvis.voice.recognition import AudioRetry
from jarvis.voice.state import VoiceState


def session(*heard):
    """A stand-in app whose microphone returns ``heard`` in turn and then stops the session."""
    app = MagicMock()
    stop = threading.Event()
    app.agent.stop.event = stop
    extras = app.agent.extras
    extras.echo, extras.gate = EchoGuard(), Gate()
    extras.dictation.active = False
    app.agent.macros = None
    queue = list(heard)

    def listen(_voice):
        if not queue:
            stop.set()
            return ""
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    app.listen_turn = listen
    return app


class VoiceFilterTests(unittest.TestCase):
    def test_one_word_commands_pass_the_gate(self):
        gate = Gate()
        for word in ("stop", "copy", "Paste.", "back", "mute", "undo", "minimize", "Jarvis"):
            self.assertTrue(gate.accept(word), word)
        for junk in ("you", "thank you", "okay", "goodbye", "banana", "the"):
            self.assertFalse(gate.accept(junk), junk)

    def test_echo_guard_never_swallows_stop_or_part_words(self):
        guard = EchoGuard()
        guard.remember("Dictation on. Say stop dictation to finish.")
        guard.remember("Copied the text")
        for said in ("stop", "stop dictation", "copy"):
            self.assertFalse(guard.is_echo(said), said)
        self.assertTrue(guard.is_echo("say stop dictation to finish"))

    def test_handsfree_runs_a_one_word_key_command(self):
        app = session("copy")
        DesktopApp.follow_up(app, "model", False, always=True)
        app.run_spoken.assert_called_once()


class SessionTests(unittest.TestCase):
    def test_bad_audio_or_a_failed_command_does_not_end_the_session(self):
        app = session(AudioRetry("Long audio."), "open notepad", "open paint")
        app.run_spoken.side_effect = [RuntimeError("model down"), None]
        DesktopApp.follow_up(app, "model", False, always=True)
        self.assertEqual(app.run_spoken.call_count, 2)
        app.events.put.assert_any_call(("text", "Error: model down"))

    def test_stopping_leaves_dictation_mode(self):
        app = session()
        app.agent.extras.dictation.active = True
        DesktopApp.follow_up(app, "model", False)
        self.assertFalse(app.agent.extras.dictation.active)


class WindowTests(unittest.TestCase):
    def test_a_failed_poll_is_still_rescheduled(self):
        app = MagicMock()
        app._poll_once.side_effect = RuntimeError("boom")
        with self.assertRaises(RuntimeError):
            DesktopApp.poll(app)
        app.root.after.assert_called_once()

    def test_reminders_arrive_during_a_session(self):
        app = MagicMock()
        app.busy, app._partial_start, app._last_reminder_poll = True, None, 0.0
        app.events.get_nowait.side_effect = desktop_app.queue.Empty
        DesktopApp._poll_once(app)
        app._deliver_reminders.assert_called_once()
        self.assertIsInstance(app._deliver_reminders.call_args.args[0], datetime)

    def test_close_survives_a_failing_helper(self):
        app = MagicMock()
        app.agent.extras.shutdown.side_effect = RuntimeError("browser gone")
        DesktopApp.close(app)
        app.root.destroy.assert_called_once()

    def test_approval_after_stop_is_refused(self):
        app = MagicMock()
        app.allow_everything = False
        app.agent.stop.event = threading.Event()

        def answer(item):
            item[1][2]["approved"] = True
            app.agent.stop.event.set()
            item[1][2]["event"].set()

        app.events.put.side_effect = answer
        self.assertFalse(DesktopApp.request_approval(app, "delete_file", {}))


class SpeechSettingTests(unittest.TestCase):
    def test_rate_and_volume_reach_the_speech_engine(self):
        self.addCleanup(synthesis.use, None)
        synthesis.use(VoiceState(rate=250, volume=0.5))
        with patch.object(synthesis, "_run_script", side_effect=OSError("off")) as run, \
                self.assertRaises(RuntimeError):
            synthesis.synthesize("hello")
        request = json.loads(run.call_args.args[1])
        self.assertEqual((request["rate"], request["volume"]), (3, 50))


class CliTests(unittest.TestCase):
    def test_a_stop_ends_the_request_not_the_program_and_helpers_are_shut_down(self):
        agent = MagicMock()
        agent.stop.event = threading.Event()
        agent.run.side_effect = [InterruptedError(), "done"]
        with patch.object(sys, "argv", ["jarvis"]), patch.object(cli.Settings, "load"), \
                patch.object(cli, "create_agent", return_value=agent), \
                patch.object(synthesis, "use"), patch("builtins.input", side_effect=["one", "two", "/exit"]), \
                patch("builtins.print"):
            cli.main()
        self.assertEqual(agent.run.call_count, 2)
        agent.extras.shutdown.assert_called_once()


if __name__ == "__main__":
    unittest.main()
