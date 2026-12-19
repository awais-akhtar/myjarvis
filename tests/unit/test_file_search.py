"""Searching and describing workspace files, and typing the date."""
import os
import tempfile
import unittest
from pathlib import Path

from jarvis.agent.commands import match_command, match_front_command
from jarvis.tools.system import Workspace


class FileSearchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        (root / "reports").mkdir()
        (root / ".hidden").mkdir()
        (root / "reports" / "Budget 2026.txt").write_text("rent and tea\nsecond line here", encoding="utf-8")
        (root / "notes.md").write_text("buy more tea", encoding="utf-8")
        (root / ".hidden" / "secret.txt").write_text("tea", encoding="utf-8")
        (root / "photo.png").write_bytes(b"\x89PNG tea")
        self.files = Workspace(root)

    def test_find_by_name_is_case_insensitive_and_skips_hidden_folders(self):
        result = self.files.find_files("budget")
        self.assertEqual(result["files"], [os.path.join("reports", "Budget 2026.txt")])
        self.assertEqual(self.files.find_files("secret")["count"], 0)

    def test_find_by_content_reads_text_files_only(self):
        result = self.files.find_files("tea", content=True)
        self.assertEqual(sorted(result["files"]), sorted(["notes.md", os.path.join("reports", "Budget 2026.txt")]))
        self.assertIn("2 files mention 'tea'", result["say"])

    def test_nothing_found_and_empty_queries(self):
        self.assertEqual(self.files.find_files("zebra")["say"], "No files match 'zebra'.")
        with self.assertRaises(ValueError):
            self.files.find_files("  ")

    def test_file_info_counts_text_and_refuses_outside_paths(self):
        info = self.files.file_info("notes.md")
        self.assertEqual((info["lines"], info["words"], info["size"]), (1, 3, 12))
        self.assertIn("notes.md is 12 bytes", info["say"])
        self.assertNotIn("words", self.files.file_info("photo.png"))
        for bad in ("..\\outside.txt", "missing.txt"):
            with self.subTest(bad), self.assertRaises(ValueError):
                self.files.file_info(bad)


class FileCommandTests(unittest.TestCase):
    def test_spoken_search_and_info(self):
        cases = {
            "find files named budget": ("find_files", {"query": "budget"}),
            "find report.docx": ("find_files", {"query": "report.docx"}),
            "where is notes.md": ("find_files", {"query": "notes.md"}),
            "search my files for tea": ("find_files", {"query": "tea", "content": True}),
            "which files mention invoice": ("find_files", {"query": "invoice", "content": True}),
            "how many words in notes.md": ("count_words", {"path": "notes.md"}),
            "how big is budget.txt": ("file_info", {"path": "budget.txt"}),
        }
        for text, (tool, arguments) in cases.items():
            with self.subTest(text):
                call = match_command(text)
                self.assertEqual((call.name, call.arguments), (tool, arguments))

    def test_ordinary_sentences_are_not_taken(self):
        for text in ("find my keys", "where is the nearest cafe", "how big is the sun"):
            with self.subTest(text):
                self.assertIsNone(match_command(text))

    def test_typing_the_date_and_time(self):
        for text, expected in (("type today's date", 4), ("insert the current time", 5)):
            call = match_front_command(text, 7)
            self.assertEqual((call.name, call.arguments["action"], call.arguments["handle"]),
                             ("input_action", "type", 7))
            self.assertGreaterEqual(len(call.arguments["text"]), expected)


if __name__ == "__main__":
    unittest.main()
