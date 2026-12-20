"""A spoken session of moving around: Start, drives, folders, back, scrolling and what comes next."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from jarvis.agent.commands import match_command, strip_address
from jarvis.tools import explorer


def setUpModule():
    """No test may move the real mouse: Explorer's own API is used instead of pressing its controls."""
    from unittest import mock
    patcher = mock.patch("jarvis.tools.explorer.GLIDE", False)
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)


class PhraseTests(unittest.TestCase):
    def test_repeated_selection_and_numbered_followup(self):
        from jarvis.agent.intents import split_actions
        parts = split_actions("open this one, open that one, okay, go back")
        self.assertEqual([match_command(p).name for p in parts], ["open_item", "open_item", "go_back"])
        call = match_command(strip_address("open number three"))
        self.assertEqual(call.arguments, {"number": 3, "action": "click"})
        self.assertEqual(match_command("what do you see?").name, "describe_screen")
        self.assertEqual(match_command("put labels over the clickable parts of my screen").name, "show_numbers")

    def test_missing_selection_asks_for_a_number_and_halts(self):
        from jarvis.agent.loop import Agent
        agent = Agent(None, {"show_numbers": MagicMock()}, MagicMock(), MagicMock(), None)
        agent.execute = MagicMock(side_effect=[{"error": "Select one", "selection_needed": True},
                                               {"say": "Numbered four buttons."}])
        self.assertIn("Which one", agent.run("open this one, okay, go back"))
        self.assertEqual([c.args[0].name for c in agent.execute.call_args_list], ["open_item", "show_numbers"])

    def test_failed_drive_stops_the_sequence(self):
        from jarvis.agent.loop import Agent
        agent = Agent(None, {}, MagicMock(), MagicMock(), None, planning=True)
        agent.execute = MagicMock(side_effect=[{"verified": True, "say": "Opened."}, {"error": "No drive"}])
        result = agent.run("Jarvis, open my computer, go on D drive, back")
        self.assertIn("No drive", result)
        self.assertEqual([c.args[0].name for c in agent.execute.call_args_list], ["open_place", "open_place"])

    def test_screen_question_uses_current_window(self):
        from jarvis.tools import reading
        call = match_command(strip_address("JAVIS, look at my screen. Why is save disabled?"))
        self.assertEqual(call.name, "describe_screen")
        describe = MagicMock(return_value="No file selected.")
        with patch.object(reading, "_target", return_value=32), \
                patch.object(reading, "recognise", return_value=[[{"text": "Read-only"}]]) as ocr, \
                patch.object(reading, "_capture", return_value=(MagicMock(), (0, 0))) as capture:
            result = reading.describe_screen(**call.arguments, describe=describe)
        capture.assert_called_once_with(32)
        ocr.assert_called_once()
        self.assertIn("Read-only", describe.call_args.args[1])
        self.assertIn("why is save disabled", describe.call_args.args[1].lower())
        self.assertEqual(result["say"], "No file selected.")

    def test_ocr_fallback_does_not_swallow_stop(self):
        from jarvis.tools import reading
        with patch.object(reading, "_target", return_value=32), \
                patch.object(reading, "recognise", return_value=[[{"text": "Disk full"}]]), \
                patch.object(reading, "_capture", return_value=(MagicMock(), (0, 0))):
            result = reading.describe_screen(describe=MagicMock(side_effect=RuntimeError))
            self.assertIn("Disk full", result["say"])
            with self.assertRaises(InterruptedError):
                reading.describe_screen(describe=MagicMock(side_effect=InterruptedError))

    def test_navigation_chain_preserves_names(self):
        from jarvis.agent.intents import split_actions
        parts = split_actions('open my computer, go on C drive, back and then go on D drive, open folder "A and Back"')
        self.assertEqual([match_command(part).name for part in parts],
                         ["open_place", "open_place", "go_back", "open_place", "open_item"])
        self.assertEqual(match_command("double click it").arguments["action"], "double")

    def test_the_spoken_session_is_understood(self):
        for said, tool, arguments in (
                ("Jarvis, open my computer", "open_place", {"place": "computer"}),
                ("press start button", "system_key", {"key": "start"}),
                ("open file explorer", "open_place", {"place": "computer"}),
                ("go on C drive", "open_place", {"place": "C"}),
                ("go to drive D", "open_place", {"place": "D"}),
                ("back", "go_back", {}),
                ("go up", "go_up", {}),
                ("open this folder", "open_item", {}),
                ("open folder Projects", "open_item", {"name": "Projects"}),
                ("open the Trip folder", "open_item", {"name": "Trip"}),
                ("new folder", "new_folder", {}),
                ("create a new folder called Trip", "new_folder", {"name": "Trip"}),
                ("scroll down", "steer_scroll", {"direction": "down", "amount": "normal"}),
                ("scroll left a little", "steer_scroll", {"direction": "left", "amount": "small"}),
                ("open my Chrome browser", "open_app", {"app": "Chrome"})):
            with self.subTest(said=said):
                text = strip_address(said)
                call = match_command(text)  # no window named: the one in front is meant
                self.assertEqual((call.name, call.arguments), (tool, arguments))

    def test_known_folders_still_open_as_before(self):
        self.assertEqual(match_command("open downloads folder").name, "open_folder")


