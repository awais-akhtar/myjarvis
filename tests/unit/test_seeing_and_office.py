"""Screen reading, the hand-like pointer, and building styled Office files from a spoken request."""

import json
import unittest
from unittest.mock import MagicMock, patch

from jarvis.agent.commands import match_command
from jarvis.agent.compose import Job, compose_request, extract_json, run_compose, sheet_rows
from jarvis.tools import office, pointer, pointing, popups, reading


def words(*texts, y=10):
    return [{"text": t, "x": 100 * i, "y": y, "w": 80, "h": 20} for i, t in enumerate(texts)]


def setUpModule():
    """These tests cover reading the picture, so the accessibility tree is taken to know nothing."""
    from unittest import mock
    for target, value in (("jarvis.tools.screenmap.find", []), ("jarvis.tools.screenmap.mentions", False),
                          ("jarvis.tools.screenmap.clickable", [])):
        patcher = mock.patch(target, return_value=value)
        patcher.start()
        unittest.addModuleCleanup(patcher.stop)


class SeeingTests(unittest.TestCase):
    def test_a_phrase_is_found_as_whole_words(self):
        lines = [words("Save", "As"), words("Autosave", y=50)]
        self.assertEqual(reading.find_phrase(lines, "save as"), [(90, 20)])
        self.assertEqual(reading.find_phrase(lines, "save"), [(40, 20)])
        self.assertEqual(reading.find_phrase(lines, "print"), [])

    def test_two_places_are_never_guessed_between(self):
        image = MagicMock()
        with (
            patch.object(reading, "_target", return_value=1),
            patch.object(reading, "_capture", return_value=(image, (0, 0))),
            patch.object(reading, "recognise", return_value=[words("Open"), words("Open", y=90)]),
            patch.object(pointing.mouse, "mouse") as click,
            self.assertRaisesRegex(ValueError, "2 times"),
        ):
            pointing.point_at("Open")
        click.assert_not_called()

    def test_spoken_screen_commands(self):
        self.assertEqual(match_command("what's on my screen").name, "read_screen")
        self.assertEqual(match_command("look at my screen").name, "describe_screen")
        self.assertEqual(match_command("click on the word Insert").arguments, {"text": "Insert", "action": "click"})
        self.assertEqual(match_command("click Sign up on the screen").arguments, {"text": "Sign up", "action": "click"})


class SightClickTests(unittest.TestCase):
    def test_focus_changed_during_recognition(self):
        with patch.object(pointing, "_one", return_value=(40, 20)), \
                patch.object(pointing.desktop, "active_window", return_value={"handle": 2}), \
                patch.object(pointing.mouse, "mouse") as click:
            with self.assertRaisesRegex(ValueError, "window changed"):
                pointing.point_at("Open", handle=1)
            click.assert_not_called()

    def test_the_click_lands_on_the_word_inside_its_window(self):
        with patch.object(reading, "_target", return_value=1), \
                patch.object(pointing.desktop, "active_window", return_value={"handle": 1}), \
                patch.object(reading, "_capture", return_value=(MagicMock(), (100, 200))), \
                patch.object(reading, "recognise", return_value=[words("Open")]), \
                patch.object(pointing.mouse, "mouse") as click:
            pointing.point_at("Open")
        click.assert_called_once_with("click", "140,220")


class UnderstandingTests(unittest.TestCase):
    def test_the_kind_of_screen_is_judged_from_its_words(self):
        kinds = [k for k, _, _ in reading.judge(["Upload failed", "Do you want to save changes?"])]
        self.assertEqual(kinds, ["an error", "a question about saving", "a confirmation question"])
        self.assertEqual(reading.judge(["Quarterly budget"]), [])
        self.assertEqual(reading.judge(["deck.pptx - PowerPoint (Product Activation Failed)"]), [])

    def test_a_sign_in_screen_is_left_to_the_user(self):
        (_, _, advice), = reading.judge(["Password"])
        self.assertIn("yours", advice)

    def test_places_are_named_in_plain_words(self):
        self.assertEqual(reading._where(10, 10, (900, 900)), "top left")
        self.assertEqual(reading._where(890, 890, (900, 900)), "bottom right")

    def test_spoken_requests(self):
        self.assertEqual(match_command("is there an error on my screen").name, "understand_screen")
        self.assertEqual(match_command("where is Export on the screen").arguments, {"text": "Export"})
        self.assertEqual(match_command("wait until Download complete appears").arguments,
                         {"text": "Download complete"})


