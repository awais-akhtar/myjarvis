import tempfile
import unittest
from pathlib import Path

from jarvis.agent.clipboard_commands import match_clipboard
from jarvis.agent.dictation_commands import match_dictation
from jarvis.agent.selfcheck_commands import match_selfcheck
from jarvis.tools.clipboard_history import ClipboardHistory, looks_secret
from jarvis.tools.dictation import Dictation
from jarvis.tools.selfcheck import Checker, Skip, data_dir_probe, model_probe, office_probe


class DictationTests(unittest.TestCase):
    def setUp(self):
        self.typed, self.erased = [], []
        self.d = Dictation(self.typed.append, self.erased.append)
        self.d.start()

    def test_punctuation_and_capitals(self):
        self.d.process("hello comma i think so question mark")
        self.d.process("yes full stop")
        self.assertEqual("".join(self.typed), "Hello, I think so? Yes.")

    def test_brackets_and_lines(self):
        self.d.process("open bracket note close bracket new line next")
        self.assertEqual("".join(self.typed), "(Note)\nNext")

    def test_delete_that_counts_chunk(self):
        self.d.process("hello there")
        self.d.process("delete that")
        self.assertEqual(self.erased, [len("Hello there")])

    def test_unsupported_and_stop(self):
        self.assertIn("do not support", self.d.process("select all and delete"))
        self.d.process("stop dictation")
        self.assertFalse(self.d.active)
        self.assertEqual(self.typed, [])

    def test_refuse(self):
        d = Dictation(self.typed.append, refuse_if=lambda: "password field")
        d.start()
        self.assertEqual(d.process("hunter two"), "password field")
        self.assertEqual(self.typed, [])

    def test_commands(self):
        self.assertEqual(match_dictation("Start dictation.").name, "start_dictation")
        self.assertEqual(match_dictation("stop dictation").name, "stop_dictation")
        self.assertIsNone(match_dictation("hello"))


class ClipboardTests(unittest.TestCase):
    def test_secrets(self):
        self.assertTrue(looks_secret("4242 4242 4242 4242"))
        self.assertTrue(looks_secret("sk-abcdefgh12345678"))
        self.assertTrue(looks_secret("Abcdef1234567890XyZ"))
        self.assertFalse(looks_secret("meeting at noon with the team"))

    def test_history(self):
        current, setter = [""], []
        h = ClipboardHistory(lambda: current[0], setter.append)
        for value in ["one", "one", "two", "sk-abcdefgh12345678", "x" * 3000]:
            current[0] = value
            h.poll_once()
        self.assertEqual(h.get_item(2)["say"], "Copy 2: two")
        self.assertEqual(len(h._items), 3)
        self.assertEqual(len(h._items[0]), 2000)
        h.paste_item(2)
        self.assertEqual(setter, ["two"])
        h.clear()
        self.assertEqual(h.list_items()["count"], 0)

    def test_limit_and_save(self):
        current = [""]
        with tempfile.TemporaryDirectory() as tmp:
            h = ClipboardHistory(lambda: current[0], print, Path(tmp) / "c" / "h.txt")
            for n in range(30):
                current[0] = f"item {n}"
                h.poll_once()
            self.assertEqual(len(h._items), 25)
            h.save()
            self.assertTrue((Path(tmp) / "c" / "h.txt").exists())

    def test_commands(self):
        self.assertEqual(match_clipboard("paste the second one").arguments, {"number": 2})
        self.assertEqual(match_clipboard("show my last 5 copies").arguments, {"count": 5})
        self.assertEqual(match_clipboard("what did I copy before this").name, "clipboard_history_get")
        self.assertIsNone(match_clipboard("paste it"))


class SelfCheckTests(unittest.TestCase):
    def test_checker(self):
        def bad():
            raise RuntimeError("no mic")

        def skip():
            raise Skip("none")
        result = Checker({"microphone": bad, "model": lambda: "ok", "office": skip}).run()
        self.assertFalse(result["ok"])
        self.assertEqual([r["status"] for r in result["results"]], ["fail", "pass", "skip"])
        self.assertIn("Problems: microphone", result["say"])
        self.assertEqual(len(Checker({"microphone": bad, "model": bad}).run("mic")["results"]), 1)

    def test_probes(self):
        self.assertEqual(model_probe("http://x/", get=lambda url: 200)(), "http://x/")
        with self.assertRaises(Skip):
            office_probe(lambda p: (_ for _ in ()).throw(OSError()))()
        self.assertEqual(office_probe(lambda p: p.startswith("Word"))(), "Word")
        with tempfile.TemporaryDirectory() as tmp:
            data_dir_probe(Path(tmp))()

    def test_commands(self):
        self.assertEqual(match_selfcheck("are you working?").arguments, {"only": ""})
        self.assertEqual(match_selfcheck("check your microphone").arguments, {"only": "microphone"})


if __name__ == "__main__":
    unittest.main()