class ExplorerTests(unittest.TestCase):
    def test_wrong_folder_never_verifies(self):
        window = MagicMock(Busy=False)
        window.Document.Folder.Self.Path = "C:\\"
        with patch.object(explorer, "_explorers", return_value={1: window}), \
                patch.object(explorer.time, "monotonic", side_effect=[0, 1, 10]), \
                patch.object(explorer.time, "sleep"), self.assertRaisesRegex(ValueError, "did not confirm"):
            explorer._wait_location(1, expected="D:\\")

    def test_a_new_folder_never_replaces_one(self):
        with tempfile.TemporaryDirectory() as here:
            window = MagicMock()
            window.Document.Folder.Self.Path = here
            (Path(here) / "Trip").mkdir()
            with patch.object(explorer, "_current", return_value=window):
                explorer.new_folder("Trip")
                for bad in ("a/b", "..", "con:"):
                    with self.assertRaises(ValueError):
                        explorer.new_folder(bad)
            self.assertTrue((Path(here) / "Trip (2)").is_dir())

    def test_programs_are_not_opened(self):
        item = MagicMock(IsFolder=False, Path=r"C:\x\setup.exe")
        item.Name = "setup.exe"
        window = MagicMock()
        window.Document.SelectedItems.return_value.Count = 1
        window.Document.SelectedItems.return_value.Item.return_value = item
        with patch.object(explorer, "_current", return_value=window), patch("os.startfile") as start, \
                self.assertRaisesRegex(ValueError, "folders and documents"):
            explorer.open_item()
        start.assert_not_called()

    def test_an_unknown_drive_is_reported(self):
        with self.assertRaisesRegex(ValueError, "no 1 drive|There is no"):
            explorer.open_place("1")


