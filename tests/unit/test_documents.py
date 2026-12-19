"""Saving: a file only counts as written once it is complete."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jarvis.tools import documents
from jarvis.tools.documents import BACKSTAGE_TITLE, Documents


class SettledTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "out.png"

    def test_an_empty_file_is_not_settled(self):
        self.path.write_bytes(b"")
        with patch.object(documents, "SETTLE_SECONDS", 0):
            self.assertFalse(Documents._settled(self.path))

    def test_a_file_that_is_still_growing_is_not_settled(self):
        self.path.write_bytes(b"abc")
        with patch("time.sleep", lambda seconds: self.path.write_bytes(b"abcdef")):
            self.assertFalse(Documents._settled(self.path))

    def test_a_complete_file_is_settled(self):
        self.path.write_bytes(b"\x89PNG data")
        with patch.object(documents, "SETTLE_SECONDS", 0):
            self.assertTrue(Documents._settled(self.path))


class SaveShortcutTests(unittest.TestCase):
    def test_office_windows_open_the_backstage_and_everything_else_gets_save_as(self):
        for title in ("Doc1 - Word", "Book1 - Excel", "Presentation1 - PowerPoint",
                      "Document1 - Word (Product Activation Failed)", "Book1 - Excel (Unlicensed Product)"):
            self.assertTrue(BACKSTAGE_TITLE.search(title), title)
        for title in ("Untitled - Notepad", "Untitled - Paint", "notes.txt - Notepad", "Word notes.txt - Notepad"):
            self.assertFalse(BACKSTAGE_TITLE.search(title), title)


if __name__ == "__main__":
    unittest.main()
