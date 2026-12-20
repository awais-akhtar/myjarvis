import unittest

from jarvis.agent.chains import AGAIN, repeat_orders, split_orders, wait_seconds
from jarvis.agent.commands import match_command, match_front_command


def orders(sentence):
    return split_orders(sentence, lambda part: match_command(part) or match_front_command(part, 0))


class ChainTests(unittest.TestCase):
    def test_a_long_sentence_becomes_its_orders(self):
        said = "open notepad and write hello then give two line space and write goodbye then save it"
        expected = ["open notepad", "write hello", "give two line space", "write goodbye", "save it"]
        self.assertEqual(orders(said), expected)

    def test_words_being_dictated_are_kept_together(self):
        self.assertIsNone(orders("write salt and pepper"))
        self.assertIsNone(orders("write I will go and see them"))
        self.assertEqual(orders("write bread and butter then save it"), ["write bread and butter", "save it"])

    def test_one_piece_that_is_no_order_leaves_the_sentence_whole(self):
        self.assertIsNone(orders("select the file and summarise what my boss thinks"))

    def test_counts_waits_and_repeats(self):
        def known(part):
            return match_command(part) or match_front_command(part, 0)

        steps = repeat_orders(["scroll down three times", "write ha ha twice"], known)
        self.assertEqual(steps, ["scroll down"] * 3 + ["write ha ha twice"])
        self.assertEqual((wait_seconds("wait two seconds"), wait_seconds("wait for me")), (2, 0))
        self.assertTrue(AGAIN.fullmatch("do that again"))

    def test_an_unknown_piece_after_then_is_kept_for_the_model(self):
        said = "open notepad then show me the funny stuff"
        self.assertEqual(split_orders(said, match_command, lambda p: p.startswith("show")),
                         ["open notepad", "show me the funny stuff"])

    def test_a_count_inside_a_chain(self):
        said = "scroll down 3 times then wait 2 seconds then scroll up"
        self.assertEqual(orders(said), ["scroll down 3 times", "wait 2 seconds", "scroll up"])
        self.assertEqual(match_command("click on Night Visitor").name, "steer_click")

    def test_one_slow_scroll_is_not_two(self):
        self.assertIsNone(orders("not so fast, just a little bit"))


if __name__ == "__main__":
    unittest.main()
