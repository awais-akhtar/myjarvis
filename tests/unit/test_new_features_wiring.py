"""The undo, replay, document, research, form and watch features are reachable by voice and by the agent."""
import time
import unittest
import unittest.mock
from pathlib import Path
from unittest.mock import MagicMock

from jarvis.agent.commands import match_command, strip_address
from jarvis.tools.watchers import WatchBoard


def setUpModule():
    """No test may move the real mouse: Explorer's own API is used instead of pressing its controls."""
    from unittest import mock
    patcher = mock.patch("jarvis.tools.explorer.GLIDE", False)
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)


class PhraseTests(unittest.TestCase):
    def test_phrases_reach_their_tools(self):
        for said, tool in (
                ("undo that", "undo"), ("undo the last 3 things", "undo"),
                ("summarise report.docx", "read_text"), ("what's in cell B7 of budget.xlsx", "read_cell"),
                ("research solar panels", "research"), ("what does Wikipedia say about tea", "research"),
                ("fill this form from my saved details", "fill_form"), ("sort my downloads by type", "sort_downloads"),
                ("tell me when Download complete appears", "watch_screen"),
                ("when Sold out disappears tell me", None),
                ("when Download complete appears click Open", "watch_screen"),
                ("stop watching", "stop_watching"), ("what are you watching for", "list_watches")):
            with self.subTest(said=said):
                call = match_command(strip_address(said))
                self.assertEqual(call.name if call else None, tool)

    def test_recordings_are_matched_by_the_agent_with_the_known_names(self):
        from jarvis.agent.macro_commands import match_macro
        for said, tool in (("start recording", "macro_start"), ("list my recordings", "macro_list"),
                           ("stop recording and call it morning setup", "macro_stop"),
                           ("run morning setup", "macro_run")):
            self.assertEqual(match_macro(said, ["morning setup"]).name, tool)

    def test_a_site_name_still_opens_the_site(self):
        self.assertEqual(match_command("look up black holes on wikipedia").name, "open_url")


class WatchTests(unittest.TestCase):
    def setUp(self):
        for target, result in (("reading._target", 7), ("desktop.active_window", {"handle": 7})):
            patcher = unittest.mock.patch("jarvis.tools.watchers." + target, return_value=result)
            patcher.start()
            self.addCleanup(patcher.stop)

    def board(self, looks, **kw):
        notes, clicks = [], []
        board = WatchBoard(notify=lambda text, title: notes.append(text), look=lambda text, handle: looks.pop(0),
                           click=lambda text, handle: clicks.append(text), **kw)
        return board, notes, clicks

    def wait(self, notes, seconds=5):
        end = time.monotonic() + seconds
        while not notes and time.monotonic() < end:
            time.sleep(0.02)

    def test_it_tells_and_clicks_when_words_appear(self):
        with unittest.mock.patch("jarvis.tools.watchers.POLL_SECONDS", 0.01):
            board, notes, clicks = self.board([False, False, True])
            board.watch("Download complete")
            self.wait(notes)
            self.assertEqual(notes, ["'Download complete' appeared."])
            board, notes, clicks = self.board([False, True, True])
            board.watch("Download complete", action="click", target="Open")
            self.wait(notes)
            self.assertEqual(clicks, ["Open"])

    def test_a_disappearing_trigger_never_clicks_a_different_control(self):
        board, notes, clicks = self.board([True, False])
        board.watch("Ready", action="click", target="Open")
        self.wait(notes)
        self.assertEqual(clicks, [])
        self.assertIn("no longer visible", notes[0])

    def test_it_waits_for_words_that_were_seen_to_go(self):
        with unittest.mock.patch("jarvis.tools.watchers.POLL_SECONDS", 0.01):
            board, notes, _ = self.board([False, True, True, False])
            board.watch("Loading", condition="disappears")
            self.wait(notes)
            self.assertEqual(notes, ["'Loading' is gone."])

    def test_limits_and_stopping(self):
        with unittest.mock.patch("jarvis.tools.watchers.POLL_SECONDS", 0.01):
            board, notes, _ = self.board([False] * 10_000)
            for word in "abc":
                board.watch(word)
            with self.assertRaises(ValueError):
                board.watch("d")
            with self.assertRaises(ValueError):
                board.watch("x", condition="disappears", action="click")
            self.assertEqual(board.stop_watching()["stopped"], 3)
            self.assertIn("not watching", board.list_watches()["say"])


class AgentWiringTests(unittest.TestCase):
    def test_every_new_tool_is_registered_and_changes_need_approval(self):
        import tempfile

        from jarvis.tools.registry import build
        with tempfile.TemporaryDirectory() as folder:
            tools = build(Path(folder), Path(folder))
        for name in ("undo", "macro_start", "macro_run", "read_text", "research", "fill_form", "sort_downloads",
                     "watch_screen", "list_details", "save_detail"):
            self.assertIn(name, tools)
        self.assertTrue(tools["watch_screen"].approval({"action": "click"}))
        self.assertFalse(tools["watch_screen"].approval({"action": "tell"}))
        self.assertFalse(tools["fill_form"].approval({"confirm": False}))
        self.assertTrue(tools["fill_form"].approval({"confirm": True}))
        self.assertTrue(tools["sort_downloads"].approval({"confirm": True}))


