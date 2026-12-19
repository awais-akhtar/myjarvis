import tempfile
import unittest
from pathlib import Path

from jarvis.tools.actions import HUMAN_CHECK, HostActions


class SavePageTextValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.host = HostActions(self.root, self.root / "data")

    def tearDown(self):
        self.temp.cleanup()

    def refuses(self, url, path, message):
        with self.assertRaisesRegex(ValueError, message):
            self.host.save_page_text(url, path)

    def test_only_plain_web_addresses_are_accepted(self):
        for url in ("file:///C:/x", "ftp://example.com", "https://user:pw@example.com", "example.com"):
            with self.subTest(url=url):
                self.refuses(url, "a.txt", "http or https")

    def test_only_text_files_inside_the_workspace_are_written(self):
        self.refuses("https://example.com", "a.exe", r"\.txt or \.md")
        self.refuses("https://example.com", "../a.txt", "outside")

    def test_existing_files_and_missing_folders_are_refused(self):
        (self.root / "taken.txt").write_text("x")
        self.refuses("https://example.com", "taken.txt", "already exists")
        self.refuses("https://example.com", "missing/a.txt", "does not exist")

    def test_human_check_pages_are_recognised(self):
        for text in ("Unfortunately, bots use DuckDuckGo too.\nPlease complete the following challenge",
                     "Please verify you are a human", "CAPTCHA required"):
            with self.subTest(text=text):
                self.assertTrue(HUMAN_CHECK.search(text))
        self.assertFalse(HUMAN_CHECK.search("Paragraph about owls and ferns"))


if __name__ == "__main__":
    unittest.main()
