"""Mouse control: spoken commands, position parsing and bounds."""
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from jarvis.agent.commands import match_command, match_front_command
from jarvis.tools import mouse, pointer


def gui(x=400, y=300, size=(1920, 1080)):
    fake = MagicMock()
    fake.size.return_value = size
    fake.position.return_value = SimpleNamespace(x=x, y=y)
    return fake


class MouseCommandTests(unittest.TestCase):
    def test_spoken_commands(self):
        cases = {
            "where is the mouse": ("position", ""),
            "click": ("click", ""), "double click": ("double", ""), "right click": ("right", ""),
            "click here": ("click", ""), "double click at the center": ("double", "center"),
            "right click at 500, 300": ("right", "500, 300"), "click on top left": ("click", "top left"),
            "move the mouse to the center": ("move", "center"), "move the cursor left 200": ("move", "left 200"),
            "move my mouse up": ("move", "up"),
        }
        for text, (action, target) in cases.items():
            with self.subTest(text):
                call = match_command(text)
                self.assertEqual((call.name, call.arguments["action"], call.arguments.get("target", "")),
                                 ("mouse", action, target))

    def test_drag(self):
        call = match_command("drag from 100,200 to 400,500")
        self.assertEqual(call.arguments, {"action": "drag", "target": "100,200", "to": "400,500"})

    def test_a_named_control_is_not_taken_by_the_mouse(self):
        for text in ("click Save", "click right", "click the button", "click Left"):
            with self.subTest(text):
                self.assertIsNone(match_command(text))
        self.assertEqual(match_front_command("click Save", 4).name, "control_action")


class MousePositionTests(unittest.TestCase):
    def run_mouse(self, fake, *args):
        with patch.object(mouse, "_gui", return_value=fake), patch("pyautogui.moveTo", fake.moveTo), \
             patch("pyautogui.position", fake.position), patch("pyautogui.size", fake.size), \
             patch.object(pointer, "show_ripple"):
            return mouse.mouse(*args)

    def test_named_places_and_relative_steps(self):
        fake = gui()
        self.run_mouse(fake, "move", "center")
        self.assertEqual(fake.moveTo.call_args.args, (960, 540))
        self.run_mouse(fake, "move", "left 150")
        self.assertEqual(fake.moveTo.call_args.args, (250, 300))

    def test_steps_stop_at_the_screen_edge(self):
        fake = gui(x=20, y=10)
        self.run_mouse(fake, "move", "up 500")
        self.assertEqual(fake.moveTo.call_args.args, (20, 0))

    def test_pixels_off_the_screen_are_refused(self):
        fake = gui()
        for target in ("5000,100", "100,9000"):
            with self.subTest(target), self.assertRaises(ValueError):
                self.run_mouse(fake, "click", target)
        fake.click.assert_not_called()

    def test_click_kinds(self):
        fake = gui()
        self.run_mouse(fake, "double", "400,300")
        fake.click.assert_called_with(button="left", clicks=2)
        self.run_mouse(fake, "right", "400,300")
        fake.click.assert_called_with(button="right", clicks=1)

    def test_drag_uses_real_input_events_and_always_releases(self):
        fake = gui()
        fake.failSafeCheck.side_effect = [None, None, RuntimeError("fail-safe")]
        with patch("jarvis.tools.mouse._send") as send, patch("time.sleep"), self.assertRaises(RuntimeError):
            self.run_mouse(fake, "drag", "100,100", "300,300")
        flags = [call.args[0] for call in send.call_args_list]
        self.assertEqual(flags[0], mouse.MOUSEEVENT_MOVE)
        self.assertEqual(flags[1], mouse.MOUSEEVENT_LEFTDOWN)
        self.assertEqual(flags[-1], mouse.MOUSEEVENT_LEFTUP)  # released although the run was aborted
        self.assertEqual(flags.count(mouse.MOUSEEVENT_LEFTDOWN), 1)

    def test_a_drag_travels_in_small_steps_and_ends_at_the_target(self):
        with (patch("jarvis.tools.mouse._send") as send, patch("time.sleep"), patch("pyautogui.moveTo"),
              patch("pyautogui.failSafeCheck"), patch("pyautogui.size", return_value=(800, 600))):
            mouse.drag_path([(100, 100), (160, 100), (160, 220)])
        moves = [call.args[1:3] for call in send.call_args_list
                 if call.args[0] == mouse.MOUSEEVENT_MOVE][1:]  # the first move places the pointer
        self.assertGreater(len(moves), 15)
        self.assertEqual(moves[9], (160, 100))  # the corner is reached on the way
        self.assertEqual(moves[-1], (160, 220))
        steps = [abs(b[0] - a[0]) + abs(b[1] - a[1]) for a, b in zip(moves, moves[1:], strict=False)]
        self.assertLessEqual(max(steps), mouse.DRAG_STEP_PIXELS)

    def test_unknown_targets_and_actions_are_refused(self):
        fake = gui()
        for args in (("click", "the moon"), ("teleport", "center"), ("drag", "center", "")):
            with self.subTest(args), self.assertRaises(ValueError):
                self.run_mouse(fake, *args)


