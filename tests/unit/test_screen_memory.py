import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from jarvis.agent.screen_memory_commands import match_screen_memory
from jarvis.tools.screen_memory import ScreenMemory, redact


def element(name, kind="Text", password=False):
    return SimpleNamespace(kind=kind, name=name, password=password)


class Setup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = 1_000_000.0
        self.title = "Docs - Chrome"
        self.screen = [element("Quarterly report draft")]
        self.memory = self.make()
        self.memory.start(thread=False)

    def make(self, **options):
        return ScreenMemory(Path(self.tmp.name), reader=lambda handle: self.screen,
                            active=lambda: {"handle": 1, "title": self.title}, clock=lambda: self.now, **options)


class TestRedaction(unittest.TestCase):
    def test_secrets_removed(self):
        self.assertIn("[card]", redact("pay 4111 1111 1111 1111 now"))
        self.assertNotIn("[card]", redact("order 1234 5678 9012 3456"))  # fails Luhn
        self.assertNotIn("a@b.com", redact("mail a@b.com"))
        self.assertIn("[secret]", redact("key sk-abcdefghijklmnopqrstuv"))
        self.assertIn("[secret]", redact("AKIAABCDEFGHIJKLMNOP"))
        self.assertIn("[secret]", redact("Authorization: Bearer abcdefghijklmnopqrstuvwx"))
        self.assertIn("[secret]", redact("a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6"))


class TestMemory(Setup):
    def test_off_by_default(self):
        fresh = self.make()
        self.assertFalse(fresh.sample())
        self.assertFalse(fresh.status()["on"])

    def test_stores_and_dedupes(self):
        self.assertTrue(self.memory.sample())
        self.assertFalse(self.memory.sample())
        self.assertEqual(self.memory.status()["count"], 1)
        self.screen = [element("Quarterly report draft"), element("Budget")]
        self.assertTrue(self.memory.sample())

    def test_excluded_titles_and_password_fields(self):
        self.title = "My Bank - Chrome"
        self.assertFalse(self.memory.sample())
        self.title = "Notes"
        self.screen = [element("hunter2", "Edit", password=True), element("Visible words")]
        self.memory.sample()
        self.assertEqual(self.memory.search("hunter2")["hits"], [])
        self.assertTrue(self.memory.search("visible")["hits"])

    def test_own_window_skipped(self):
        self.title = "Jarvis"
        self.assertFalse(self.memory.sample())

    def test_voice_exclusion_deletes_old_rows(self):
        self.memory.sample()
        self.memory.exclude("docs")
        self.assertEqual(self.memory.status()["count"], 0)
        self.assertTrue(self.make().excluded("My Docs"))
        self.assertFalse(self.make().excluded("Other"))

    def test_stored_text_is_redacted(self):
        self.screen = [element("contact me at joe@example.com")]
        self.memory.sample()
        self.assertEqual(self.memory.search("joe")["hits"], [])
        self.assertTrue(self.memory.search("contact")["hits"])

    def test_purge_by_age_and_size(self):
        self.memory.sample()
        self.now += 8 * 86400
        self.assertEqual(self.memory.purge(), 1)
        self.screen = [element("recent words")]
        self.memory.sample()
        small = self.make(max_bytes=1)
        self.assertGreaterEqual(small.purge(), 1)
        self.assertEqual(small.status()["count"], 0)

    def test_search_ranking_when_and_filters(self):
        self.screen = [element("apple apple apple pie")]
        self.memory.sample()
        self.now += 7200
        self.title = "Other - Edge"
        self.screen = [element("apple tart and many other words in this window")]
        self.memory.sample()
        hits = self.memory.search("apple")["hits"]
        self.assertEqual(len(hits), 2)
        self.assertEqual(hits[0]["title"], "Docs - Chrome")
        self.assertEqual(hits[0]["when"], "2 hours ago")
        self.assertEqual(len(self.memory.search("apple", minutes=60)["hits"]), 1)
        self.assertEqual(len(self.memory.search("apple", app="edge")["hits"]), 1)
        self.assertIn("do not remember", self.memory.search("zebra")["say"])

    def test_forget(self):
        self.memory.sample()
        self.now += 7200
        self.screen = [element("later note")]
        self.memory.sample()
        self.assertEqual(self.memory.forget(minutes=60)["deleted"], 1)
        self.assertEqual(self.memory.status()["count"], 1)
        self.memory.forget(everything=True)
        self.assertEqual(self.memory.status()["count"], 0)
        with self.assertRaises(ValueError):
            self.memory.forget()

    def test_pause_resume_stop_and_message(self):
        self.memory.stop(pause=True)
        self.assertFalse(self.memory.sample())
        self.assertIn("paused", self.memory.status()["say"])
        reply = self.memory.start(thread=False)["say"]
        self.assertIn("never keep pictures", reply)
        self.assertTrue(self.memory.sample())
        self.memory.stop()
        self.assertIn("off", self.memory.status()["say"])


class TestCommands(unittest.TestCase):
    def test_matches(self):
        cases = {
            "start remembering my screen": ("memory_start", {}),
            "stop remembering": ("memory_stop", {}),
            "pause screen memory": ("memory_stop", {"pause": True}),
            "what was I looking at about the invoice": ("memory_search", {"query": "the invoice"}),
            "when did I see error 42?": ("memory_search", {"query": "error 42"}),
            "search my screen history for tax form": ("memory_search", {"query": "tax form"}),
            "forget the last hour": ("memory_forget", {"minutes": 60}),
            "forget the last 30 minutes": ("memory_forget", {"minutes": 30}),
            "forget everything you remember about my screen": ("memory_forget", {"everything": True}),
            "what do you remember about my screen": ("memory_status", {}),
            "don't remember youtube": ("memory_exclude", {"word": "youtube"}),
        }
        for text, (name, args) in cases.items():
            call = match_screen_memory(text)
            self.assertEqual((call.name, call.arguments), (name, args), text)
        self.assertIsNone(match_screen_memory("open notepad"))


if __name__ == "__main__":
    unittest.main()
