import unittest

from jarvis.agent.send_gate import SendGate
from jarvis.agent.skill_commands import match_skills
from jarvis.models.types import Call
from jarvis.tools.steering import Item, Steering
from jarvis.tools.writing import CHATS


def gate(words="I will be late", title="Inbox - Gmail - Google Chrome", clock=None):
    return SendGate(lambda: words, lambda: title, CHATS, clock or (lambda: 0.0))


class SendGateTests(unittest.TestCase):
    def test_every_way_of_sending_is_held_and_read_back(self):
        sending = (Call("direct", "steer_send", {}), Call("direct", "press_key", {"key": "ctrl+enter"}),
                   Call("direct", "steer_click", {"text": "Send"}), Call("direct", "control_action", {"name": "Post"}))
        for call in sending:
            with self.subTest(call=call):
                said = gate().holds(call)
                self.assertIn("I will be late", said)
                self.assertIn("Say yes", said)

    def test_ordinary_calls_pass_and_enter_only_counts_in_a_chat(self):
        for call in (Call("direct", "press_key", {"key": "ctrl+s"}), Call("direct", "steer_click", {"text": "Sender"}),
                     Call("direct", "steer_click", {"text": "Inbox"}), Call("direct", "press_key", {"key": "enter"})):
            self.assertEqual(gate(title="Notes - Notepad").holds(call), "")
        self.assertNotEqual(gate(title="Ali - WhatsApp").holds(Call("direct", "press_key", {"key": "enter"})), "")
        self.assertEqual(gate(title="PowerShell").holds(Call("direct", "press_key", {"key": "enter"})), "")

    def test_only_a_fresh_yes_releases_it_and_it_releases_once(self):
        now = [0.0]
        door = gate(clock=lambda: now[0])
        call = Call("direct", "steer_send", {})
        door.holds(call)
        self.assertEqual(door.answer("Yes."), "yes")
        sent = door.release()
        self.assertEqual(door.holds(sent), "")
        self.assertNotEqual(door.holds(sent), "")  # a second try is asked about again

    def test_no_or_anything_else_or_a_late_yes_cancels(self):
        for reply in ("no", "scroll down", "open notepad"):
            door = gate()
            door.holds(Call("direct", "steer_send", {}))
            self.assertIn(door.answer(reply), {"no", ""})
            self.assertIsNone(door.pending)
            self.assertEqual(door.answer("yes"), "")
        now = [0.0]
        late = gate(clock=lambda: now[0])
        late.holds(Call("direct", "steer_send", {}))
        now[0] = 500
        self.assertEqual(late.answer("yes"), "")

    def test_a_box_that_cannot_be_read_still_asks(self):
        self.assertIn("cannot read", gate(words="").holds(Call("direct", "steer_send", {})))

    def test_spoken_orders(self):
        for said, name in (("send it", "steer_send"), ("post this", "steer_send"), ("submit the form", "steer_send"),
                           ("reply to him saying I will be late", "steer_reply"), ("reply with thanks", "steer_reply")):
            with self.subTest(said=said):
                self.assertEqual(match_skills(said).name, name)
        self.assertEqual(match_skills("reply to him saying I will be late").arguments["text"], "I will be late")


class Screen:
    def __init__(self, names):
        self.items = [Item(n, 100 + 120 * i, 400, 100, 40, "Button") for i, n in enumerate(names)]

    def find(self, text, handle, title):
        return [i for i in self.items if text in i.name.lower()]


class Typing:
    def __init__(self):
        self.pressed, self.typed, self.clicked = [], [], []

    def press(self, handle, key):
        self.pressed.append(key)

    def type(self, handle, text):
        self.typed.append(text)

    def click(self, x, y):
        self.clicked.append((x, y))


class SteeringSendTests(unittest.TestCase):
    def make(self, names, title="Inbox - Gmail - Google Chrome"):
        import tempfile
        io = Typing()
        steering = Steering(tempfile.mkdtemp(), screen=Screen(names), mouse=io, keys=io,
                            windows=type("W", (), {"target": lambda self: {"handle": 1, "title": title}})(),
                            sleep=lambda s: None)
        steering._click = lambda item, h, t, said="": (io.clicked.append(item.name) or {"say": said, "verified": True})
        return steering, io

    def test_send_clicks_its_button_or_uses_the_key_for_the_window(self):
        steering, io = self.make(["Send", "Discard"])
        self.assertTrue(steering.send()["verified"])
        self.assertEqual(io.clicked, ["Send"])
        steering, io = self.make([], "Ali - WhatsApp")
        steering.send()
        self.assertEqual(io.pressed, ["enter"])
        steering, io = self.make([], "Report - Notepad")
        self.assertFalse(steering.send()["verified"])
        self.assertEqual(io.pressed, [])

    def test_reply_opens_the_reply_types_and_asks_for_the_yes(self):
        steering, io = self.make(["Reply", "Reply all", "Forward"])
        result = steering.reply("I will be late")
        self.assertEqual((io.clicked, io.typed), (["Reply"], ["I will be late"]))
        self.assertTrue(result["await_send"])
        self.assertEqual(io.pressed, [])  # typing never presses Enter
        self.assertFalse(self.make([], "Report - Notepad")[0].reply("hi")["verified"])

    def test_the_agent_holds_a_send_until_the_person_says_yes(self):
        from unittest.mock import MagicMock

        from jarvis.agent import loop
        from jarvis.tools.base import Tool
        ran = []
        made = loop.Agent(MagicMock(), {}, MagicMock(), MagicMock(), MagicMock(return_value=True))
        made.interpreter = None
        made.gate = gate()
        made.store.memories.return_value = []
        made.tools["steer_send"] = Tool("send", lambda: ran.append("sent") or {"say": "Sent."}, {})
        first = made.run("send it")
        self.assertIn("Say yes", first)
        self.assertEqual(ran, [])
        self.assertEqual(made.run("yes"), "Sent.")
        self.assertEqual(ran, ["sent"])
        self.assertIn("Say yes", made.run("send it"))
        self.assertIn("did not send", made.run("no"))
        self.assertNotEqual(made.run("yes"), "Sent.")
        self.assertEqual(ran, ["sent"])


if __name__ == "__main__":
    unittest.main()