class DrawingTests(unittest.TestCase):
    def test_a_draw_command_may_name_several_shapes(self):
        for text, shapes in (("draw a square and a triangle", "a square and a triangle"),
                             ("draw a line, a cross and a square", "a line, a cross and a square")):
            with self.subTest(text):
                call = match_front_command(text, 3)
                self.assertEqual((call.arguments["action"], call.arguments["text"]), ("draw", shapes))
        self.assertIsNone(match_front_command("draw a dragon", 3))

    def test_shape_names_ignore_articles_and_separators(self):
        from jarvis.tools.desktop import shape_names
        self.assertEqual(shape_names("a square and a triangle"), ["square", "triangle"])
        self.assertEqual(shape_names("line, cross"), ["line", "cross"])

    def test_unknown_or_too_many_shapes_are_refused(self):
        from jarvis.tools.desktop import draw_shape
        for text in ("dragon", "square and dragon", "line, line, line, line, line", ""):
            with self.subTest(text), patch("pywinauto.Desktop"), self.assertRaises(ValueError):
                draw_shape(1, text)


class FakeRect:
    left, top, right, bottom = 0, 0, 1000, 800

    def width(self):
        return self.right - self.left

    def height(self):
        return self.bottom - self.top


class CanvasTests(unittest.TestCase):
    """The canvas is found as the big white patch below the toolbar, so strokes start where they can land."""

    @staticmethod
    def screen(canvas=None):
        from PIL import Image, ImageDraw
        image = Image.new("RGB", (1000, 800), (30, 36, 50))  # a dark window
        if canvas:
            ImageDraw.Draw(image).rectangle(canvas, fill=(255, 255, 255))

        def grab(bbox=None):
            return image.crop(bbox) if bbox else image
        return grab

    def test_the_white_canvas_is_found_inside_the_window(self):
        from jarvis.tools.desktop import canvas_area
        with patch("PIL.ImageGrab.grab", self.screen((300, 300, 700, 650))):
            self.assertEqual(canvas_area(FakeRect()), (300, 300, 701, 651))

    def test_a_window_with_no_white_canvas_gives_none(self):
        from jarvis.tools.desktop import canvas_area
        for canvas in (None, (400, 400, 430, 430)):  # nothing at all, or a patch too small to draw on
            with self.subTest(canvas), patch("PIL.ImageGrab.grab", self.screen(canvas)):
                self.assertIsNone(canvas_area(FakeRect()))

    def test_the_white_swatch_in_the_toolbar_is_not_the_canvas(self):
        from jarvis.tools.desktop import canvas_area
        with patch("PIL.ImageGrab.grab", self.screen((150, 60, 260, 150))):  # above the canvas region
            self.assertIsNone(canvas_area(FakeRect()))

    def test_drawing_without_a_canvas_or_without_ink_is_refused(self):
        from jarvis.tools import desktop
        with patch("pywinauto.Desktop") as windows, patch.object(desktop, "canvas_area", return_value=None):
            windows.return_value.window.return_value.rectangle.return_value = FakeRect()
            with self.assertRaisesRegex(ValueError, "No white drawing canvas"):
                desktop.draw_shape(1, "square")
        canvas = patch.object(desktop, "canvas_area", return_value=(0, 0, 400, 400))
        with (patch("pywinauto.Desktop") as windows, canvas,
              patch.object(desktop, "_ink", return_value=0), patch("pyautogui.moveTo"),
              patch("pyautogui.failSafeCheck"),
              patch("pyautogui.size", return_value=(800, 600)), patch("jarvis.tools.mouse._send") as sent,
              patch("time.sleep")):
            windows.return_value.window.return_value.rectangle.return_value = FakeRect()
            with self.assertRaisesRegex(ValueError, "Nothing was drawn"):
                desktop.draw_shape(1, "square")
            self.assertEqual(sent.call_args_list[-1].args[0], mouse.MOUSEEVENT_LEFTUP)  # let go though nothing appeared