class FollowUpTests(unittest.TestCase):
    """After a spoken command Jarvis keeps listening until the user has nothing more."""

    def app(self, routine):
        from jarvis.app import desktop_app
        cls = next(v for v in vars(desktop_app).values() if isinstance(v, type) and hasattr(v, "follow_up"))
        app = MagicMock()
        app.agent.controls.routine_enabled = routine
        app.review_transcripts = True
        app.speak_enabled = False
        app.agent.stop.event.is_set.return_value = False
        extras = app.agent.extras
        extras.echo.speaking, extras.echo.is_echo.return_value = False, False
        extras.dictation.active, extras.gate.accept.return_value = False, True
        app.run_spoken = lambda request, speak: cls.run_spoken(app, request, speak)
        app.listen_turn = lambda voice: cls.listen_turn(app, voice)
        app.voice_stopped = lambda transcript: cls.voice_stopped(app, transcript)
        return cls, app

    def test_exit_is_distinct_from_stop(self):
        cls, app = self.app(routine=True)
        cls.run_spoken(app, "Exit Jarvis.", False)
        app.events.put.assert_called_with(("tray", "exit"))
        app.respond.assert_not_called()

    def test_handsfree_stop_is_recorded(self):
        cls, app = self.app(routine=True)
        with patch("jarvis.voice.recognition.listen_for", return_value="Stop!"):
            cls.follow_up(app, "model", False, always=True)
        app.events.put.assert_any_call(("heard", "Stop!"))
        app.events.put.assert_called_with(("ended", "Voice stop"))
        app.respond.assert_not_called()

    def test_speech_and_transcription(self):
        cls, app = self.app(routine=True)

        def capture(*args, progress, **kwargs):
            progress("Listening")
            progress("Hearing you")
            progress("Transcribing")
            return "Go back"

        with patch("jarvis.voice.recognition.listen_for", side_effect=capture):
            self.assertEqual(cls.listen_turn(app, "model"), "Go back")
        app.events.put.assert_any_call(("status", "Hearing you"))
        app.events.put.assert_called_with(("status", "Transcribing"))

    def test_conversation_does_not_prompt_between_turns(self):
        cls, app = self.app(routine=False)
        app.review_transcripts = False
        with patch("jarvis.voice.recognition.listen_for", side_effect=["Hello", "", "Tell me more", "Stop"]), \
                patch("jarvis.voice.synthesis.speak_interruptible") as prompt:
            cls.follow_up(app, "model", True)
        prompt.assert_not_called()
        app.review_voice.assert_not_called()
        self.assertEqual(app.respond.call_count, 2)
        app.agent.stop.event.set.assert_called_once()

    def test_it_listens_again_until_told_that_is_all(self):
        cls, app = self.app(routine=True)
        heard = iter(["scroll down", "", "go back", "Jarvis, that's all"])
        with patch("jarvis.voice.recognition.listen_for", side_effect=lambda *a, **k: next(heard)):
            cls.follow_up(app, "model", False)
        self.assertEqual(app.respond.call_count, 2)
        app.review_voice.assert_not_called()  # moving around needs no click with routine controls on

    def test_stop_ends_navigation_without_review(self):
        for phrase in ("Stop.", "Jarvis, stop!"):
            cls, app = self.app(routine=True)
            cls.run_spoken(app, phrase, False)
            app.agent.stop.event.set.assert_called_once()
            app.review_voice.assert_not_called()
            app.respond.assert_not_called()

    def test_anything_else_is_still_reviewed(self):
        cls, app = self.app(routine=True)
        app.review_voice.return_value = False
        cls.run_spoken(app, "close this window", False)
        app.review_voice.assert_called_once()
        app.respond.assert_not_called()

    def test_routine_screen_requests_and_sensitive_chains(self):
        cls, app = self.app(routine=True)
        cls.run_spoken(app, "Jarvis, describe my screen", False)
        app.respond.assert_called_once()
        app.review_voice.assert_not_called()
        app.review_voice.return_value = False
        cls.run_spoken(app, "go on D drive, new folder", False)
        app.review_voice.assert_called_once()
        app.respond.assert_called_once()

    def test_without_routine_controls_every_request_is_reviewed(self):
        cls, app = self.app(routine=False)
        app.review_voice.return_value = True
        cls.run_spoken(app, "scroll down", False)
        app.review_voice.assert_called_once()

    def test_wake_word_alone_waits_for_the_request_in_every_mode(self):
        for flags in ({}, {"single": True}, {"always": True}):
            with self.subTest(flags=flags):
                cls, app = self.app(routine=False)
                app.review.get.return_value = False
                app.speaking.get.return_value = False
                cls._update_voice_settings(app)
                with patch("jarvis.voice.recognition.listen_for",
                           side_effect=["Jarvis.", "", "How are you?", "Stop."]) as listen:
                    cls.follow_up(app, "model", False, **flags)
                app.respond.assert_called_once_with("How are you?", False, interruptible=True)
                self.assertEqual(listen.call_count, 3 if flags.get("single") else 4)
                app.review_voice.assert_not_called()

    def test_optional_review_happens_before_model_translation(self):
        cls, app = self.app(routine=True)
        app.review_voice.return_value = False
        cls.run_spoken(app, "identify the regional format of this pc", False)
        app.review_voice.assert_called_once()
        app.respond.assert_not_called()


if __name__ == "__main__":
    unittest.main()
