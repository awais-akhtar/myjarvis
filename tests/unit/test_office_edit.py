"""Editing the Office file that is already open: the spoken forms and what they do to it."""
import unittest
from unittest.mock import MagicMock, patch

from jarvis.agent.commands import match_command, strip_address
from jarvis.agent.office_commands import match_office
from jarvis.tools import office, office_edit
from jarvis.tools.keys import APP_SHORTCUTS, KEY_SEQUENCES


class OfficeControlTests(unittest.TestCase):
    def test_natural_transcripts(self):
        cases = {
            "Hey Jarvis, could you please bring up the command palette in VS Code?": "app_shortcut",
            "In Notepad, show the find box": "app_shortcut",
            "in file explorer, open the search box": "app_shortcut",
            "in Excel, turn the selected data into a pie chart": "office_chart",
            "make a line chart from B two to C five titled Project One": "office_chart",
            "in Word, find Quarterly Budget": "office_find",
            "design this document in corporate style": "office_design",
            "move slide one to position two": "office_slide",
            "export the presentation as Deck.pdf": "office_pdf",
        }
        for phrase, tool in cases.items():
            with self.subTest(phrase=phrase):
                self.assertEqual(match_command(strip_address(phrase)).name, tool)
        self.assertEqual(strip_address("would you mind scrolling a little down?"), "scroll down a little")
        self.assertEqual(strip_address("take me to the bottom of this page"), "go to bottom")
        for text in ("type take me to the bottom", "do not show the find box in Notepad"):
            self.assertEqual(strip_address(text), text)

    def test_spoken_commands_through_main_router(self):
        for phrase, tool in {
            "what is the average of B 2 through B 8?": "office_range",
            "select cells A1 to D5": "office_range",
            "list worksheets": "office_sheet",
            "switch to sheet Quarter One": "office_sheet",
            "how many words in this document?": "office_counts",
            "insert a table with 4 rows and 2 columns": "office_table",
            "go to slide 3": "office_slide",
            "show slide twenty three": "office_slide",
            "average B two through B eight": "office_range",
            "add a table with six rows and three columns": "office_table",
            "read slide 2": "office_slide",
            "duplicate slide 1": "office_slide",
            "find Budget in Word": "office_find",
            "set font size to sixteen": "office_format",
        }.items():
            with self.subTest(phrase=phrase):
                self.assertEqual(match_command(phrase).name, tool)

    def test_scoped_keys_exist(self):
        for phrase, (_, key) in APP_SHORTCUTS.items():
            self.assertIn(key, KEY_SEQUENCES)
            self.assertEqual(match_command(phrase).arguments["command"], phrase)

    def test_preserve_names_and_quoted_content(self):
        self.assertEqual(match_command("rename slide one to Project One").arguments["title"], "Project One")
        self.assertEqual(match_command("switch to sheet Quarter One").arguments["name"], "Quarter One")
        self.assertEqual(match_command('put "sum of A1 to A2" in cell B1').name, "office_set_cell")

    @patch.object(office_edit, "_file")
    def test_formula_refuses_occupied_or_overlapping_destination(self, attach):
        app, book = attach.return_value = MagicMock(), MagicMock()
        call = match_command("put the sum of A one to A two in cell B one")
        self.assertEqual(call.name, "office_range")
        target = book.ActiveSheet.Range.return_value
        target.HasFormula = target.MergeCells = False
        target.Value = 0
        with self.assertRaises(ValueError):
            office_edit.excel_range(**call.arguments)
        target.Value = None
        with self.assertRaises(ValueError):
            office_edit.excel_range(**call.arguments)
        app.Intersect.return_value = None
        office_edit.excel_range(**call.arguments)
        self.assertEqual(target.Formula, "=SUM(A1:A2)")

    @patch.object(office_edit, "_file")
    def test_range_calculation(self, attach):
        app, book = attach.return_value = MagicMock(), MagicMock()
        app.WorksheetFunction.Average.return_value = 3.75
        result = office_edit.excel_range("average", "a2", "a5")
        self.assertEqual(result["value"], 3.75)
        book.ActiveSheet.Range.assert_called_once_with("A2:A5")
        with self.assertRaises(ValueError):
            office_edit.excel_range("sum", "[other]Sheet!A2", "A5")
        app.WorksheetFunction.Count.return_value = 0
        with self.assertRaises(ValueError):
            office_edit.excel_range("maximum", "A2", "A5")

    @patch.object(office_edit, "_file")
    def test_word_appends_at_collapsed_range(self, attach):
        _, doc = attach.return_value = MagicMock(), MagicMock()
        doc.Content.End = 70
        table = doc.Tables.Add.return_value
        table.Rows.Count, table.Columns.Count = 4, 2
        self.assertTrue(office_edit.word_table(4, 2)["verified"])
        doc.Range.assert_called_once_with(69, 69)
        with self.assertRaises(ValueError):
            office_edit.word_table(101, 2)
        doc.Tables.Add.assert_called_once()

    @patch.object(office_edit, "_file")
    def test_slide_bounds_and_changed_deck(self, attach):
        app, deck = attach.return_value = MagicMock(), MagicMock()
        deck.Slides.Count = 3
        with self.assertRaises(ValueError):
            office_edit.slide_action("duplicate", 4)
        deck.Slides.Item.assert_not_called()
        with self.assertRaises(RuntimeError):
            office_edit.slide_action("duplicate", 1)
        app.ActiveWindow.View.Slide.SlideID = deck.Slides.Item.return_value.SlideID = 25
        self.assertTrue(office_edit.slide_action("show", 2)["verified"])


