import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jarvis.agent.interpreter import ORDER, Interpreter
from jarvis.models.types import Call, Reply


def brain(items=("Home", "Comedy", "Pay now")):
    window = {"handle": 5, "title": "Films"}
    return Interpreter(lambda: (window, [(label, 10 * n, 20) for n, label in enumerate(items, 1)]))


def answering(name, **arguments):
    return lambda messages, tools: Reply("", [Call("1", name, arguments)])


class InterpreterTests(unittest.TestCase):
    def test_picker_receives_window_and_last_turn(self):
        interpreter = brain()
        interpreter.remember("choose home", "clicked Home")

        def choose(messages, schema):
            prompt = messages[-1]["content"]
            self.assertIn("Window: Films", prompt)
            self.assertIn("choose home -> clicked Home", prompt)
            self.assertIn("Order: the other one", prompt)
            return '{"number":2}'

        call, _ = interpreter.decide("the other one", answering("not_an_order"), choose)
        self.assertEqual(call.arguments["target"], "20,20")

    def test_duplicate_labels_require_a_number(self):
        call, say = brain(("Play", " PLAY ")).decide("play it", answering("click_item", number=1))
        self.assertIsNone(call)
        self.assertIn("show numbers", say)

    def test_malformed_choices_cannot_select_first_item(self):
        for raw in ('{"number":true}', '{"number":1.8}'):
            call, _ = brain().decide("pick one", answering("not_an_order"), lambda *_, raw=raw: raw)
            self.assertIsNone(call)
        call, _ = brain().decide("pick one", answering("click_item", number=True))
        self.assertIsNone(call)

    def test_scroll_direction_in_plain_text_and_json(self):
        for raw, expected in [('scroll left 2', "left"), ('{"action":"scroll","text":"right"}', "right"),
                              ('scroll left or right', None), ('scroll sideways', None), ('{"action":[]}', None)]:
            call, _ = brain().decide("move over", lambda *_, raw=raw: Reply(raw, []))
            self.assertEqual(call.arguments["direction"] if call else None, expected)

    def test_item_number_becomes_a_visible_click(self):
        call, say = brain().decide("show me funny ones", answering("click_item", number=2))
        self.assertEqual((call.name, call.arguments, say), ("mouse", {"action": "click", "target": "20,20"}, ""))

    def test_money_and_unknown_items_are_not_clicked(self):
        for number in (3, 9):
            call, say = brain().decide("press it", answering("click_item", number=number))
            self.assertIsNone(call)
            self.assertTrue(say)

    def test_conversation_is_left_alone(self):
        self.assertEqual(brain().decide("what is this", answering("not_an_order")), (None, ""))
        self.assertIsNone(ORDER.match("what is the capital of France"))

    def test_loose_wording_is_asked_as_a_choice_of_item(self):
        asked = []

        def choose(messages, schema):
            asked.append(messages[-1]["content"])
            return '{"number": 2}'

        call, _ = brain().decide("I want something light", answering("not_an_order"), choose)
        self.assertEqual(call.arguments["target"], "20,20")
        brain().decide("write hello", answering("type_text", text="hello"), choose)
        self.assertEqual(len(asked), 1)  # writing is never a choice among the items

    def test_recent_orders_reach_the_model(self):
        interpreter = brain()
        interpreter.remember("click comedy", "clicked Comedy")
        question = interpreter.question("no, the other one", {"title": "Films"}, [])
        self.assertIn("click comedy -> clicked Comedy", question[-1]["content"])

    def test_counting_means_the_posters_not_the_menu(self):
        from jarvis.tools.steering import Item, main_group

        menu = [Item(name, 10, 10, 90, 40, "Button") for name in ("Home", "TV Shows", "Movies")]
        cards = [Item(name, 10, 200, 240, 150, "Button") for name in ("Dark House", "Visitor")]
        self.assertEqual(main_group(menu + cards), cards)


class StartupTests(unittest.TestCase):
    def test_the_whole_agent_can_be_built(self):
        from jarvis.app.factory import create_agent
        from jarvis.config import Settings

        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ", {"JARVIS_DATA_DIR": str(Path(folder))}):
            agent = create_agent(Settings(), lambda *args: False)
        self.assertIsNotNone(agent.interpreter)
        self.assertTrue({"write_text", "steer_click"} <= set(agent.tools))



class LiveWritingTests(unittest.TestCase):
    def test_sentences_are_typed_while_the_model_is_still_writing(self):
        import time

        from jarvis.tools.writing import Writer

        typed, seen_early = [], []

        def compose(prompt, on_text):
            on_text("One. Tw")
            time.sleep(0.8)
            seen_early.append("".join(typed))
            return "One. Two."

        window = {"handle": 3, "title": "notes - Notepad"}
        writer = Writer(compose, stream=compose, target=lambda: window,
                        typer=lambda handle, text, *events: typed.append(text),
                        press=lambda *args: None, refuse_if=lambda: "", focus_window=lambda handle: None,
                        popup=lambda handle: None)
        self.assertTrue(writer.compose_text("paragraph", "counting")["verified"])
        self.assertEqual((seen_early, "".join(typed)), (["One."], "One. Two."))


if __name__ == "__main__":
    unittest.main()
