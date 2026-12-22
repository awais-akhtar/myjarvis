"""Record and replay: what is kept, what is refused, and that replay still goes through approval."""
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from jarvis.agent import macros
from jarvis.agent.macro_commands import match_macro
from jarvis.models.types import Call


def call(tool, **arguments):
    return Call("t", tool, arguments)


class PhraseTests(unittest.TestCase):
    def test_the_spoken_commands(self):
        for said, tool, arguments in (
                ("start recording", "macro_start", {}),
                ("Record a macro", "macro_start", {}),
                ("stop recording and call it Morning Setup", "macro_stop", {"name": "morning setup"}),
                ("save the recording as news", "macro_stop", {"name": "news"}),
                ("stop recording", "macro_stop", {}),
                ("list my recordings", "macro_list", {}),
                ("delete the recording morning setup", "macro_delete", {"name": "morning setup"}),
                ("run the macro morning setup", "macro_run", {"name": "morning setup"})):
            with self.subTest(said=said):
                found = match_macro(said)
                self.assertEqual((found.name, found.arguments), (tool, arguments))

    def test_a_bare_run_needs_a_recording_of_that_name(self):
        self.assertIsNone(match_macro("run morning setup"))
        self.assertIsNone(match_macro("run chrome", known=["morning setup"]))
        self.assertEqual(match_macro("run Morning Setup", known=["morning setup"]).name, "macro_run")


class RecorderTests(unittest.TestCase):
    def recorder(self):
        recorder = macros.Recorder(title_of=lambda handle: "Notes - Notepad")
        recorder.start()
        return recorder

    def test_only_successful_actions_are_kept(self):
        recorder = self.recorder()
        recorder.add(call("open_app", app="Notepad"), {"launched": "Notepad"})
        recorder.add(call("open_app", app="Nothing"), {"error": "not found"})
        recorder.add(call("list_windows"), [])
        recorder.add(call("input_action", handle=5, action="type", text="Hello there"), {"performed": "type"})
        steps, _ = recorder.stop()
        self.assertEqual([s["tool"] for s in steps], ["open_app", "input_action"])
        self.assertEqual(steps[1]["window"], "Notes - Notepad")

    def test_nothing_is_recorded_when_not_recording(self):
        recorder = macros.Recorder()
        recorder.add(call("undo", count=1), {})  # taking something back is never a step of a routine
        recorder.add(call("open_app", app="Notepad"), {})
        recorder.start()
        self.assertEqual(recorder.stop()[0], [])

    def test_commands_power_and_the_clipboard_are_never_recorded(self):
        recorder = self.recorder()
        for tool, arguments in (("run_command", {"argv": "[]"}), ("power", {"action": "shut down"}),
                                ("clipboard", {"action": "read"}), ("macro_run", {"name": "x"})):
            recorder.add(call(tool, **arguments), {})
        recorder.add(call("press_key", handle=5, key="ctrl+v"), {})
        steps, skipped = recorder.stop()
        self.assertEqual(steps, [])
        self.assertEqual(skipped, ["press_key (paste)"])

    def test_text_that_looks_like_a_password_is_left_out(self):
        recorder = self.recorder()
        for text in ("my password is cat", "Tr0ub4dor&3", "sk-AbC123xyz-9"):
            recorder.add(call("input_action", handle=5, action="type", text=text), {})
        recorder.add(call("input_action", handle=5, action="type", text="Meeting notes for Monday"), {})
        recorder.add(call("save_document", handle=5, path=r"C:\Users\me\Report2024.docx"), {})
        steps, skipped = recorder.stop()
        self.assertEqual(len(skipped), 3)
        self.assertEqual([s["tool"] for s in steps], ["input_action", "save_document"])

    def test_a_recording_has_a_size_limit(self):
        recorder = self.recorder()
        with patch.object(macros, "MAX_STEPS", 1):
            recorder.add(call("open_app", app="a"), {})
            with self.assertRaisesRegex(ValueError, "at most"):
                recorder.add(call("open_app", app="b"), {})


