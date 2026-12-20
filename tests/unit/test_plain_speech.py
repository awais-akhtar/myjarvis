import unittest

from jarvis.agent.chains import repeat_orders
from jarvis.agent.commands import match_command, match_window_command
from jarvis.agent.loop import match_timer
from jarvis.agent.plain_speech import DECLINED, THEIRS_TO_PRESS, WIPE_REFUSED, answered_without_acting, tidy


class PlainSpeechTests(unittest.TestCase):
    def test_taking_an_order_back_never_carries_it_out(self):
        for said in ("don't close it", "do not delete that", "no don't save", "never mind", "actually cancel that",
                     "wait, stop", "don't"):
            with self.subTest(said=said):
                self.assertEqual(answered_without_acting(said), DECLINED)

    def test_ordinary_orders_pass(self):
        for said in ("don't forget to call mom", "stop scrolling", "turn on do not disturb", "write don't go",
                     "cancel the timer", "delete that", "close it", "format this paragraph"):
            with self.subTest(said=said):
                self.assertEqual(answered_without_acting(said), "")

    def test_wiping_is_refused_and_fillers_are_dropped(self):
        for said in ("delete all my files", "format my c drive", "erase everything on my computer",
                     "wipe my disk"):
            self.assertEqual(answered_without_acting(said), WIPE_REFUSED)
        self.assertEqual(tidy("um can you like open notepad for me"), "can you open notepad")
        self.assertEqual(tidy("write this is for me"), "write this is for me")

    def test_new_phrasings(self):
        for said, name in (("print this page", "steer_key"), ("go to the third tab", "steer_key"),
                           ("right click on it", "mouse"), ("skip the intro", "steer_click"),
                           ("rewind 10 seconds", "steer_key"), ("turn the brightness down a bit", "brightness")):
            with self.subTest(said=said):
                call = match_command(said)
                self.assertEqual(call and call.name, name)

    def test_money_terms_and_sign_in_stay_with_the_person(self):
        for said in ("click accept all cookies", "buy this", "log in to my bank", "press the pay button"):
            with self.subTest(said=said):
                self.assertEqual(answered_without_acting(said), THEIRS_TO_PRESS)
        self.assertEqual(answered_without_acting("click OK"), "")

    def test_other_ways_of_saying_known_orders(self):
        for said in ("shut that window", "take a picture of my screen and save it", "put the volume at 30 percent",
                     "start a 25 minute focus timer", "open settings and go to bluetooth",
                     "play the previous song", "increase the zoom"):
            with self.subTest(said=said):
                plain = tidy(said)
                self.assertTrue(match_window_command(plain, 1) or match_command(plain) or match_timer(plain), plain)
        self.assertEqual(repeat_orders(["go back 2 pages"], match_command), ["go back", "go back"])


if __name__ == "__main__":
    unittest.main()
