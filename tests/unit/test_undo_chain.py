import unittest

from jarvis.agent.undo_commands import match_undo
from jarvis.tools.undo import UndoLog
from jarvis.tools.writing import Writer


def run(log, name, args=None, result=None):
    args, result = args or {}, result or {"verified": True}
    log.before(name, args)
    log.record(name, args, result)


class Typed:
    """Writer pieces that record what is erased instead of touching a window."""

    def __init__(self):
        self.erased = []
        self.writer = Writer(compose=lambda p: "", target=lambda: {"handle": 1, "title": "Notes - Notepad"},
                             typer=lambda *a: None, press=lambda *a: None, refuse_if=lambda: "",
                             erase=lambda handle, count, *e: self.erased.append(count), focus_window=lambda h: None)


class UndoChainTests(unittest.TestCase):
    def test_a_whole_chain_is_taken_back_newest_first_and_older_changes_are_left(self):
        log, scrolled = UndoLog(), []
        typed = Typed()
        log.register(("write_text",), typed.writer.undo_step)
        log.register(("steer_scroll",), lambda a, r: ("the scroll", lambda: scrolled.append(r["notches"]) or False))
        log.new_turn()
        run(log, "steer_scroll", result={"verified": True, "notches": 3, "direction": "down"})  # an earlier order
        log.new_turn()
        typed.writer.write_text("hello there")
        run(log, "write_text", {"text": "hello there"}, {"verified": True})
        typed.writer.write_text("and more")
        run(log, "write_text", {"text": "and more"}, {"verified": True})
        run(log, "steer_scroll", result={"verified": True, "notches": 5, "direction": "down"})
        log.new_turn()  # the order "undo all of that"
        result = log.undo(whole=True)
        self.assertEqual(typed.erased, [9, 11])  # the second piece was typed with a space before it
        self.assertEqual(scrolled, [5])
        self.assertEqual(result["undone"], 3)
        self.assertEqual(len(log), 1)  # the earlier scroll is still there

    def test_an_irreversible_step_stops_the_undo_and_says_so(self):
        log = UndoLog()
        log.new_turn()
        log.register(("steer_scroll",), lambda a, r: ("the scroll", lambda: False))
        run(log, "steer_scroll", result={"verified": True, "notches": 1, "direction": "up"})
        run(log, "edit_text", {"action": "delete"})
        result = log.undo(whole=True)
        self.assertEqual(result["undone"], 0)
        self.assertIn("Ctrl+Z", result["say"])
        self.assertFalse(result["verified"])

    def test_failed_typing_leaves_nothing_to_undo(self):
        log, typed = UndoLog(), Typed()
        log.register(("write_text",), typed.writer.undo_step)
        run(log, "write_text", result={"verified": False})
        self.assertEqual(len(log), 0)

    def test_typed_text_is_erased_only_in_the_window_it_was_typed_in(self):
        typed = Typed()
        typed.writer.write_text("hello there")
        label, restore = typed.writer.undo_step({}, {"verified": True})
        self.assertIn("11 characters", label)
        self.assertTrue(restore())
        self.assertEqual(typed.erased, [11])
        typed.writer.write_text("again")
        _, restore = typed.writer.undo_step({}, {"verified": True})
        typed.writer._target = lambda: {"handle": 2, "title": "Other"}
        with self.assertRaises(RuntimeError):
            restore()

    def test_the_phrases(self):
        for said in ("undo all of that", "undo everything", "undo the whole thing", "take back the whole chain"):
            self.assertEqual(match_undo(said).arguments, {"whole": True})
        self.assertEqual(match_undo("undo that").arguments, {"count": 1})


if __name__ == "__main__":
    unittest.main()