class AnyPopupTests(unittest.TestCase):
    """A banner drawn inside a page is declined by what is written on it, and never by agreeing."""

    def close(self, *lines):
        with patch.object(popups, "_locate", return_value=0), \
                patch.object(popups.desktop, "target_window", return_value={"handle": 5}), \
                patch.object(reading, "_capture", return_value=(MagicMock(), (10, 20))), \
                patch.object(reading, "_png", return_value=b""), \
                patch.object(reading, "recognise", return_value=list(lines)), \
                patch.object(popups.mouse, "mouse") as click:
            return popups.close_popup(), click

    def test_a_decline_button_seen_on_screen_is_clicked(self):
        result, click = self.close(words("Accept", "all"), words("Reject", "all", y=60))
        self.assertEqual(result["pressed"], "Reject all")
        click.assert_called_once_with("click", "100,90")

    def test_agreeing_or_ordinary_words_are_left_alone(self):
        result, click = self.close(words("Accept", "all"), words("Close", "Cancel", "Later", y=60))
        self.assertEqual(result["closed"], "")
        click.assert_not_called()


class PointerPathTests(unittest.TestCase):
    def test_the_route_ends_on_the_target_and_bends_on_the_way(self):
        route = pointer.path((0, 0), (1000, 0), 50, 0.1)
        self.assertEqual(route[-1], (1000, 0))
        self.assertGreater(max(y for _, y in route), 20)
        first, middle = route[1][0] - route[0][0], route[25][0] - route[24][0]
        self.assertLess(first, middle)  # slow to leave, quick in the middle


class ComposeTests(unittest.TestCase):
    def test_presentation_document_and_spreadsheet_requests(self):
        self.assertEqual(
            compose_request("make a presentation about solar power"),
            Job("presentation", "solar power", "midnight", 6, ""),
        )
        self.assertEqual(
            compose_request("Create an 8 slide warm presentation on time management, and save it as t.pptx"),
            Job("presentation", "time management", "warm", 4, "t.pptx"),
        )  # 8 slides in all, one of them the picture credits
        self.assertEqual(compose_request("prepare a deck about our garden in forest style").style, "forest")
        self.assertEqual(compose_request("write a report about remote work").kind, "document")
        self.assertEqual(compose_request("make a spreadsheet of rent 500, food 200 and travel 80").kind, "spreadsheet")

    def test_other_requests_are_not_captured(self):
        for text in (
            "make me a Word document that says 'hello' and keep a copy as a.docx",
            "what is a presentation about",
            "open PowerPoint",
            "create a folder called deck",
        ):
            with self.subTest(text=text):
                self.assertIsNone(compose_request(text))

    def test_amounts_become_rows(self):
        self.assertEqual(
            sheet_rows("rent 500, food 200.5 and travel 80"),
            [["Item", "Amount"], ["Rent", 500], ["Food", 200.5], ["Travel", 80]],
        )

    def test_json_is_taken_out_of_a_chatty_reply(self):
        self.assertEqual(json.loads(extract_json('Sure!\n```json\n{"title": "A"}\n``` done')), {"title": "A"})
        self.assertIsNone(extract_json('{"title": "cut off'))

    def test_a_useless_reply_is_reported_and_nothing_is_built(self):
        agent = MagicMock()
        agent._complete.return_value.text = "I cannot do that."
        self.assertIn("usable outline", run_compose(agent, Job("presentation", "x", "clean", 3, "")))
        agent.execute.assert_not_called()

    def test_the_file_is_built_from_the_models_outline(self):
        agent = MagicMock()
        agent._complete.return_value.text = '{"title": "T", "slides": []}'
        agent.execute.side_effect = [["presentations/x.pptx"], {"say": "Built.", "verified": True}]
        self.assertEqual(run_compose(agent, Job("presentation", "x", "clean", 3, "")), "Built.")
        call = agent.execute.call_args.args[0]
        self.assertEqual((call.name, call.arguments["path"]), ("make_presentation", "presentations/x-2.pptx"))


class OfficeTests(unittest.TestCase):
    def test_cells_are_never_run_as_formulas(self):
        self.assertEqual(office.safe_cell("=cmd|x"), "'=cmd|x")
        self.assertEqual(office.safe_cell(-5), -5)

    def test_a_waiting_object_is_unwrapped_before_it_is_handed_back_to_office(self):
        inner, method = MagicMock(), MagicMock()
        office._Patient(method)(office._Patient(inner))
        method.assert_called_once_with(inner)

    def test_a_busy_call_is_asked_again(self):
        busy = Exception("busy")
        busy.hresult = -2147417846
        action = MagicMock(side_effect=[busy, "done"])
        with patch.object(office, "_close_notice"), patch("time.sleep"):
            self.assertEqual(office._retry(action), "done")

    def test_colours_are_in_office_order(self):
        self.assertEqual(office.colour((255, 0, 0)), 255)

    def test_outlines_and_rows_are_checked_before_office_is_opened(self):
        files = MagicMock()
        for call in (
            lambda: office.make_presentation(files, "a.pptx", '{"title": "T", "slides": []}'),
            lambda: office.make_presentation(files, "a.pptx", '{"title": ""}'),
            lambda: office.make_document(files, "a.docx", '{"title": "T"}', "neon"),
            lambda: office.make_spreadsheet(files, "a.xlsx", '[["a"]]'),
        ):
            with patch.object(office, "_application") as start, self.assertRaises(ValueError):
                call()
            start.assert_not_called()


if __name__ == "__main__":
    unittest.main()