if __name__ == "__main__":
    unittest.main()


class AfterActionCheckTests(unittest.TestCase):
    def agent(self, before, after):
        from jarvis.agent.loop import Agent
        said = "You are looking at X. Heading. Say 'close the popup'."
        seen = iter([{"signs": before, "say": ""}, {"signs": after, "say": said}])
        agent = MagicMock(spec=Agent)
        agent.tools = {"understand_screen": object()}
        agent.execute = lambda call: next(seen)
        return agent

    def test_only_a_new_problem_is_reported(self):
        from jarvis.agent.loop import Agent
        from jarvis.models.types import Call
        call = Call("direct", "point_at", {"text": "Save"})
        with unittest.mock.patch("time.sleep"):
            agent = self.agent([], ["an error"])
            before = Agent._screen_signs(agent, call)
            self.assertIn("The screen now shows an error", Agent._with_new_problem(agent, "Clicked.", call, before))
            agent = self.agent(["an error"], ["an error"])
            before = Agent._screen_signs(agent, call)
            self.assertEqual(Agent._with_new_problem(agent, "Clicked.", call, before), "Clicked.")
        self.assertIsNone(Agent._screen_signs(self.agent([], []), Call("direct", "scroll", {})))


class SourcedDocumentTests(unittest.TestCase):
    def test_spoken_requests_ask_for_sources(self):
        from jarvis.agent.compose import compose_request
        job = compose_request("make a 6 slide presentation about tea with sources")
        self.assertTrue(job.sources)
        self.assertEqual(job.topic, "tea")
        self.assertFalse(compose_request("make a presentation about tea").sources)

    def test_a_citation_to_a_missing_source_is_dropped(self):
        from jarvis.tools.office import cited
        entries = [{"title": "a", "source": 1}, {"title": "b", "source": 7}, {"title": "c", "source": "x"}]
        lines = cited({"sources": [{"title": "Tea", "url": "https://en.wikipedia.org/wiki/Tea", "licence": "CC",
                                    "revised": "2026-01-01"}]}, entries)
        self.assertEqual(entries[0]["notes"], "Source [1].")
        self.assertNotIn("source", entries[1])
        self.assertNotIn("source", entries[2])
        self.assertTrue(lines[0].startswith("[1] Tea - https://en.wikipedia.org/wiki/Tea"))


class EmptyLogTests(unittest.TestCase):
    def test_an_empty_undo_log_still_records(self):
        """The log has a length, so a test for its truth would skip the first change ever made."""
        from jarvis.agent.loop import Agent
        from jarvis.models.types import Call
        from jarvis.tools.base import Tool
        from jarvis.tools.undo import UndoLog
        log = UndoLog()
        tools = {"theme": Tool("t", lambda **k: {"verified": True}, {}, ())}
        agent = Agent(MagicMock(), tools, MagicMock(), MagicMock(), lambda *a: True)
        agent.undo_log = log
        with unittest.mock.patch("jarvis.tools.undo._capture", return_value="light"):
            agent.execute(Call("t", "theme", {}))
        self.assertEqual(len(log), 1)


class MadeFilesTests(unittest.TestCase):
    def test_a_file_jarvis_made_is_found_by_its_bare_name(self):
        import tempfile

        from jarvis.tools.reading_files import FileReader
        from jarvis.tools.system import Workspace
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "documents").mkdir()
            (Path(folder) / "documents" / "tea.txt").write_text("Tea is a drink.", encoding="utf-8")
            reader = FileReader(Workspace(Path(folder)))
            self.assertIn("Tea is a drink", reader.read_text("tea.txt")["say"])


class WakeWordTests(unittest.TestCase):
    def test_misheard_names_still_wake_and_are_stripped(self):
        from jarvis.agent.wake import WAKE
        for heard in ("Jarvis", "Javis", "Jervis", "Jarveer", "Java's"):
            self.assertTrue(WAKE.search(f"{heard}, scroll down"), heard)
            self.assertEqual(strip_address(f"{heard}, scroll down"), "scroll down", heard)
        self.assertFalse(WAKE.search("a java program"))

    def test_names_as_the_microphone_actually_wrote_them(self):
        from jarvis.agent.wake import after_wake
        for heard, command in (("Jarris, open my computer", "open my computer"),
                               ("Charvie's go on C drive", "go on C drive"), ("Charis Undo that", "Undo that"),
                               ("Charvus, set your time and for 10 minutes", "set your time and for 10 minutes"),
                               ("Charvish, that's all", "that's all"), ("There is show numbers", "")):
            self.assertEqual(after_wake(heard), command, heard)
            if command:
                self.assertEqual(strip_address(heard), command, heard)


class AlwaysOnTests(unittest.TestCase):
    def test_only_commands_are_acted_on_without_the_name(self):
        from jarvis.agent.listening import is_command, wants_to_stop
        for heard in ("open my computer", "scroll down", "go on C drive", "set volume to 40", "undo that",
                      "Charvis, tell me a joke"):
            self.assertTrue(is_command(heard), heard)
        for heard in ("so anyway I told him the meeting is at three", "what a lovely day", "yeah okay", ""):
            self.assertFalse(is_command(heard), heard)
        self.assertTrue(wants_to_stop("That's all."))
