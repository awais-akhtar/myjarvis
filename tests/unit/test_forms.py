"""Saved details, form filling and Downloads sorting. Only temporary folders and fake controls are used."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from jarvis.agent.form_commands import match_forms
from jarvis.tools import forms
from jarvis.tools.forms import DetailsBook, DownloadSorter, FormFiller, field_of_control


class SavedDetailTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.book = DetailsBook(self.folder.name)

    def test_a_detail_is_saved_and_not_read_back_aloud(self):
        result = self.book.save("phone number", "07700 900123")
        self.assertEqual(result["say"], "Saved your phone.")
        self.assertNotIn("900123", json.dumps(self.book.list()))
        self.assertIn("07700 900123", self.book.list(show=True)["say"])

    def test_secrets_are_refused_by_name_and_by_look(self):
        for label in ("password", "card number", "CVV", "date of birth", "passport number", "bank account number",
                      "security answer", "social security number"):
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, "never save"):
                self.book.save(label, "x")
        with self.assertRaisesRegex(ValueError, "never save"):
            self.book.save("phone", "4111 1111 1111 1111")  # a card number typed into a harmless field
        with self.assertRaisesRegex(ValueError, "never save"):
            self.book.save("city", "my password is hunter2")
        self.assertEqual(self.book.values(), {})

    def test_bad_values_and_unknown_fields_are_refused(self):
        for field, value in (("email", "not-an-email"), ("city", ""), ("city", "x" * 200), ("favourite colour", "red")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.book.save(field, value)

    def test_forgetting_one_or_all(self):
        self.book.save("email", "a@b.co")
        self.book.save("city", "Leeds")
        self.book.forget("city")
        self.assertEqual(list(self.book.values()), ["email"])
        self.book.forget("all")
        self.assertEqual(self.book.values(), {})
        with self.assertRaises(ValueError):
            self.book.forget("city")

    def test_a_damaged_file_or_unknown_keys_are_ignored(self):
        Path(self.book.path).write_text(json.dumps({"password": "x", "city": "Leeds", "phone": 5}), encoding="utf-8")
        self.assertEqual(self.book.values(), {"city": "Leeds"})
        Path(self.book.path).write_text("{broken", encoding="utf-8")
        self.assertEqual(self.book.values(), {})


class ControlNameTests(unittest.TestCase):
    def test_names_are_matched_loosely(self):
        for name, key in (("First name", "first_name"), ("E-mail", "email"), ("Email address *", "email"),
                          ("Zip/Postal code", "postcode"), ("Mobile phone", "phone"), ("Surname", "last_name"),
                          ("Address line 2", "address2"), ("Street address", "address1"), ("Full name", "name"),
                          ("Company name", "company"), ("Job title", "job_title"), ("City", "city")):
            with self.subTest(name=name):
                self.assertEqual(field_of_control(name), key)

    def test_sensitive_or_unrelated_boxes_match_nothing(self):
        for name in ("Password", "Card number", "CVV", "Date of birth", "Username", "File name", "Search",
                     "Security answer", "IBAN", "Passport no", "Comments", "Name of your pet"):
            with self.subTest(name=name):
                self.assertIsNone(field_of_control(name))


def control(ref, name, password=False, enabled=True, kind="Edit"):
    return {"ref": ref, "name": name, "type": kind, "enabled": enabled, "password": password}


class FakeControls:
    def __init__(self, controls, existing=None):
        self.controls, self.existing, self.typed, self.targets = controls, existing or {}, [], {}

    def observe(self, handle):
        self.targets = {c["ref"]: MagicMock(wrapper=MagicMock(get_value=MagicMock(
            return_value=self.existing.get(c["ref"], "")))) for c in self.controls}
        return {"handle": handle, "title": "Sign up - Browser", "controls": self.controls}

    def act(self, ref, action, text=""):
        assert action == "set_text", "a form is only ever typed into, never clicked"
        self.typed.append((ref, text))
        return {"performed": action, "value_verified": True}


class FormTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.book = DetailsBook(self.folder.name)
        for key, value in (("first_name", "Sam"), ("email", "sam@example.com"), ("phone", "0123")):
            self.book.save(key.replace("_", " "), value)
        self.controls = FakeControls([
            control("a", "First name"), control("b", "Email"), control("c", "Password", password=True),
            control("d", "Card number"), control("e", "Nickname"), control("f", "Phone", enabled=False),
            control("g", "Create account", kind="Button"), control("h", "City")])

    def filler(self):
        return FormFiller(self.controls, self.book)

    def test_the_preview_comes_first_and_types_nothing(self):
        result = self.filler().fill_form(5)
        self.assertEqual(result["preview"], [("First name", "Sam"), ("Email", "sam@example.com")])
        self.assertEqual(self.controls.typed, [])
        self.assertIn("I will not press any button", result["say"])
        self.assertIn("Left alone for you: Password, Card number", result["say"])

    def test_confirming_types_exactly_what_was_shown(self):
        filler = self.filler()
        filler.fill_form(5)
        result = filler.fill_form(5, confirm=True)
        self.assertEqual(self.controls.typed, [("a", "Sam"), ("b", "sam@example.com")])
        self.assertTrue(result["verified"])
        self.assertIn("pressed no buttons", result["say"])

    def test_confirming_without_a_preview_only_shows_one(self):
        result = self.filler().fill_form(5, confirm=True)
        self.assertEqual((result["typed"], self.controls.typed), (False, []))

    def test_a_form_that_changed_is_shown_again_not_typed(self):
        filler = self.filler()
        filler.fill_form(5)
        self.controls.controls.append(control("i", "Phone number"))
        self.book.save("phone", "0123")
        result = filler.fill_form(5, confirm=True)
        self.assertEqual((result["typed"], self.controls.typed), (False, []))
        self.assertIn("changed", result["say"])

    def test_boxes_that_already_hold_text_are_not_overwritten(self):
        self.controls.existing = {"a": "Alex"}
        preview = self.filler().fill_form(5)["preview"]
        self.assertEqual([name for name, _ in preview], ["Email"])

    def test_no_saved_details_or_no_matching_boxes_is_explained(self):
        with tempfile.TemporaryDirectory() as empty, self.assertRaisesRegex(ValueError, "no saved details"):
            FormFiller(self.controls, DetailsBook(empty)).fill_form(5)
        self.controls.controls[:] = [control("z", "Comments")]
        with self.assertRaisesRegex(ValueError, "no text boxes"):
            self.filler().fill_form(5)

    def test_the_window_in_front_is_used_when_none_is_given(self):
        with patch.object(forms.desktop, "target_window", return_value={"handle": 9}):
            self.assertTrue(self.filler().fill_form()["preview"])


class SortTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.sorter = DownloadSorter(self.root, clock=lambda: time.time() + 3600)  # everything is an hour old

    def make(self, name, text="x"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def test_a_preview_changes_nothing(self):
        self.make("a.png"), self.make("b.pdf"), self.make("c.xlsx")
        result = self.sorter.sort()
        self.assertEqual(result["counts"], {"Images": 1, "Documents": 1, "Spreadsheets": 1})
        self.assertFalse(result["moved"])
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["a.png", "b.pdf", "c.xlsx"])

    def test_files_move_by_type_and_programs_only_to_installers(self):
        for name in ("a.png", "b.PDF", "c.zip", "d.exe", "e.mp4", "f.mp3", "g.pptx", "h.msi"):
            self.make(name)
        self.sorter.sort(confirm=True)
        self.assertTrue((self.root / "Installers" / "d.exe").is_file())
        self.assertTrue((self.root / "Installers" / "h.msi").is_file())
        self.assertTrue((self.root / "Documents" / "b.PDF").is_file())
        self.assertEqual(len(list((self.root / "Installers").iterdir())), 2)

    def test_what_must_not_move_stays(self):
        self.make("notes.xyz"), self.make("part.crdownload"), self.make(".hidden.png"), self.make("keep/inner.png")
        (self.root / "Folder.png").mkdir()
        self.sorter.sort(confirm=True)
        self.assertEqual(sorted(p.name for p in self.root.iterdir() if not p.name.startswith(".jarvis")),
                         [".hidden.png", "Folder.png", "keep", "notes.xyz", "part.crdownload"])
        self.assertTrue((self.root / "keep" / "inner.png").is_file())

    def test_recent_files_may_still_be_arriving(self):
        self.make("new.png")
        result = DownloadSorter(self.root).sort(confirm=True)
        self.assertEqual(result["counts"], {})
        self.assertTrue((self.root / "new.png").is_file())

    def test_nothing_is_ever_overwritten(self):
        self.make("a.png", "first")
        (self.root / "Images").mkdir()
        (self.root / "Images" / "a.png").write_text("older")
        self.sorter.sort(confirm=True)
        self.assertEqual((self.root / "Images" / "a.png").read_text(), "older")
        self.assertEqual((self.root / "Images" / "a (2).png").read_text(), "first")

    def test_a_file_in_the_way_of_a_folder_name_is_skipped(self):
        self.make("Images", "a file, not a folder")
        self.make("a.png")
        self.sorter.sort(confirm=True)
        self.assertTrue((self.root / "a.png").is_file())

    def test_the_sort_can_be_undone_exactly(self):
        self.make("a.png"), self.make("b.pdf")
        self.sorter.sort(confirm=True)
        self.make("Images/other.png")  # the user's own file, not part of the sort
        result = self.sorter.undo()
        self.assertEqual(result["restored"], 2)
        self.assertTrue((self.root / "a.png").is_file() and (self.root / "b.pdf").is_file())
        self.assertTrue((self.root / "Images" / "other.png").is_file())
        self.assertFalse((self.root / "Documents").exists())  # made by the sort, empty again
        self.assertTrue((self.root / "Images").exists())  # still holds the user's file
        with self.assertRaisesRegex(ValueError, "no sort to undo"):
            self.sorter.undo()

    def test_undo_leaves_files_that_moved_or_whose_place_is_taken(self):
        self.make("a.png"), self.make("b.pdf")
        self.sorter.sort(confirm=True)
        (self.root / "Images" / "a.png").unlink()
        self.make("b.pdf", "new file in its old place")
        result = self.sorter.undo()
        self.assertEqual((result["restored"], result["skipped"]), (0, 2))
        self.assertEqual((self.root / "b.pdf").read_text(), "new file in its old place")
        self.assertTrue((self.root / "Documents" / "b.pdf").is_file())

    def test_a_missing_folder_is_reported(self):
        with self.assertRaisesRegex(ValueError, "no Downloads"):
            DownloadSorter(self.root / "nope").sort()

    def test_the_manifest_lists_each_move(self):
        self.make("a.png")
        self.sorter.sort(confirm=True)
        run = json.loads((self.root / forms.MANIFEST).read_text())[0]
        self.assertEqual(run["created"], ["Images"])
        self.assertTrue(run["moves"][0]["to"].endswith(os.path.join("Images", "a.png")))


class PhraseTests(unittest.TestCase):
    def test_spoken_requests(self):
        for said, tool, arguments in (
                ("save my phone number as 07700 900123", "save_detail",
                 {"field": "phone number", "value": "07700 900123"}),
                ("remember my email address is sam@example.com", "save_detail",
                 {"field": "email address", "value": "sam@example.com"}),
                ("save my password as hunter2", "save_detail", {"field": "password", "value": "hunter2"}),
                ("what details do you have saved", "list_details", {"show": False}),
                ("show my details", "list_details", {"show": True}),
                ("forget my phone number", "forget_detail", {"field": "phone number"}),
                ("delete my saved details", "forget_detail", {"field": "all"}),
                ("fill this form from my saved details", "fill_form", {"handle": 0, "confirm": False}),
                ("fill in the form", "fill_form", {"handle": 0, "confirm": False}),
                ("yes fill the form", "fill_form", {"handle": 0, "confirm": True}),
                ("go ahead and fill it", "fill_form", {"handle": 0, "confirm": True}),
                ("sort my downloads by type", "sort_downloads", {"confirm": False}),
                ("tidy up my downloads folder", "sort_downloads", {"confirm": False}),
                ("yes sort my downloads", "sort_downloads", {"confirm": True}),
                ("undo the sort", "undo_sort", {})):
            with self.subTest(said=said):
                call = match_forms(said)
                self.assertEqual((call.name, call.arguments), (tool, arguments))

    def test_other_requests_are_left_alone(self):
        for said in ("remember my keys are in the car", "save my work as report.docx", "fill the kettle",
                     "sort my photos", "what time is it", "delete my downloads"):
            with self.subTest(said=said):
                self.assertIsNone(match_forms(said))


if __name__ == "__main__":
    unittest.main()
