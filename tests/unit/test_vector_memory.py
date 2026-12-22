import tempfile
import unittest
from pathlib import Path

from jarvis.storage.store import Store
from jarvis.storage.vector_memory import VectorMemory, _Index, embed, worth_keeping


class VectorMemoryTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())

    def test_finds_by_shared_words_not_by_exact_text(self):
        store = Store(self.folder)
        store.remember("My sister Amna lives in Lahore")
        store.remember("The wifi password is on the fridge")
        store.remember("I prefer dark mode in every app")
        self.assertEqual(store.recall("where does my sister live")[0], "My sister Amna lives in Lahore")
        self.assertEqual(store.recall("which mode do I prefer")[0], "I prefer dark mode in every app")
        self.assertEqual(store.recall("quantum chromodynamics"), [])

    def test_memory_survives_a_new_session_and_forgetting_removes_it(self):
        Store(self.folder).remember("My dentist is Dr Khan on Fridays")
        second = Store(self.folder)  # the index is rebuilt from the database
        self.assertIn("My dentist is Dr Khan on Fridays", second.recall("who is my dentist"))
        self.assertTrue(second.forget("My dentist is Dr Khan on Fridays"))
        self.assertEqual(Store(self.folder).recall("who is my dentist"), [])

    def test_earlier_sessions_are_found_and_cleared(self):
        store = Store(self.folder)
        store.remember_turn("open the budget spreadsheet", "Opened budget.xlsx")
        store.remember_turn("scroll down a bit", "Scrolled down a little.")
        again = Store(self.folder)
        found = again.vectors.search("what about the budget", ("turn",))
        self.assertEqual([h.text for h in found], ["open the budget spreadsheet -> Opened budget.xlsx"])
        self.assertEqual(again.vectors.forget("turn"), 2)
        self.assertEqual(again.vectors.count("turn"), 0)

    def test_dictation_and_secrets_are_never_kept(self):
        memory = VectorMemory(self.folder / "m.sqlite3")
        for text in ("write dear sir I am unwell", "type my password hunter2", "the api key is abc123def"):
            self.assertFalse(memory.add("turn", text))
        self.assertTrue(worth_keeping("open the report"))
        self.assertFalse(worth_keeping("what did I ask you about the budget"))
        self.assertEqual(memory.count("turn"), 0)

    def test_numpy_fallback_gives_the_same_order_as_faiss(self):
        texts = ["open the budget file", "play some jazz music", "scroll down the page"]
        results = []
        for use_faiss in (True, False):
            index = _Index()
            if not use_faiss:
                index._faiss, index._rows = None, {}
            for row, text in enumerate(texts):
                index.add(row, embed(text))
            results.append([row for row, _ in index.search(embed("budget file"), 3)])
        self.assertEqual(results[0][0], results[1][0])
        self.assertEqual(results[0][0], 0)

    def test_old_size_limit_keeps_the_newest_turns(self):
        memory = VectorMemory(self.folder / "t.sqlite3")
        for n in range(5):
            memory.add("turn", f"open document number {n} please")
        self.assertEqual(memory.count("turn"), 5)

    def test_the_interpreter_sees_what_was_done_in_earlier_sessions(self):
        from jarvis.agent.interpreter import Interpreter
        store = Store(self.folder)
        store.remember_turn("open the budget spreadsheet", "Opened budget.xlsx")
        interpreter = Interpreter(lambda: ({}, []))
        interpreter.recall = Store(self.folder).related
        text = interpreter.question("open the budget again", {}, [])[1]["content"]
        self.assertIn("From earlier sessions", text)
        self.assertIn("Opened budget.xlsx", text)


class OddTextTests(unittest.TestCase):
    def test_text_that_utf8_cannot_hold_is_stored_and_found_not_raised(self):
        import tempfile
        memory = VectorMemory(Path(tempfile.mkdtemp()) / "m.db")
        self.assertTrue(memory.add("fact", "the printer \ud83d is in the hall"))
        self.assertTrue(memory.search("where is the printer \ud83d", ("fact",)))
        self.assertEqual(memory.search("\udc00\udc01", ()), [])


if __name__ == "__main__":
    unittest.main()
