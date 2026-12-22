"""Regression tests for bugs found while reviewing the tools package."""
import inspect
import json
import tempfile
import threading
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

from jarvis.tools import (
    activity_log,
    desktop,
    filing,
    machine,
    page_browser,
    registry,
    screenmap,
    system,
    undo,
)
from jarvis.tools.clipboard_history import ClipboardHistory
from jarvis.tools.doc_index import DocIndex
from jarvis.tools.extras import Extras
from jarvis.tools.focus_mode import FocusMode
from jarvis.tools.forms import DetailsBook, DownloadSorter
from jarvis.tools.mcp_client import McpHub
from jarvis.tools.planner import Planner
from jarvis.tools.reading_files import FileReader
from jarvis.tools.screen_memory import ScreenMemory
from jarvis.tools.timers import TimerBoard
from jarvis.tools.watchers import WatchBoard


class Folder(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.dir = Path(temporary.name)


class SignatureTests(Folder):
    def test_every_declared_argument_is_accepted_by_its_function(self):
        tools = registry.build(self.dir, data_dir=self.dir)
        settings = MagicMock(data_dir=self.dir, base_url="http://x")
        extras = Extras(settings, MagicMock(), FileReader(system.Workspace(self.dir)), tools)
        tools.update(extras.tools())
        for name, tool in tools.items():
            with self.subTest(name):
                parameters = inspect.signature(tool.function).parameters.values()
                if any(p.kind == p.VAR_KEYWORD for p in parameters):
                    continue
                known = {p.name for p in parameters}
                self.assertLessEqual(set(tool.fields), known)
                self.assertLessEqual({p.name for p in parameters if p.default is p.empty
                                      and p.kind != p.VAR_POSITIONAL}, set(tool.required))


class McpTests(Folder):
    def test_arguments_reach_the_plugin_and_a_dead_one_is_restarted(self):
        (self.dir / "mcp_servers.json").write_text(json.dumps({"servers": {"notes": {"command": "x"}}}))
        first, second = MagicMock(), MagicMock()
        first.request.return_value = second.request.return_value = {"content": []}
        hub = McpHub(self.dir, starter=MagicMock(side_effect=[first, second]))
        hub.call(server="Notes", tool="t", arguments='{"a": 1}')
        self.assertEqual(first.request.call_args[0][1]["arguments"], {"a": 1})
        first.alive.return_value = False
        hub.call(server="notes", tool="t")
        second.request.assert_called_once()


class SpokenTests(Folder):
    def test_results_carry_a_line_to_say(self):
        workspace = system.Workspace(self.dir)
        self.assertIn("a.txt", workspace.write_file("a.txt", "x")["say"])
        self.assertIn("b.txt", workspace.file_task("copy", "a.txt", "b.txt")["say"])
        store = MagicMock()
        store.session.return_value.__enter__.return_value.execute.return_value.rowcount = 2
        self.assertIn("say", activity_log.ActivityLog(store).activity_clear())
        with patch("os.startfile"), patch.object(desktop, "_windows"):
            self.assertIn("example.com", desktop.open_url("https://example.com/x")["say"])


class ComTests(unittest.TestCase):
    def test_the_speaker_endpoint_sets_com_up_first(self):
        with patch.object(screenmap, "_join_com") as join, patch("pycaw.pycaw.AudioUtilities") as audio:
            machine._endpoint()
        join.assert_called_once()
        audio.GetSpeakers.assert_called_once()

    def test_each_thread_has_its_own_automation_object(self):
        marker = object()
        screenmap._ui.parts = marker
        self.addCleanup(delattr, screenmap._ui, "parts")
        seen = []
        thread = threading.Thread(target=lambda: seen.append(hasattr(screenmap._ui, "parts")))
        thread.start()
        thread.join()
        self.assertEqual(seen, [False])


class FocusTests(unittest.TestCase):
    def test_sound_returns_when_the_time_is_up(self):
        made = []

        def factory(seconds, function, args):
            made.append((function, args))
            return MagicMock()
        timers = TimerBoard(notify=MagicMock(), factory=factory)
        with patch("jarvis.tools.focus_mode.machine.sound", return_value={"muted": False}) as sound:
            focus = FocusMode(timers)
            focus.start(1)
            made[0][0](*made[0][1])
            self.assertEqual(sound.call_args.args[0], "unmute")
            focus.start(1)
            timers.cancel_timer(-1)
            focus.start(1)  # a cancelled session does not block the next one


class BackgroundTests(Folder):
    def test_download_watch_checks_the_final_file(self):
        folder = self.dir / "Downloads"
        folder.mkdir()
        partial = folder / "test.pdf.crdownload"
        partial.write_bytes(b"sample")
        done = threading.Event()
        messages = []

        def notify(message, title):
            messages.append(message)
            done.set()

        board = WatchBoard(notify=notify)
        with patch.object(Path, "home", return_value=self.dir), patch("jarvis.tools.watchers.POLL_SECONDS", .02):
            board.watch_download()
            partial.rename(folder / "test.pdf")
            self.assertTrue(done.wait(2))
        self.assertIn("completed file", messages[0])
        self.assertEqual(board.list_watches()["count"], 0)

    def test_several_downloads_are_each_watched_and_each_message_names_its_file(self):
        folder = self.dir / "Downloads"
        folder.mkdir()
        first, second = folder / "a.pdf.crdownload", folder / "b.zip.crdownload"
        first.write_bytes(b"a")
        second.write_bytes(b"b")
        messages, enough = [], threading.Event()

        def notify(message, title):
            messages.append(message)
            if len(messages) == 2:
                enough.set()

        board = WatchBoard(notify=notify)
        with patch.object(Path, "home", return_value=self.dir), patch("jarvis.tools.watchers.POLL_SECONDS", .02):
            found = board.watch_download()
            self.assertEqual(len(found["numbers"]), 2)
            first.rename(folder / "a.pdf")
            second.rename(folder / "b.zip")
            self.assertTrue(enough.wait(2))
        self.assertEqual(sorted(m.split(":")[0] for m in messages), ["a.pdf", "b.zip"])

    def test_no_download_in_progress_is_said_not_watched(self):
        (self.dir / "Downloads").mkdir()
        with patch.object(Path, "home", return_value=self.dir), self.assertRaises(ValueError):
            WatchBoard(notify=MagicMock()).watch_download()

    def test_restart_while_the_old_thread_is_still_busy_starts_a_new_one(self):
        release, busy = threading.Event(), threading.Event()

        def reader():
            busy.set()
            release.wait(5)
            return "text"
        history = ClipboardHistory(reader, MagicMock(), interval=0.01)
        history.start()
        self.assertTrue(busy.wait(5))
        old = history._thread
        history.stop()
        history.start()
        self.assertIsNot(history._thread, old)
        history.stop()
        release.set()

    def test_nothing_is_stored_once_memory_is_switched_off_mid_read(self):
        element = MagicMock(kind="Text", password=False)
        element.name = "hello"

        def reader(_handle):
            memory.stop()
            return [element]
        memory = ScreenMemory(self.dir, reader=reader, active=lambda: {"handle": 1, "title": "Notes"})
        memory.start(thread=False)
        self.assertFalse(memory.sample())
        self.assertEqual(memory.status()["count"], 0)

    def test_a_cancelled_watch_never_clicks(self):
        click = MagicMock()
        board = WatchBoard(notify=MagicMock(), click=click)
        cancel = threading.Event()
        cancel.set()
        board._act(1, {"cancel": cancel, "action": "click"})
        click.assert_not_called()


class DataLossTests(Folder):
    def test_damaged_files_are_not_overwritten(self):
        (self.dir / "planner.json").write_text("{broken")
        with self.assertRaises(ValueError):
            Planner(self.dir).add_task("x")
        (self.dir / "details.json").write_text("{broken")
        with self.assertRaises(ValueError):
            DetailsBook(self.dir).save("city", "Leeds")
        self.assertEqual((self.dir / "planner.json").read_text(), "{broken")
        self.assertEqual((self.dir / "details.json").read_text(), "{broken")

    def test_export_keeps_another_calendar(self):
        other = self.dir / "phone.ics"
        other.write_text("BEGIN:VCALENDAR\nPRODID:-//Phone//EN\nEND:VCALENDAR")
        planner = Planner(self.dir, clock=lambda: datetime(2026, 1, 1))
        with self.assertRaises(ValueError):
            planner.export_ics(str(other))
        planner.export_ics(str(self.dir / "mine.ics"))
        planner.export_ics(str(self.dir / "mine.ics"))  # our own export may be refreshed

    def test_empty_history_does_not_erase_the_saved_one(self):
        saved = self.dir / "h.txt"
        saved.write_text("keep")
        ClipboardHistory(MagicMock(), MagicMock(), save_path=saved).save()
        self.assertEqual(saved.read_text(), "keep")

    def test_delete_is_refused_without_a_recycle_bin(self):
        drive = patch.object(filing, "_has_recycle_bin", return_value=False)
        with patch.object(filing, "_selected", return_value=self.dir), drive, \
                patch.object(filing, "_powershell") as shell, self.assertRaises(ValueError):
            filing.recycle_selected()
        shell.assert_not_called()

    def test_a_locked_file_can_be_put_back_later(self):
        (self.dir / "Images").mkdir()
        moved = self.dir / "Images" / "a.png"
        moved.write_text("x")
        sorter = DownloadSorter(self.dir)
        (self.dir / ".jarvis-sort-manifest.json").write_text(json.dumps(
            [{"moves": [{"from": str(self.dir / "a.png"), "to": str(moved)}], "created": []}]))
        with patch.object(Path, "rename", side_effect=PermissionError):
            self.assertEqual(sorter.undo()["skipped"], 1)
        self.assertEqual(sorter.undo()["restored"], 1)

    def test_indexing_one_folder_keeps_a_similarly_named_neighbour(self):
        for name in ("a", "ab"):
            (self.dir / name).mkdir()
            (self.dir / name / "f.txt").write_text("words")
        index = DocIndex(self.dir / "data", FileReader(system.Workspace(self.dir)), default_folders=[self.dir])
        index.build()
        index.build([self.dir / "a"])
        self.assertEqual(index.stats()["files"], 2)


class SmallTests(Folder):
    def test_bad_csv_cell_is_explained(self):
        (self.dir / "a.csv").write_text("1,2")
        with self.assertRaisesRegex(ValueError, "B7"):
            FileReader(system.Workspace(self.dir)).cell("a.csv", "nonsense")

    def test_short_forms_of_local_addresses_are_blocked(self):
        for url in ("http://127.1/", "http://0x7f.0.0.1/"):
            with self.subTest(url), self.assertRaises(ValueError):
                page_browser.check_url(url)

    def test_undo_skips_reads_but_not_past_a_deletion(self):
        log = undo.UndoLog()
        for name, args in (("clipboard", {"action": "read"}), ("sort_downloads", {})):
            log.before(name, args)
            log.record(name, args, {})
        self.assertEqual(len(log), 0)
        log.before("recycle_selected", {})
        log.record("recycle_selected", {}, {})
        self.assertIn("cannot undo", log.undo()["say"])


if __name__ == "__main__":
    unittest.main()
