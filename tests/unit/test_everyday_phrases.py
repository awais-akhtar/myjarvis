"""Natural wordings that used to fall past the everyday tools: saving, setting, one notes list, clipboard text."""
import unittest

from jarvis.agent.commands import match_command
from jarvis.agent.everyday_tools import ANSWERS, CHOICES, LOOKS_UP, SAVES
from jarvis.util.quick import quick_answer


class SaveAndSetPhraseTests(unittest.TestCase):
    def check(self, said, tool, **arguments):
        call = match_command(said)
        self.assertIsNotNone(call, said)
        self.assertEqual((call.name, call.arguments), (tool, arguments), said)

    def test_saving_a_note_in_any_wording_reaches_the_notes_list(self):
        self.check("save a note: buy milk", "note_add", text="buy milk")
        self.check("save a note that the wifi code is on the fridge", "note_add", text="the wifi code is on the fridge")

    def test_setting_a_number_logs_it(self):
        self.check("set my weight to 72 kilos", "weight_log", value="72")
        self.check("set mood to 6", "mood_log", value="6")

    def test_a_bookmark_a_phone_number_and_a_random_pick(self):
        self.check("save a bookmark for example.com", "bookmark_add", name="example.com", url="example.com")
        self.check("save sam's phone number 555 123 4567", "contact_add", name="sam", phone="555 123 4567")
        self.check("select a random name from alice bob carol", "decide_for_me", options="alice, bob, carol")


class OneNotesListTests(unittest.TestCase):
    def test_the_older_note_phrases_use_the_same_list_as_the_newer_ones(self):
        for text, tool in (("note buy milk", "note_add"), ("add to my notes buy milk", "note_add"),
                           ("show my notes", "note_find"), ("read my notes", "note_find"),
                           ("what's in my notes", "note_find"), ("what notes do i have", "note_find")):
            with self.subTest(text):
                self.assertEqual(match_command(text).name, tool)


class TextToolsKeepTheirPhrasesTests(unittest.TestCase):
    def test_this_the_text_and_the_clipboard_are_left_to_the_text_tools(self):
        for text, tool in (("reverse this text", "reverse_text"), ("reverse the text in my clipboard", "reverse_text"),
                           ("is this a palindrome", "palindrome_check"),
                           ("spell hello using the phonetic alphabet", "nato_spell"),
                           ("shuffle the list apples, pears and plums", "shuffle_list")):
            with self.subTest(text):
                self.assertIsNone(quick_answer(text))
                self.assertEqual(match_command(text).name, tool)

    def test_plain_words_still_get_the_instant_answer(self):
        self.assertEqual(quick_answer("reverse hello"), "olleh")
        self.assertEqual(quick_answer("spell hello"), "H E L L O")
        self.assertEqual(quick_answer("is racecar a palindrome"), "Yes, racecar is a palindrome.")


# Ordinary sentences of the kinds the everyday phrases sit next to: desktop orders, chat, questions, "how do I" help.
ORDINARY = (
    "open notepad and type hello world", "write a letter to my landlord about the heating", "send a message to sam",
    "email john the report", "what time is it in tokyo", "add milk to my shopping list", "add a new tab",
    "bookmark this page", "save this file", "save as pdf", "log in to my account", "find my tax documents",
    "who wrote hamlet", "when was the moon landing", "how much memory does chrome use", "click the save button",
    "go back", "close this tab", "copy this", "paste the text", "select all", "undo that", "delete this file",
    "delete the last line", "clear my history", "read this page aloud", "translate hello into french",
    "count to ten", "choose the second option", "select the first result", "set the volume to fifty",
    "set an alarm for seven", "make this text bold", "make a new folder called photos", "make a note of this",
    "make a list of my tasks", "sort my downloads by date", "shuffle my playlist", "tell me a joke",
    "remember that my wifi password is on the fridge", "what did i do yesterday", "call mom", "show my history",
    "list the windows", "i weigh the apples", "i walked to the shop", "i drank coffee", "i feel tired",
    "i owe you one", "do i have any meetings today", "how do i add a contact", "how do i log my weight",
    "i had a great day", "i had a call with john", "i took the bus", "the water is cold", "my password is wrong",
    "compare chrome and firefox", "split the screen", "keep going", "next", "stop", "read more", "mark this as done",
    "set focus mode", "kill chrome", "organise my downloads", "rename this file to report",
)


class OrdinarySentencesAreNotHijackedTests(unittest.TestCase):
    def test_ordinary_sentences_do_not_reach_an_everyday_tool(self):
        everyday = SAVES | LOOKS_UP | ANSWERS | CHOICES
        taken = {text: match_command(text).name for text in ORDINARY
                 if match_command(text) and match_command(text).name in everyday}
        self.assertEqual(taken, {})

    def test_the_wordings_that_are_meant_for_them_still_reach_them(self):
        for text, tool in (("i ate 500 calories", "calorie_log"), ("i took my pills", "medication_log"),
                           ("i drank two glasses of water", "water_log"), ("is 17 prime", "prime_check"),
                           ("i lent my car to my brother", "lend_add"), ("what should i eat tonight", "meal_idea")):
            with self.subTest(text):
                self.assertEqual(match_command(text).name, tool)


if __name__ == "__main__":
    unittest.main()