class LibraryTests(unittest.TestCase):
    def test_save_load_list_delete(self):
        with tempfile.TemporaryDirectory() as folder:
            library = macros.Library(folder)
            self.assertEqual(library.names(), [])
            library.save("Morning Setup", [{"tool": "open_app", "arguments": {"app": "Notepad"}}])
            self.assertEqual(library.names(), ["morning setup"])
            self.assertEqual(library.load("morning setup")[0]["tool"], "open_app")
            with self.assertRaisesRegex(ValueError, "already exists"):
                library.save("morning setup", [])
            library.delete("Morning setup")
            with self.assertRaisesRegex(ValueError, "no recording"):
                library.load("morning setup")

    def test_names_cannot_escape_the_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            for bad in ("../x", "a/b", "", "x" * 60, ".."):
                with self.assertRaises(ValueError):
                    macros.Library(folder).save(bad, [])

    def test_a_damaged_file_is_reported(self):
        with tempfile.TemporaryDirectory() as folder:
            library = macros.Library(folder)
            library.folder.mkdir()
            (library.folder / "bad.json").write_text("{not json", encoding="utf-8")
            self.assertEqual(library.names(), [])
            with self.assertRaisesRegex(ValueError, "damaged"):
                library.load("bad")


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.library = macros.Library(self.folder.name)
        self.library.save("setup", [
            {"tool": "open_app", "arguments": {"app": "Notepad"}},
            {"tool": "input_action", "arguments": {"handle": 1, "action": "type", "text": "Hi"},
             "window": "Notes - Notepad"}])

    def agent(self, results=None):
        agent = MagicMock()
        agent.stop.event.wait.return_value = False
        self.calls = []

        def execute(item):
            self.calls.append((item.name, item.arguments))
            if item.name == "list_windows":
                return [{"title": "Notes - Notepad", "handle": 42}, {"title": "Other", "handle": 7}]
            return (results or {}).get(item.name, {"ok": True})

        agent.execute.side_effect = execute
        return agent

    def test_every_step_goes_through_execute_with_the_window_found_again(self):
        result = macros.replay(self.agent(), self.library, "setup")
        self.assertTrue(result["verified"])
        self.assertEqual([c for c in self.calls if c[0] != "list_windows"],
                         [("open_app", {"app": "Notepad"}),
                          ("input_action", {"handle": 42, "action": "type", "text": "Hi"})])

    def test_unverified_or_held_result_stops_the_replay(self):
        for blocked in ({"held": True}, {"verified": False}):
            result = macros.replay(self.agent({"open_app": blocked}), self.library, "setup")
            self.assertFalse(result["verified"])
            self.assertEqual([c[0] for c in self.calls], ["open_app"])

    def test_a_declined_step_stops_the_replay(self):
        result = macros.replay(self.agent({"open_app": {"error": "User declined action"}}), self.library, "setup")
        self.assertFalse(result["verified"])
        self.assertIn("step 1 of 2", result["say"])
        self.assertEqual([c[0] for c in self.calls], ["open_app"])

    def test_a_missing_window_stops_the_replay_without_guessing(self):
        agent = self.agent()
        agent.execute.side_effect = lambda item: [] if item.name == "list_windows" else {"ok": True}
        with patch("jarvis.util.waiting.time.monotonic", side_effect=[0, 0, 2]):
            result = macros.replay(agent, self.library, "setup")
        self.assertIn("exactly one open window", result["say"])

    def test_forbidden_tools_in_a_file_are_not_run(self):
        self.library.save("sneaky", [{"tool": "run_command", "arguments": {"argv": "[]"}}])
        agent = self.agent()
        result = macros.replay(agent, self.library, "sneaky")
        self.assertFalse(result["verified"])
        agent.execute.assert_not_called()

    def test_replay_is_refused_while_recording(self):
        recorder = macros.Recorder()
        recorder.start()
        with self.assertRaisesRegex(ValueError, "Stop recording"):
            macros.replay(self.agent(), self.library, "setup", recorder)


class BoardTests(unittest.TestCase):
    def test_a_clashing_name_keeps_the_recording_going(self):
        with tempfile.TemporaryDirectory() as folder:
            board = macros.MacroBoard(folder)
            board.library.save("one", [])
            board.start()
            board.recorder.add(call("open_app", app="Notepad"), {})
            with self.assertRaisesRegex(ValueError, "already exists"):
                board.stop("one")
            self.assertTrue(board.recorder.active)
            self.assertIn("Saved 'two' with 1 step", board.stop("two")["say"])

    def test_stopping_needs_a_name_and_an_empty_recording_saves_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            board = macros.MacroBoard(folder)
            with self.assertRaisesRegex(ValueError, "not recording"):
                board.stop("x")
            board.start()
            with self.assertRaisesRegex(ValueError, "call it"):
                board.stop("")
            self.assertIn("Nothing was recorded", board.stop("x")["say"])
            self.assertEqual(board.library.names(), [])

    def test_skipped_private_steps_are_reported(self):
        with tempfile.TemporaryDirectory() as folder:
            board = macros.MacroBoard(folder)
            board.start()
            board.recorder.add(call("open_app", app="Notepad"), {})
            board.recorder.add(call("input_action", handle=1, action="type", text="Tr0ub4dor&3"), {})
            self.assertIn("looks like a password", board.stop("login")["say"])

    def test_what_was_just_done_can_be_saved_without_having_started_recording(self):
        with tempfile.TemporaryDirectory() as folder:
            board = macros.MacroBoard(folder)
            recorder = board.recorder
            recorder.new_turn()
            recorder.add(call("open_app", app="Notepad"), {})
            recorder.new_turn()
            recorder.add(call("open_app", app="Paint"), {})
            recorder.add(call("input_action", handle=1, action="type", text="hello there"), {})
            recorder.add(call("input_action", handle=1, action="type", text="Tr0ub4dor&3"), {})  # a password
            self.assertIn("Saved 'paint demo' with 2 steps", board.save_last("paint demo")["say"])
            self.assertIn("with 2 steps", board.save_last("last two", 2)["say"])
            self.assertEqual([s["tool"] for s in board.library.load("paint demo")], ["open_app", "input_action"])

    def test_nothing_to_save_and_saving_while_recording_are_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            board = macros.MacroBoard(folder)
            with self.assertRaisesRegex(ValueError, "not done anything"):
                board.save_last("empty")
            board.start()
            with self.assertRaisesRegex(ValueError, "Stop recording first"):
                board.save_last("busy")

    def test_the_phrases_for_saving_and_running_routines(self):
        self.assertEqual(match_macro("remember that as netflix night").arguments, {"name": "netflix night", "count": 0})
        self.assertIsNone(match_macro("remember that Lighthouse uses blue glass"))
        self.assertEqual(match_macro("save the last five steps as setup").arguments, {"name": "setup", "count": 5})
        self.assertEqual(match_macro("call that my morning routine").arguments["name"], "morning")
        self.assertEqual(match_macro("do my netflix night routine", ["netflix night"]).name, "macro_run")
        self.assertIsNone(match_macro("do my gym routine", ["netflix night"]))
        self.assertEqual(match_macro("list my routines").name, "macro_list")


if __name__ == "__main__":
    unittest.main()
