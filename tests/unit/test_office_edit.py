"""Editing the Office file that is already open: the spoken forms and what they do to it."""
import unittest
from unittest.mock import MagicMock, patch

from jarvis.agent.office_commands import match_office
from jarvis.tools import office, office_edit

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
