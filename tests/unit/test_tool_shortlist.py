"""A small model sees only some tools; the desktop basics must survive and everyday tools must still be found."""
import unittest

from jarvis.agent.context_budget import CORE_TOOLS, ESSENTIAL_TOOLS, estimate, select_tools


def schema(name, description="Does a job."):
    return {"name": name, "description": description,
            "parameters": {"type": "object", "properties": {}, "required": [], "additionalProperties": False}}


def asking(text):
    return [{"role": "user", "content": text}]


EVERYDAY = [schema(n, d) for n, d in (
    ("note_find", "Find or list saved notes."), ("contact_find", "Find a saved contact."),
    ("word_frequency", "Count how often each word appears in text."), ("windows_updates", "Show Windows updates."),
    ("count_by_type", "Count the files in a folder by type."), ("tip_amount", "Work out a tip on a bill."),
    ("decide_for_me", "Choose one of several options."))]
DESKTOP = [schema(n) for n in CORE_TOOLS]


def room_for(count, extra=0):
    """A budget that holds ``count`` of these schemas."""
    return estimate(str(DESKTOP[0])) * count + extra


class ShortlistTests(unittest.TestCase):
    def names(self, text, count, favoured=()):
        chosen = select_tools(DESKTOP + EVERYDAY, asking(text), room_for(count), favoured)
        return {s["name"] for s in chosen}

    def test_the_desktop_basics_survive_a_request_whose_words_match_everyday_tools(self):
        for text in ("find the file report.docx in downloads", "close this window", "click save in word",
                     "what is in the window in front", "open notepad and type hello"):
            with self.subTest(text):
                self.assertLessEqual(set(ESSENTIAL_TOOLS), self.names(text, 8))

    def test_generic_words_do_not_pull_in_everyday_tools(self):
        names = self.names("find the word count in the window", 8)
        self.assertFalse(names & {"note_find", "contact_find", "word_frequency", "windows_updates", "count_by_type"})

    def test_a_tool_picked_by_the_finder_is_offered_even_when_the_words_do_not_match(self):
        self.assertIn("decide_for_me", self.names("pick a random name from tom ann joe", 7, {"decide_for_me"}))
        self.assertNotIn("decide_for_me", self.names("pick a random name from tom ann joe", 7))

    def test_a_tool_whose_name_the_words_really_name_is_offered(self):
        self.assertIn("tip_amount", self.names("work out the tip", 7))

    def test_everything_fits_when_there_is_room(self):
        self.assertEqual(len(select_tools(DESKTOP + EVERYDAY, asking("hello"), 10**6)), len(DESKTOP + EVERYDAY))


if __name__ == "__main__":
    unittest.main()
