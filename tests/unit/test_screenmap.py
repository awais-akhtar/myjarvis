"""The accessibility tree answers first; the picture is read only when the tree has nothing."""
import unittest
from unittest.mock import patch

from jarvis.tools import pointing, reading, screenmap
from jarvis.tools.screenmap import Element


def element(name, x=100, y=100, kind="Button", enabled=True):
    return Element(kind, name, x, y, 80, 30, enabled)


class FindTests(unittest.TestCase):
    def test_an_exact_name_beats_names_that_only_contain_the_words(self):
        items = [element("Open"), element("Open with...", 300, 100), element("Open folder", 500, 100)]
        self.assertEqual([e.name for e in screenmap.find("open", 0, elements=items)], ["Open"])

    def test_a_list_item_and_its_text_are_one_place(self):
        items = [element("Projects", 100, 100, "ListItem"), element("Projects", 104, 98, "Text")]
        self.assertEqual(len(screenmap.find("Projects", 0, elements=items)), 1)

    def test_two_real_matches_stay_two_and_disabled_ones_are_ignored(self):
        items = [element("Save", 100, 100), element("Save", 400, 300), element("Save", 700, 500, enabled=False)]
        self.assertEqual(len(screenmap.find("Save", 0, elements=items)), 2)


class FirstTheTreeTests(unittest.TestCase):
    def test_points_come_from_the_tree_without_a_picture(self):
        with patch.object(screenmap, "find", return_value=[element("Open", 55, 66)]), \
                patch.object(reading, "_target", return_value=7), \
                patch.object(reading, "_capture", side_effect=AssertionError("no picture should be taken")):
            self.assertEqual(pointing._places("Open", 7), [(55, 66)])

    def test_the_picture_is_read_when_the_tree_knows_nothing(self):
        with patch.object(screenmap, "find", return_value=[]), patch.object(reading, "_target", return_value=7), \
                patch.object(reading, "_capture", return_value=(object(), (10, 20))), \
                patch.object(reading, "_png", return_value=b""), \
                patch.object(reading, "recognise", return_value=[[{"text": "Open", "x": 5, "y": 6, "h": 8}]]), \
                patch.object(reading, "find_phrase", return_value=[(5, 6)]):
            self.assertEqual(pointing._places("Open", 7), [(15, 26)])

    def test_the_same_picture_is_never_read_twice(self):
        reading._recent.clear()
        with patch.object(reading, "_recognise", return_value=[[]]) as ocr:
            reading.recognise(b"same picture")
            reading.recognise(b"same picture")
            reading.recognise(b"another picture")
        self.assertEqual(ocr.call_count, 2)


if __name__ == "__main__":
    unittest.main()


class ThreadModeTests(unittest.TestCase):
    def test_a_thread_already_set_up_by_another_library_is_fine(self):
        with patch("comtypes.CoInitialize", side_effect=OSError(-2147417850, "Cannot change thread mode")):
            screenmap._join_com()  # must not raise
