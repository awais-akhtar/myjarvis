"""Undo puts back only what can be put back exactly, and says so about everything else."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from jarvis.agent.undo_commands import match_undo
from jarvis.tools import undo
from jarvis.tools.undo import UndoLog


def run(log, name, args=None, result=None):
    """What agent.execute does around a tool call."""
    args = args or {}
    log.before(name, args)
    log.record(name, args, {"say": "ok"} if result is None else result)


class SoundTests(unittest.TestCase):
    def test_volume_and_mute_are_put_back_exactly(self):
        endpoint = MagicMock()
        endpoint.GetMasterVolumeLevelScalar.return_value = 0.22
        endpoint.GetMute.return_value = 0
        log = UndoLog()
        with patch("jarvis.tools.machine._endpoint", return_value=endpoint):
            run(log, "volume", {"level": 80})
            result = log.undo()
        endpoint.SetMasterVolumeLevelScalar.assert_called_once_with(0.22, None)
        endpoint.SetMute.assert_called_once_with(False, None)
        self.assertTrue(result["verified"])
        self.assertIn("22 percent", result["say"])

    def test_reading_the_volume_is_not_a_change(self):
        log = UndoLog()
        with patch("jarvis.tools.machine._endpoint") as endpoint:
            run(log, "sound", {"action": "get"})
            run(log, "media_key", {"key": "playpause"})
        endpoint.assert_not_called()
        self.assertEqual(len(log), 0)
        self.assertIn("nothing to undo", log.undo()["say"].lower())

    def test_the_volume_keys_are_undone_too(self):
        endpoint = MagicMock()
        endpoint.GetMasterVolumeLevelScalar.return_value = 0.5
        endpoint.GetMute.return_value = 0
        log = UndoLog()
        with patch("jarvis.tools.machine._endpoint", return_value=endpoint):
            run(log, "media_key", {"key": "volumedown"})
        self.assertEqual(len(log), 1)


class SettingsTests(unittest.TestCase):
    def test_brightness_and_theme_are_restored(self):
        log = UndoLog()
        with patch("jarvis.tools.system.brightness", return_value={"brightness": 70, "verified": True}) as bright, \
                patch.object(undo, "_theme_state", return_value=[0, 1]), \
                patch.object(undo, "_write_theme", return_value=[0, 1]) as theme:
            run(log, "brightness", {"action": "set", "level": 20})
            run(log, "theme", {"mode": "light"})
            result = log.undo(2)
        theme.assert_called_once_with([0, 1])  # the two colour settings each go back to their own value
        self.assertEqual(bright.call_args_list[-1].args, ("set", 70))
        self.assertTrue(result["verified"])

    def test_display_mode_is_asked_for_but_never_called_verified(self):
        log = UndoLog()
        monitors = [{"left": 0, "top": 0}, {"left": 1280, "top": 0}]
        with patch("jarvis.tools.screens.monitors", return_value=monitors), \
                patch("jarvis.tools.machine.display_mode") as mode:
            run(log, "display_mode", {"mode": "duplicate"})
            result = log.undo()
        mode.assert_called_once_with("extend")
        self.assertFalse(result["verified"])
        self.assertIn("not confirmed", result["say"])


class WindowTests(unittest.TestCase):
    def test_a_window_goes_back_to_where_it_was(self):
        before = MagicMock(showCmd=1)
        log = UndoLog()
        with patch.object(undo, "_placement", return_value=before), \
                patch.object(undo, "_restore_placement", return_value=True) as back:
            run(log, "window_action", {"handle": 7, "action": "maximize"})
            run(log, "move_window_to_screen", {"handle": 7, "screen": "next"})
            result = log.undo(2)
        self.assertEqual(back.call_count, 2)
        back.assert_called_with(7, before)
        self.assertEqual(result["undone"], 2)

    def test_focus_is_no_change_and_closing_cannot_be_undone(self):
        log = UndoLog()
        with patch.object(undo, "_placement", return_value=MagicMock()):
            run(log, "window_action", {"handle": 7, "action": "focus"})
            self.assertEqual(len(log), 0)
            run(log, "window_action", {"handle": 7, "action": "close"})
        result = log.undo()
        self.assertEqual(result["undone"], 0)
        self.assertIn("cannot undo", result["say"])

    def test_a_window_that_has_gone_is_reported_not_faked(self):
        log = UndoLog()
        with patch.object(undo, "_placement", return_value=MagicMock()):
            run(log, "window_action", {"handle": 7, "action": "minimize"})
        with patch.object(undo, "_restore_placement", side_effect=RuntimeError("that window has been closed")):
            result = log.undo()
        self.assertFalse(result["verified"])
        self.assertIn("could not undo", result["say"])


class FolderTests(unittest.TestCase):
    def make(self, here):
        window = MagicMock()
        window.Document.Folder.Self.Path = here
        return window

    def test_a_folder_jarvis_made_is_removed_while_empty(self):
        with tempfile.TemporaryDirectory() as here:
            (Path(here) / "Keep").mkdir()
            log = UndoLog()
            with patch("jarvis.tools.explorer._current", return_value=self.make(here)):
                log.before("new_folder", {"name": "Trip"})
                (Path(here) / "Trip").mkdir()
                log.record("new_folder", {"name": "Trip"}, {"say": "Created Trip."})
                result = log.undo()
            self.assertFalse((Path(here) / "Trip").exists())
            self.assertTrue((Path(here) / "Keep").is_dir())
            self.assertTrue(result["verified"])

    def test_a_folder_that_now_holds_something_is_left_alone(self):
        with tempfile.TemporaryDirectory() as here:
            log = UndoLog()
            with patch("jarvis.tools.explorer._current", return_value=self.make(here)):
                log.before("new_folder", {})
                (Path(here) / "New folder").mkdir()
                log.record("new_folder", {}, {"say": "Created New folder."})
            (Path(here) / "New folder" / "notes.txt").write_text("mine")
            result = log.undo()
            self.assertTrue((Path(here) / "New folder" / "notes.txt").is_file())
            self.assertFalse(result["verified"])
            self.assertIn("left it alone", result["say"])

    def test_nothing_is_removed_when_jarvis_cannot_tell_what_it_made(self):
        with tempfile.TemporaryDirectory() as here:
            (Path(here) / "Trip").mkdir()
            log = UndoLog()
            with patch("jarvis.tools.explorer._current", return_value=self.make(here)):
                run(log, "new_folder", {"name": "Trip"})  # nothing new appeared
            result = log.undo()
            self.assertTrue((Path(here) / "Trip").is_dir())
            self.assertIn("cannot undo", result["say"])


class HistoryTests(unittest.TestCase):
    def test_only_the_last_twenty_changes_are_kept(self):
        log = UndoLog()
        with patch.object(undo, "_theme_state", return_value=[1, 1]):
            for _ in range(30):
                run(log, "theme", {"mode": "dark"})
        self.assertEqual(len(log), 20)

    def test_a_failed_call_leaves_nothing_to_undo(self):
        log = UndoLog()
        with patch.object(undo, "_theme_state", return_value=[1, 1]):
            run(log, "theme", {"mode": "blue"}, {"error": "The theme is dark or light"})
        self.assertEqual(len(log), 0)

    def test_an_unreadable_state_is_reported_as_not_undoable(self):
        log = UndoLog()
        with patch.object(undo, "_theme_state", side_effect=OSError("no registry")):
            run(log, "theme", {"mode": "dark"})
        self.assertIn("could not read", log.undo()["say"])

    def test_undo_stops_at_a_change_it_cannot_reverse_and_does_not_skip_it(self):
        log = UndoLog()
        with patch.object(undo, "_theme_state", return_value=[1, 1]), \
                patch.object(undo, "_write_theme", return_value=[1, 1]) as theme:
            run(log, "theme", {"mode": "dark"})
            run(log, "save_document", {"path": "a.docx"})
            first = log.undo(3)
            self.assertEqual((first["undone"], theme.call_count), (0, 0))
            self.assertIn("a file was saved", first["say"])
            self.assertEqual(log.undo()["undone"], 1)  # the older change is reachable by asking again

    def test_undoing_is_not_itself_recorded(self):
        log = UndoLog()
        run(log, "undo", {"count": 1})
        self.assertEqual(len(log), 0)

    def test_count_is_bounded_and_newest_comes_first(self):
        order = []
        log = UndoLog()
        for number in range(3):
            log._steps.append(undo.Step(f"step {number}", lambda n=number: order.append(n) or True))
        result = log.undo(99)
        self.assertEqual(order, [2, 1, 0])
        self.assertIn("nothing more to undo", result["say"])


class PhraseTests(unittest.TestCase):
    def test_spoken_undo_requests(self):
        for said, count in (("undo that", 1), ("Undo it", 1), ("undo the last thing", 1), ("undo the last", 1),
                            ("undo the last 3 things", 3), ("undo the last three things", 3), ("undo 2 changes", 2),
                            ("take that back", 1), ("put it back", 1), ("revert that.", 1)):
            with self.subTest(said=said):
                call = match_undo(said)
                self.assertEqual((call.name, call.arguments), ("undo", {"count": count}))

    def test_a_bare_undo_and_other_sentences_are_left_alone(self):
        for said in ("undo", "I will undo that later", "undo the last paragraph", "set a timer"):
            with self.subTest(said=said):
                self.assertIsNone(match_undo(said))


if __name__ == "__main__":
    unittest.main()