PHRASES = {
    "add a slide titled Next Steps with points call Sam; send the report":
        ("office_add_slide", {"title": "Next Steps", "points": "call Sam; send the report"}),
    "change the theme of this presentation to warm": ("office_restyle", {"style": "warm"}),
    "make this presentation midnight": ("office_restyle", {"style": "midnight"}),
    "add a heading Results": ("office_add_text", {"text": "Results", "heading": True}),
    "add a paragraph saying 'All done'": ("office_add_text", {"text": "All done", "heading": False}),
    "make this bold": ("office_format", {"effect": "bold"}),
    "make the selected text underlined": ("office_format", {"effect": "underline"}),
    "put 500 in cell b2": ("office_set_cell", {"cell": "B2", "value": "500"}),
    "set cell C3 to Rent": ("office_set_cell", {"cell": "C3", "value": "Rent"}),
    "total column B": ("office_total", {"column": "B"}),
    "add a chart": ("office_chart", {}),
    "start the slideshow": ("office_slideshow", {}),
    "save the document": ("office_save", {"app": "Word"}),
}


class PhraseTests(unittest.TestCase):
    def test_spoken_edits_reach_the_right_tool(self):
        for phrase, (tool, arguments) in PHRASES.items():
            with self.subTest(phrase=phrase):
                call = match_office(phrase)
                self.assertEqual((call.name, call.arguments), (tool, arguments))

    def test_other_requests_are_left_alone(self):
        for phrase in ("save it as report.docx", "switch to dark mode", "bold", "open Excel",
                       "make a presentation about tea", "type hello"):
            with self.subTest(phrase=phrase):
                self.assertIsNone(match_office(phrase))


class EditTests(unittest.TestCase):
    def open_file(self, current=None, app=None):
        app, current = app or MagicMock(), current or MagicMock()
        return patch.object(office_edit, "_file", return_value=(app, current)), app, current

    def test_a_new_slide_goes_before_the_closing_one(self):
        patched, _, deck = self.open_file()
        deck.Slides.Count = 4
        deck.Slides.return_value.Shapes.return_value.TextFrame.TextRange.Text = "Thank you"
        with patched, patch.object(office, "_content") as build:
            build.side_effect = lambda *_: setattr(deck.Slides, "Count", 5)
            result = office_edit.add_slide("Plan", "a; b")
        self.assertEqual(build.call_args.args[1:3], (4, {"title": "Plan", "points": ["a", "b"]}))
        self.assertTrue(result["verified"])

    def test_cell_text_is_never_run_as_a_formula(self):
        patched, app, _ = self.open_file()
        with patched:
            office_edit.set_cell("b2", "=1+1")
        self.assertEqual(app.ActiveSheet.Range.return_value.Value, "'=1+1")
        app.ActiveSheet.Range.assert_called_with("B2")

    def test_a_column_is_totalled_once(self):
        cells = {"B1": MagicMock(Value="Amount"), "B2": MagicMock(Value=1, Formula="1"),
                 "B3": MagicMock(Value=2, Formula="2"), "B4": MagicMock(Value=None)}
        patched, app, _ = self.open_file()
        app.ActiveSheet.UsedRange.Row = 1
        app.ActiveSheet.UsedRange.Rows.Count = 3
        app.ActiveSheet.Range.side_effect = cells.__getitem__
        with patched:
            office_edit.total_column("b")
            self.assertEqual(cells["B4"].Formula, "=SUM(B2:B3)")
            app.ActiveSheet.UsedRange.Rows.Count = 4
            cells["B4"].Value = 3
            with self.assertRaisesRegex(ValueError, "already"):
                office_edit.total_column("B")

    def test_a_file_with_no_name_is_not_saved(self):
        patched, _, current = self.open_file()
        current.Path = ""
        with patched, self.assertRaisesRegex(ValueError, "save it as"):
            office_edit.save_open("Word")
        current.Save.assert_not_called()

    def test_the_application_in_front_is_the_one_meant(self):
        front = {"title": "Book1 - Excel (Product Activation Failed)"}
        with patch.object(office_edit.desktop, "target_window", return_value=front):
            self.assertEqual(office_edit._in_front(), "Excel")
        with patch.object(office_edit.desktop, "target_window", return_value={"title": "Chrome"}), \
                patch.object(office_edit, "_running"), self.assertRaisesRegex(RuntimeError, "front"):
            office_edit._in_front()

    def test_nothing_is_started_when_the_application_is_closed(self):
        with patch.object(office, "_attach", side_effect=OSError), patch.object(office, "_application") as start, \
                self.assertRaisesRegex(RuntimeError, "not open"):
            office_edit.start_slideshow()
        start.assert_not_called()

    def test_unknown_values_are_refused(self):
        for call in (lambda: office_edit.restyle("neon"), lambda: office_edit.format_selection("strike"),
                     lambda: office_edit.set_cell("2B", "x"), lambda: office_edit.total_column("B2")):
            with self.assertRaises(ValueError):
                call()


if __name__ == "__main__":
    unittest.main()