class OverlayTests(unittest.TestCase):
    """Jarvis's own click ripple briefly holds the foreground; it must never be taken for the window to act on."""

    def test_the_ripple_is_waited_out_when_looking_for_the_active_window(self):
        from jarvis.tools import desktop
        titles = iter(["tk", "Jarvis click ripple", "Word (Product Activation Failed)"])
        with patch.object(desktop, "_windows"), patch("ctypes.windll") as windll, \
                patch.object(desktop, "_window_title", side_effect=lambda handle: next(titles)), patch("time.sleep"):
            windll.user32.GetForegroundWindow.return_value = 7
            self.assertEqual(desktop.active_window()["title"], "Word (Product Activation Failed)")

    def test_a_ripple_that_never_goes_away_is_reported_after_the_wait(self):
        from jarvis.tools import desktop
        with patch.object(desktop, "_windows"), patch("ctypes.windll") as windll, \
                patch.object(desktop, "_window_title", return_value="tk"), patch("time.sleep"), \
                patch.object(desktop, "OVERLAY_WAIT_SECONDS", 0):
            windll.user32.GetForegroundWindow.return_value = 7
            self.assertEqual(desktop.active_window()["title"], "tk")

    def test_the_ripple_window_has_a_title_that_the_filter_knows(self):
        import inspect

        from jarvis.tools import desktop, ripple
        self.assertIn("Jarvis click ripple", inspect.getsource(ripple))
        self.assertIn("Jarvis click ripple", desktop.OVERLAY_TITLES)


class PointerTests(unittest.TestCase):
    def test_a_control_action_glides_the_pointer_to_the_centre_of_the_control(self):
        from jarvis.tools.control_session import ControlSession
        seen = []
        session = ControlSession()
        session.pointer = lambda x, y: seen.append((x, y))
        rect = SimpleNamespace(left=100, right=300, top=40, bottom=80, width=lambda: 200, height=lambda: 40)
        session._show_pointer(SimpleNamespace(wrapper=SimpleNamespace(rectangle=lambda: rect)))
        self.assertEqual(seen, [(200, 60)])

    def test_the_pointer_is_off_by_default_and_never_breaks_an_action(self):
        from jarvis.tools.control_session import ControlSession
        session = ControlSession()
        session._show_pointer(SimpleNamespace(wrapper=None))  # no pointer set: nothing happens
        session.pointer = lambda x, y: None
        session._show_pointer(SimpleNamespace(wrapper=None))  # a control with no rectangle is ignored

    def test_the_ripple_runs_as_a_separate_process(self):
        with patch("subprocess.Popen") as popen:
            pointer.show_ripple(10, 20)
        self.assertEqual(popen.call_args.args[0][-3:], ["jarvis.tools.ripple", "10", "20"])


if __name__ == "__main__":
    unittest.main()
