"""Spoken file and PDF tasks: routing, and the no-overwrite, stay-in-workspace rules."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jarvis.agent.commands import match_command
from jarvis.tools.actions import HostActions
from jarvis.tools.pdf import edit, load_pdf
from jarvis.tools.reading_files import FileReader
from jarvis.tools.system import Workspace


class RoutingTests(unittest.TestCase):
    def test_spoken_file_tasks(self):
        cases = {
            "create a folder called invoices": ("file_task", {"action": "folder", "path": "invoices"}),
            "write a note called todo.txt saying buy milk":
                ("file_task", {"action": "create", "path": "todo.txt", "target": "buy milk"}),
            "copy report.docx to backup": ("file_task", {"action": "copy", "path": "report.docx", "target": "backup"}),
            "rename a.txt to b.txt": ("file_task", {"action": "move", "path": "a.txt", "target": "b.txt"}),
            "open notes/plan.pdf": ("file_task", {"action": "open", "path": "notes/plan.pdf"}),
            "make a pdf hello.pdf saying 'Hello there'": ("make_pdf", {"path": "hello.pdf", "text": "Hello there"}),
            "convert notes.txt to pdf": ("make_pdf", {"path": "notes.pdf", "source": "notes.txt"}),
            "save https://example.com/a as page.pdf":
                ("make_pdf", {"url": "https://example.com/a", "path": "page.pdf"}),
        }
        for text, expected in cases.items():
            with self.subTest(text):
                call = match_command(text)
                self.assertEqual((call.name, call.arguments), expected)

    def test_apps_and_sentences_are_not_file_tasks(self):
        self.assertEqual(match_command("open Notepad").name, "open_app")
        self.assertIsNone(match_command("copy the important parts to my notes"))


class FileTaskTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.files = Workspace(self.root)
        (self.root / "a.txt").write_text("alpha")

    def test_copy_into_folder_then_move(self):
        self.assertTrue(self.files.file_task("copy", "a.txt", "backup")["verified"])
        self.assertTrue(self.files.file_task("move", "backup/a.txt", "b.txt")["verified"])
        self.assertEqual((self.root / "b.txt").read_text(), "alpha")

    def test_nothing_is_overwritten(self):
        (self.root / "b.txt").write_text("keep")
        with self.assertRaises(ValueError):
            self.files.file_task("move", "a.txt", "b.txt")
        with self.assertRaises(FileExistsError):
            self.files.file_task("create", "b.txt", "new")
        self.assertEqual((self.root / "b.txt").read_text(), "keep")

    def test_paths_outside_the_workspace_are_refused(self):
        for arguments in (("copy", "a.txt", "../out.txt"), ("folder", "../out"), ("create", "../out.txt", "x")):
            with self.subTest(arguments), self.assertRaisesRegex(ValueError, "outside"):
                self.files.file_task(*arguments)

    def test_executables_are_not_opened(self):
        (self.root / "run.bat").write_text("echo")
        with patch("os.startfile", create=True) as start, self.assertRaises(ValueError):
            self.files.file_task("open", "run.bat")
        start.assert_not_called()

    def test_pdf_page_edits_and_preservation(self):
        host = HostActions(self.root)
        host.make_pdf("one.pdf", text="# Budget\nRevenue & expenses")
        host.make_pdf("two.pdf", text="Second page")
        original = (self.root / "one.pdf").read_bytes()
        files = Workspace(self.root)
        for phrase, count in [
            ("combine one.pdf and two.pdf as both.pdf", 2),
            ("rotate page 2 of both.pdf as rotated.pdf", 2),
            ("extract page 2 from both.pdf as excerpt.pdf", 1),
            ("remove page 1 from both.pdf as short.pdf", 1),
            ("stamp page 1 of one.pdf with Approved as reviewed.pdf", 1),
        ]:
            call = match_command(phrase)
            self.assertEqual(call.name, "edit_pdf")
            self.assertEqual(edit(files, **call.arguments)["pages"], count)
        self.assertEqual(load_pdf(self.root / "rotated.pdf").pages[1].rotation, 90)
        self.assertIn("Approved", FileReader(files).read_text("reviewed.pdf")["text"])
        self.assertIn("Second page", FileReader(files).read_text("excerpt.pdf")["text"])
        self.assertEqual(original, (self.root / "one.pdf").read_bytes())
        for output in ("one.pdf", "../escaped.pdf"):
            with self.assertRaises(ValueError):
                edit(files, "one.pdf", output, "rotate")

    def test_pdf_needs_one_source_and_a_new_pdf_name(self):
        host = HostActions(self.root)
        for arguments in ({"path": "x.pdf"}, {"path": "x.exe", "text": "hi"}, {"path": "x.pdf", "url": "file:///c:/"}):
            with self.subTest(arguments), self.assertRaises(ValueError):
                host.make_pdf(**arguments)


if __name__ == "__main__":
    unittest.main()
