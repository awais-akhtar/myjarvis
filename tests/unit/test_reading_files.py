"""Reading Word, PowerPoint, Excel and text files in memory, read-only, with fixtures built here."""
import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from jarvis.agent.document_commands import match_document, wants_summary
from jarvis.tools.reading_files import FileReader
from jarvis.tools.system import Workspace

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
A = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
M = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
R = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'


def build(parts: dict) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    return out.getvalue()


def docx(*paragraphs):
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    return build({"word/document.xml": f"<w:document {W}><w:body>{body}</w:body></w:document>"})


def pptx(*slides):
    return build({f"ppt/slides/slide{i}.xml": f'<p:sld {A} xmlns:p="urn:p"><a:p><a:r><a:t>{t}</a:t></a:r></a:p></p:sld>'
                  for i, t in enumerate(slides, 1)})


def xlsx():
    book = f'<workbook {M} {R}><sheets><sheet name="Costs" sheetId="1" r:id="rId1"/>' \
           f'<sheet name="Notes" sheetId="2" r:id="rId2"/></sheets></workbook>'
    rels = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Target="worksheets/sheet2.xml"/></Relationships>')
    first = (f'<worksheet {M}><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1"><v>500</v></c></row>'
             '<row r="7"><c r="B7"><f>SUM(B1:B6)</f><v>1240</v></c></row></sheetData></worksheet>')
    second = (f'<worksheet {M}><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>other</t></is></c></row>'
              '</sheetData></worksheet>')
    shared = f'<sst {M}><si><t>Rent</t></si></sst>'
    return build({"xl/workbook.xml": book, "xl/_rels/workbook.xml.rels": rels, "xl/worksheets/sheet1.xml": first,
                  "xl/worksheets/sheet2.xml": second, "xl/sharedStrings.xml": shared})


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        (self.root / "a.docx").write_bytes(docx("Invoice number 42", "Thank you for your order"))
        (self.root / "b.pptx").write_bytes(pptx("Opening", "Invoice terms"))
        (self.root / "c.xlsx").write_bytes(xlsx())
        (self.root / "d.csv").write_text("name,amount\nrent,500\n", encoding="utf-8")
        (self.root / "e.pdf").write_bytes(b"%PDF-1.4")
        (self.root / "f.exe").write_bytes(b"MZ")
        self.reader = FileReader(Workspace(self.root))

    def tearDown(self):
        self.folder.cleanup()

    def test_word_powerpoint_and_text_are_read(self):
        word = self.reader.read_text("a.docx")
        self.assertEqual((word["words"], word["pages"]), (8, 1))
        self.assertIn("Invoice number 42", word["text"])
        self.assertEqual(self.reader.read_text("b.pptx", page=2)["text"], "Invoice terms")
        self.assertIn("rent,500", self.reader.read_text("d.csv")["text"])

    def test_a_page_that_does_not_exist_is_reported(self):
        with self.assertRaisesRegex(ValueError, "2 slides, not 5"):
            self.reader.read_text("b.pptx", page=5)

    def test_cells_come_from_the_named_or_first_sheet(self):
        self.assertEqual(self.reader.cell("c.xlsx", "a1")["value"], "Rent")
        self.assertEqual(self.reader.cell("c.xlsx", "B7")["value"], "1240")
        self.assertEqual(self.reader.cell("c.xlsx", "A1", "Notes")["value"], "other")
        self.assertIn("empty", self.reader.cell("c.xlsx", "Z9")["say"])
        self.assertEqual(self.reader.cell("d.csv", "B2")["value"], "500")
        with self.assertRaisesRegex(ValueError, "no sheet called Missing"):
            self.reader.cell("c.xlsx", "A1", "Missing")
        with self.assertRaisesRegex(ValueError, "such as B7"):
            self.reader.cell("c.xlsx", "banana")

    def test_finding_a_phrase_names_the_place(self):
        found = self.reader.find_in_file("b.pptx", "invoice")
        self.assertEqual((found["count"], found["matches"][0]["where"]), (1, "slide 2"))
        self.assertEqual(self.reader.find_in_file("a.docx", "zebra")["count"], 0)

    def test_counting_words(self):
        self.assertIn("8 words", self.reader.count_words("a.docx")["say"])

    def test_unreadable_kinds_are_refused_clearly(self):
        with self.assertRaisesRegex(ValueError, "PDF"):
            self.reader.read_text("e.pdf")
        with self.assertRaisesRegex(ValueError, "not .exe"):
            self.reader.read_text("f.exe")
        with self.assertRaisesRegex(ValueError, "cannot find"):
            self.reader.read_text("missing.docx")

    def test_files_outside_the_allowed_folders_are_never_read(self):
        with tempfile.TemporaryDirectory() as other:
            secret = Path(other) / "secret.txt"
            secret.write_text("secret", encoding="utf-8")
            for name in (str(secret), "../" + secret.name, r"..\..\Windows\win.ini"):
                with self.assertRaisesRegex(ValueError, "cannot find"):
                    self.reader.read_text(name)

    def test_entity_tricks_and_oversized_parts_are_refused(self):
        (self.root / "g.docx").write_bytes(build({"word/document.xml": '<!DOCTYPE x [<!ENTITY a "b">]><x/>'}))
        with self.assertRaisesRegex(ValueError, "XML features"):
            self.reader.read_text("g.docx")
        from jarvis.tools import reading_files
        old, reading_files.MAX_PART_BYTES = reading_files.MAX_PART_BYTES, 10
        try:
            with self.assertRaisesRegex(ValueError, "too large"):
                self.reader.read_text("a.docx")
        finally:
            reading_files.MAX_PART_BYTES = old


class CommandTests(unittest.TestCase):
    def test_spoken_questions(self):
        for said, name, arguments in (
                ("summarise report.docx", "read_text", {"path": "report.docx"}),
                ("what's on slide 3 of deck.pptx", "read_text", {"path": "deck.pptx", "page": 3}),
                ("what's in cell B7 of budget.xlsx", "read_cell", {"path": "budget.xlsx", "cell": "B7"}),
                ("what is in cell a1 of budget.xlsx on sheet Notes", "read_cell",
                 {"path": "budget.xlsx", "cell": "A1", "sheet": "Notes"}),
                ("find invoice in notes.docx", "find_in_file", {"path": "notes.docx", "text": "invoice"}),
                ("search notes.docx for 'due date'", "find_in_file", {"path": "notes.docx", "text": "due date"}),
                ("how many words is essay.docx", "count_words", {"path": "essay.docx"}),
                ("what does notes.txt say", "read_text", {"path": "notes.txt"})):
            with self.subTest(said=said):
                call = match_document(said)
                self.assertEqual((call.name, call.arguments), (name, arguments))

    def test_other_requests_are_left_alone(self):
        for text in ("open report.docx", "summarise my day", "find files named x"):
            self.assertIsNone(match_document(text))

    def test_only_summaries_are_flagged_for_the_model(self):
        self.assertTrue(wants_summary("Summarise report.docx."))
        self.assertFalse(wants_summary("read report.docx"))


if __name__ == "__main__":
    unittest.main()
