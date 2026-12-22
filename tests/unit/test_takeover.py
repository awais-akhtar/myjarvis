"""The person's own mouse or a double Escape ends Jarvis's work; Jarvis's own input never does."""
import ctypes
import unittest

from jarvis.agent.stop import Stop
from jarvis.tools import takeover
from jarvis.tools.takeover import Takeover


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class TakeoverTests(unittest.TestCase):
    def setUp(self):
        self.clock, self.stop, self.told = Clock(), Stop(), []
        self.takeover = Takeover(self.stop, self.clock, self.told.append)
        self.takeover.arm()

    def sweep(self, injected, steps=4, step=10, start=500):
        """A hand (or Jarvis) moving ``steps`` times, ``step`` pixels each, a few milliseconds apart."""
        said = ""
        for i in range(steps + 1):
            self.clock.now += 0.01
            said = self.takeover.handle("move", injected, x=start + i * step, y=300) or said
        return said

    def test_a_real_hand_moving_the_mouse_takes_over(self):
        self.assertEqual(self.sweep(injected=False), "mouse")
        self.assertTrue(self.stop.event.is_set())
        self.assertEqual(self.told, ["mouse"])

    def test_jarvis_moving_its_own_pointer_never_does(self):
        self.assertEqual(self.sweep(injected=True, steps=200, step=20), "")
        self.assertFalse(self.stop.event.is_set())

    def test_a_small_bump_is_not_a_takeover(self):
        self.assertEqual(self.sweep(injected=False, steps=2, step=5), "")
        self.assertFalse(self.stop.event.is_set())

    def test_slow_drift_is_not_a_takeover(self):
        for i in range(40):
            self.clock.now += 1.0  # each small move is far apart in time, so none adds up to the limit
            self.assertEqual(self.takeover.handle("move", False, x=500 + i * 10, y=300), "")

    def test_a_hand_that_starts_after_jarvis_moved_counts_from_where_the_pointer_is(self):
        self.sweep(injected=True, steps=50, step=20)
        self.assertEqual(self.sweep(injected=False, start=1500), "mouse")

    def press(self, down, injected=False, gap=0.2):
        self.clock.now += gap
        return self.takeover.handle("escape", injected, down=down)

    def test_two_escape_presses_take_over_and_one_does_not(self):
        self.assertEqual(self.press(True), "")
        self.press(False, gap=0.05)
        self.assertEqual(self.press(True), "escape")
        self.assertTrue(self.stop.event.is_set())

    def test_holding_escape_down_is_one_press(self):
        self.press(True)
        for _ in range(10):
            self.assertEqual(self.press(True, gap=0.03), "")
        self.assertFalse(self.stop.event.is_set())

    def test_two_presses_far_apart_are_two_single_presses(self):
        self.press(True)
        self.press(False)
        self.assertEqual(self.press(True, gap=2.0), "")

    def test_jarvis_pressing_escape_to_close_a_popup_never_takes_over(self):
        for _ in range(4):
            self.press(True, injected=True)
            self.press(False, injected=True)
        self.assertFalse(self.stop.event.is_set())

    def test_it_only_listens_while_jarvis_is_acting(self):
        self.takeover.disarm()
        self.assertEqual(self.sweep(injected=False), "")
        self.assertFalse(self.stop.event.is_set())

    def test_nested_watching_listens_until_the_outermost_one_ends(self):
        self.takeover.disarm()
        with self.takeover.watching():
            with self.takeover.watching():
                pass
            self.assertTrue(self.takeover.armed)
        self.assertFalse(self.takeover.armed)

    def test_it_stops_once_and_listens_again_for_the_next_task(self):
        self.sweep(injected=False)
        self.stop.event.clear()
        self.assertEqual(self.sweep(injected=False, start=900), "")  # still the same task: already stopped
        self.takeover.disarm()
        self.takeover.arm()  # the next task
        self.assertEqual(self.sweep(injected=False, start=900), "mouse")

    def test_it_can_be_switched_off(self):
        self.takeover.enabled = False
        self.assertEqual(self.sweep(injected=False), "")

    def test_a_failing_notice_never_undoes_the_stop(self):
        def boom(_):
            raise RuntimeError("notice failed")
        self.takeover.on_takeover = boom
        self.assertEqual(self.sweep(injected=False), "mouse")
        self.assertTrue(self.stop.event.is_set())

    def test_the_reason_is_kept_for_the_message_and_cleared_for_the_next_task(self):
        self.sweep(injected=False)
        self.assertEqual(self.takeover.reason, "mouse")
        self.takeover.disarm()
        self.takeover.arm()
        self.assertEqual(self.takeover.reason, "")


class HookMessageTests(unittest.TestCase):
    """What Windows hands a hook is read exactly; no hook is installed here."""

    def test_keyboard_message_reads_key_press_and_injected_mark(self):
        for flags, injected in ((0, False), (takeover.LLKHF_INJECTED, True)):
            event = takeover._KeyboardEvent(takeover.VK_ESCAPE, 1, flags, 0, 0)
            self.assertEqual(takeover.read_key(takeover.WM_KEYDOWN, ctypes.addressof(event)),
                             (takeover.VK_ESCAPE, True, injected))
            self.assertEqual(takeover.read_key(takeover.WM_KEYUP, ctypes.addressof(event))[1], False)

    def test_mouse_message_reads_position_and_injected_mark(self):
        for flags, injected in ((0, False), (takeover.LLMHF_INJECTED, True)):
            event = takeover._MouseEvent(640, 480, 0, flags, 0, 0)
            self.assertEqual(takeover.read_mouse(takeover.WM_MOUSEMOVE, ctypes.addressof(event)),
                             (640, 480, injected))

    def test_only_moves_are_read_from_the_mouse(self):
        event = takeover._MouseEvent(1, 2, 0, 0, 0, 0)
        self.assertIsNone(takeover.read_mouse(0x201, ctypes.addressof(event)))  # a button press


if __name__ == "__main__":
    unittest.main()
