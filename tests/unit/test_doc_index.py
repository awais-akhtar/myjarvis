import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace

from jarvis.agent.doc_search_commands import match_doc_search
from jarvis.tools.doc_index import DocIndex
from jarvis.tools.reading_files import FileReader


def make_docx(path: Path, text: str):
    xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           f'<w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", xml)


class DocIndexTest(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        base = Path(self._t.name)
        self.docs, self.data = base / "docs", base / "data"
        self.docs.mkdir()
        (self.docs / "notes.txt").write_text("The budget meeting is on 2026-03-14. Bring the invoice.", "utf-8")
        (self.docs / "sales.csv").write_text("region,total\nnorth,500\nsouth,700\n", "utf-8")
        make_docx(self.docs / "plan.docx", "The migration plan covers the database cutover in April.")
        self.index = DocIndex(self.data, FileReader(SimpleNamespace(root=self.docs)), [self.docs])

    def test_build_and_search_with_citation(self):
        self.assertEqual(self.index.build()["indexed"], 3)
        hit = self.index.search("database cutover")["hits"][0]
        self.assertEqual((hit["file"], hit["unit"]), ("plan.docx", "paragraph block 1"))
        self.assertIn("[cutover]", hit["snippet"])
        self.assertIn("plan.docx, paragraph block 1", self.index.search("cutover")["say"])

    def test_incremental_and_deletion(self):
        self.index.build()
        self.assertEqual(self.index.build()["indexed"], 0)
        (self.docs / "notes.txt").unlink()
        self.index.build()
        self.assertEqual(self.index.stats()["files"], 2)
        self.assertEqual(self.index.search("invoice")["hits"], [])

    def test_changed_file_reindexed(self):
        self.index.build()
        (self.docs / "sales.csv").write_text("region,total\neast,999 zebra\n", "utf-8")
        self.assertEqual(self.index.build()["indexed"], 1)
        self.assertTrue(self.index.search("zebra")["hits"])

    def test_ranking(self):
        (self.docs / "a.txt").write_text("apple " + "filler " * 50, "utf-8")
        (self.docs / "b.txt").write_text("apple apple apple apple", "utf-8")
        self.index.build()
        self.assertEqual(self.index.search("apple")["hits"][0]["file"], "b.txt")

    def test_exclusions(self):
        for sub in (".git", "node_modules", ".venv", "AppData"):
            (self.docs / sub).mkdir()
            (self.docs / sub / "x.txt").write_text("secretword", "utf-8")
        (self.docs / "big.txt").write_bytes(b"secretword " * 3_000_000)
        (self.docs / "photo.png").write_bytes(b"secretword")
        self.index.build()
        self.assertEqual(self.index.search("secretword")["hits"], [])

    def test_time_box_then_continue(self):
        ticks = iter(range(0, 1000, 15))
        index = DocIndex(self.data, self.index.reader, [self.docs], clock=lambda: next(ticks), time_box=20)
        first = index.build()
        self.assertFalse(first["complete"])
        self.assertIn("index again", first["say"])
        while not index.build()["complete"]:
            pass
        self.assertEqual(index.stats()["files"], 3)

    def test_rule_answer_numbers_and_quotes(self):
        self.index.build()
        said = self.index.search_documents("2026-03-14")["say"]
        self.assertIn("(notes.txt, paragraph block 1)", said)
        quoted = self.index.answer_by_rules('what is "database cutover"')["say"]
        self.assertIn("plan.docx", quoted)
        self.assertIsNone(self.index.answer_by_rules("what about the budget"))

    def test_context_sources_stats(self):
        self.index.build()
        context = self.index.answer_context("when is the budget meeting")
        self.assertIn("[notes.txt, paragraph block 1]", context["context"])
        self.assertEqual(self.index.sources_for("notes.txt")[0]["file"], "notes.txt")
        self.assertEqual(self.index.stats()["files"], 3)

    def test_folder_must_be_inside_defaults(self):
        with self.assertRaises(ValueError):
            self.index.index_documents("C:/Windows")

    def test_commands(self):
        self.assertEqual(match_doc_search("Index my documents.").arguments, {"folder": ""})
        self.assertEqual(match_doc_search("index the folder reports").arguments, {"folder": "reports"})
        self.assertEqual(match_doc_search("what do my documents say about taxes?").arguments, {"query": "taxes"})
        self.assertEqual(match_doc_search("which file mentions the lease").name, "search_documents")
        self.assertEqual(match_doc_search("how many documents have you indexed").name, "document_stats")
        self.assertIsNone(match_doc_search("open notepad"))


if __name__ == "__main__":
    unittest.main()
