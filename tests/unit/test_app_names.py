import unittest

from jarvis.tools.desktop import resolve_app

APPS = {"word 2016": ("shortcut", "w"), "excel 2016": ("shortcut", "x"), "google chrome": ("appid", "c"),
        "microsoft edge": ("appid", "e"), "notepad": ("appid", "n"), "wordpad": ("appid", "p"),
        "python 3.14": ("shortcut", "a"), "python 3.12": ("shortcut", "b")}


class ResolveAppTests(unittest.TestCase):
    def test_exact_name_wins(self):
        self.assertEqual(resolve_app("Notepad", APPS), ("appid", "n"))

    def test_version_suffix_is_optional(self):
        self.assertEqual(resolve_app("word", APPS), ("shortcut", "w"))
        self.assertEqual(resolve_app("Excel", APPS), ("shortcut", "x"))

    def test_whole_word_inside_a_name_matches(self):
        self.assertEqual(resolve_app("chrome", APPS), ("appid", "c"))
        self.assertEqual(resolve_app("edge", APPS), ("appid", "e"))

    def test_partial_words_do_not_match(self):
        with self.assertRaises(ValueError):
            resolve_app("pad", APPS)

    def test_ambiguous_names_are_reported(self):
        with self.assertRaisesRegex(ValueError, "several"):
            resolve_app("python", APPS)

    def test_unknown_application(self):
        with self.assertRaisesRegex(ValueError, "not found"):
            resolve_app("photoshop", APPS)


if __name__ == "__main__":
    unittest.main()
