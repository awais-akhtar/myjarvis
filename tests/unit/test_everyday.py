"""Layouts, filing, weather, word meanings and focus mode."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from jarvis.agent.commands import match_command, strip_address
from jarvis.tools import explorer, filing, lookup
from jarvis.tools.focus_mode import FocusMode
from jarvis.tools.layouts import Layouts


class PhraseTests(unittest.TestCase):
    def test_phrases_reach_their_tools(self):
        for said, tool, arguments in (
                ("save this layout as work", "save_layout", {"name": "work"}),
                ("restore layout work", "restore_layout", {"name": "work"}),
                ("restore my coding layout", "restore_layout", {"name": "coding"}),
                ("show the desktop", "show_desktop", {}), ("minimize all windows", "show_desktop", {}),
                ("switch to the next window", "switch_window", {"direction": "next"}),
                ("go to the last window", "switch_window", {"direction": "previous"}),
                ("rename this file to report", "rename_selected", {"new_name": "report"}),
                ("delete this file", "recycle_selected", {}), ("copy the file path", "copy_path", {}),
                ("open the latest download", "open_latest_download", {}),
                ("empty the recycle bin", "empty_recycle_bin", {}),
                ("what's the weather in London", "weather", {"city": "London"}),
                ("define serendipity", "define", {"word": "serendipity"}),
                ("what does ephemeral mean", "define", {"word": "ephemeral"}),
                ("focus mode for 25 minutes", "focus_start", {"minutes": 25}),
                ("end focus mode", "focus_stop", {})):
            with self.subTest(said=said):
                call = match_command(strip_address(said))
                self.assertEqual((call.name, call.arguments), (tool, arguments))


class FilingTests(unittest.TestCase):
    def selected(self, path):
        window = MagicMock()
        window.Document.SelectedItems.return_value.Count = 1
        window.Document.SelectedItems.return_value.Item.return_value.Path = str(path)
        return patch.object(explorer, "_current", return_value=window)

    def test_rename_keeps_the_extension_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "a.txt").write_text("x")
            (Path(folder) / "taken.txt").write_text("y")
            with self.selected(Path(folder) / "a.txt"):
                with self.assertRaisesRegex(ValueError, "already exists"):
                    filing.rename_selected("taken")
                with self.assertRaises(ValueError):
                    filing.rename_selected("bad/name")
                filing.rename_selected("report")
            self.assertTrue((Path(folder) / "report.txt").exists())
            self.assertEqual((Path(folder) / "taken.txt").read_text(), "y")

    def test_the_newest_finished_download_is_chosen_and_programs_are_not_run(self):
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home) / "Downloads"
            folder.mkdir()
            old = folder / "setup.exe"
            old.write_text("x")
            (folder / "half.crdownload").write_text("x")
            import os
            import time
            os.utime(old, (time.time() - 600, time.time() - 600))
            with patch.object(Path, "home", return_value=Path(home)), patch("os.startfile") as start, \
                    patch.object(filing, "_powershell") as shell:
                self.assertEqual(filing.newest_download(), old)
                filing.open_latest_download()
            start.assert_not_called()  # a program is shown in Explorer, never started
            self.assertIn("/select", shell.call_args[0][0])


class LookupTests(unittest.TestCase):
    def test_weather_reads_the_forecast(self):
        replies = iter([{"results": [{"name": "London", "country": "United Kingdom", "latitude": 51.5,
                                      "longitude": -0.1}]},
                        {"current": {"temperature_2m": 12.4, "apparent_temperature": 10.1, "weather_code": 61,
                                     "wind_speed_10m": 14, "relative_humidity_2m": 80}}])
        with patch.object(lookup, "_get", side_effect=lambda *a, **k: next(replies)):
            say = lookup.weather("London")["say"]
        self.assertIn("London, United Kingdom: light rain, 12 degrees", say)

    def test_define_and_bad_input(self):
        entries = [{"meanings": [{"partOfSpeech": "noun", "definitions": [{"definition": "a happy accident"}]}]}]
        with patch.object(lookup, "_get", return_value=entries):
            self.assertIn("a happy accident", lookup.define("serendipity")["say"])
        with self.assertRaises(ValueError):
            lookup.define("rm -rf /")
        with patch.object(lookup, "_get", return_value=None), self.assertRaises(ValueError):
            lookup.weather("Nowhereville")


class FocusTests(unittest.TestCase):
    def test_sound_is_muted_then_restored_only_if_it_was_on(self):
        timers = MagicMock()
        timers.set_timer.return_value = {"number": 3}
        with patch("jarvis.tools.focus_mode.machine.sound", return_value={"muted": False}) as sound:
            focus = FocusMode(timers)
            focus.start(25)
            with self.assertRaises(ValueError):
                focus.start(10)
            focus.stop()
        self.assertEqual([c.args[0] for c in sound.call_args_list], ["get", "mute", "unmute"])
        timers.cancel_timer.assert_called_once_with(3)


class LayoutTests(unittest.TestCase):
    def test_a_missing_or_shared_title_is_skipped_not_guessed(self):
        with tempfile.TemporaryDirectory() as folder, patch("win32gui.GetWindowRect", return_value=(0, 0, 800, 600)), \
                patch("win32gui.GetWindowPlacement", return_value=(0, 1, 0, 0, 0)), \
                patch("jarvis.tools.layouts.desktop.list_windows", return_value=[
                    {"handle": 1, "title": "Notes"}, {"handle": 2, "title": "Same"}, {"handle": 3, "title": "Same"}]):
            book = Layouts(folder)
            book.save("work")
            with patch("win32gui.ShowWindow"), patch("win32gui.MoveWindow") as move, \
                    patch("win32gui.GetWindowPlacement", return_value=(0, 1, 0, 0, 0)):
                result = book.restore("work")
            self.assertEqual(move.call_count, 1)
            self.assertIn("Restored 1 of 3", result["say"])
            with self.assertRaises(ValueError):
                book.restore("nothing")


    def test_a_maximised_window_is_maximised_again_not_resized(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch("win32gui.GetWindowRect", return_value=(0, 0, 1900, 1000)), \
                patch("win32gui.GetWindowPlacement", return_value=(0, 3, 0, 0, 0)), \
                patch("jarvis.tools.layouts.desktop.list_windows", return_value=[{"handle": 1, "title": "Big"}]):
            book = Layouts(folder)
            book.save("full")
            with patch("win32gui.ShowWindow") as show, patch("win32gui.MoveWindow") as move:
                book.restore("full")
        show.assert_called_once_with(1, 3)
        move.assert_not_called()


if __name__ == "__main__":
    unittest.main()
