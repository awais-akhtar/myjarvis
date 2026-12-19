"""Spoken control of screens, sound, theme, radios, players and power, with no model."""
import unittest
from unittest.mock import MagicMock, patch

from jarvis.agent.commands import app_target, match_command, match_window_command
from jarvis.tools import machine, popups, screens

PHRASES = {
    "pause": ("media_key", {"key": "playpause"}),
    "play the video": ("media_key", {"key": "playpause"}),
    "pause the music": ("media_key", {"key": "playpause"}),
    "next song": ("media_key", {"key": "nexttrack"}),
    "previous track": ("media_key", {"key": "prevtrack"}),
    "stop the music": ("media_key", {"key": "stop"}),
    "mute": ("sound", {"action": "mute"}),
    "unmute the volume": ("sound", {"action": "unmute"}),
    "what is the volume": ("sound", {"action": "get"}),
    "set volume to 30 percent": ("volume", {"level": 30}),
    "set the volume to 50": ("volume", {"level": 50}),
    "max volume": ("volume", {"level": 100}),
    "half volume": ("volume", {"level": 50}),
    "what is the brightness": ("brightness", {"action": "get"}),
    "max brightness": ("brightness", {"action": "set", "level": 100}),
    "turn on dark mode": ("theme", {"mode": "dark"}),
    "turn off dark mode": ("theme", {"mode": "light"}),
    "switch to light mode": ("theme", {"mode": "light"}),
    "turn off bluetooth": ("radio", {"name": "bluetooth", "state": "off"}),
    "turn wi-fi on": ("radio", {"name": "wifi", "state": "on"}),
    "is bluetooth on": ("radio", {"name": "bluetooth", "state": ""}),
    "how many screens do I have": ("screens", {}),
    "extend my display": ("display_mode", {"mode": "extend"}),
    "duplicate my screen": ("display_mode", {"mode": "duplicate"}),
    "take a screenshot of all screens": ("save_screenshot", {}),
    "sleep the computer": ("power", {"action": "sleep"}),
    "shut down the computer": ("power", {"action": "shut down"}),
    "restart my laptop": ("power", {"action": "restart"}),
    "cancel shutdown": ("power", {"action": "cancel"}),
    "put Notepad and Paint side by side": ("arrange_apps", {"first": "Notepad", "second": "Paint"}),
    "show history": ("press_key", None),
}


class PhraseTests(unittest.TestCase):
    def test_everyday_phrases_reach_the_right_tool(self):
        for phrase, (tool, arguments) in PHRASES.items():
            with self.subTest(phrase=phrase):
                call = match_window_command(phrase, 7) or match_command(phrase)
                self.assertIsNotNone(call)
                self.assertEqual(call.name, tool)
                if arguments is not None:
                    self.assertEqual(call.arguments, arguments)

    def test_words_that_only_look_like_commands_are_left_alone(self):
        for phrase in ("stop", "turn off the lights in the story", "restart"):
            with self.subTest(phrase=phrase):
                self.assertIsNone(match_command(phrase))

    def test_a_named_window_can_be_sent_to_another_screen(self):
        name, command, _ = app_target("move Notepad to the second monitor")
        self.assertEqual((name, command), ("Notepad", "move it to the second screen"))
        call = match_window_command(command, 7)
        self.assertEqual((call.name, call.arguments), ("move_window_to_screen", {"handle": 7, "screen": "second"}))

    def test_browser_tabs_are_chosen_by_number(self):
        self.assertEqual(match_window_command("go to tab 3", 7).arguments, {"handle": 7, "key": "ctrl+3"})
        self.assertEqual(match_window_command("switch to the last tab", 7).arguments, {"handle": 7, "key": "ctrl+9"})


class ScreenTests(unittest.TestCase):
    TWO = [{"primary": True}, {"primary": False}]

    def test_the_destination_picks_a_monitor(self):
        self.assertEqual(screens.pick(self.TWO, 0, "other"), 1)
        self.assertEqual(screens.pick(self.TWO, 1, "next"), 0)
        self.assertEqual(screens.pick(self.TWO, 1, "main"), 0)
        self.assertEqual(screens.pick(self.TWO, 0, "right"), 1)
        self.assertEqual(screens.pick(self.TWO, 0, "left"), 0)

    def test_one_screen_or_a_missing_one_is_reported(self):
        with self.assertRaisesRegex(ValueError, "Only one screen"):
            screens.pick(self.TWO[:1], 0, "other")
        with self.assertRaisesRegex(ValueError, "no third screen"):
            screens.pick(self.TWO, 0, "third")

    def test_two_apps_need_one_open_window_each(self):
        windows = [{"title": "Untitled - Notepad", "handle": 1}]
        with patch("jarvis.tools.desktop.list_windows", return_value=windows), \
                self.assertRaisesRegex(ValueError, "Paint"):
            screens.arrange_apps("Notepad", "Paint")


class MachineTests(unittest.TestCase):
    def test_muting_twice_stays_muted(self):
        endpoint = MagicMock()
        endpoint.GetMasterVolumeLevelScalar.return_value = 0.4
        endpoint.GetMute.return_value = 1
        with patch.object(machine, "_endpoint", return_value=endpoint):
            self.assertTrue(machine.sound("mute")["verified"])
            self.assertEqual(machine.sound("mute")["say"], "Volume is 40 percent, muted.")

    def test_a_radio_reports_what_windows_says_afterwards(self):
        with patch.object(machine, "_powershell", return_value="On") as run:
            self.assertFalse(machine.radio("bluetooth", "off")["verified"])
        self.assertEqual(run.call_args.args[1], "Bluetooth Off")

    def test_a_shutdown_waits_a_minute_and_can_be_cancelled(self):
        with patch.object(machine.subprocess, "run", return_value=MagicMock(returncode=0)) as run:
            self.assertIn("cancel shutdown", machine.power("shut down")["say"])
            machine.power("cancel")
        self.assertEqual(run.call_args_list[0].args[0], ["shutdown.exe", "/s", "/t", "60"])
        self.assertEqual(run.call_args_list[1].args[0], ["shutdown.exe", "/a"])

    def test_unknown_values_are_refused(self):
        for call in (lambda: machine.theme("blue"), lambda: machine.radio("gps"), lambda: machine.power("hibernate"),
                     lambda: machine.display_mode("triple"), lambda: machine.sound("toggle")):
            with self.assertRaises(ValueError):
                call()


if __name__ == "__main__":
    unittest.main()


class PopupTests(unittest.TestCase):
    """Screens an app puts up: read them, decline them, and never agree on the user's behalf."""

    def test_the_most_private_button_is_chosen(self):
        self.assertEqual(popups.safe_button(["Accept all", "Reject all", "Close"]), "Reject all")
        self.assertEqual(popups.safe_button(["Allow", "Don\u2019t allow"]), "Don\u2019t allow")
        self.assertEqual(popups.safe_button(["Yes", "Not now"]), "Not now")

    def test_agreeing_saving_and_signing_in_are_never_pressed(self):
        for buttons in (["Accept", "I agree"], ["Sign in"], ["Save", "Don't save"], ["OK"], ["Activate", "Buy"]):
            with self.subTest(buttons=buttons):
                self.assertIsNone(popups.safe_button(buttons))

    def test_the_description_leaves_consent_to_the_user(self):
        said = popups.describe("Your privacy", ["We use data."], ["Accept", "Decline"])
        self.assertIn("We use data.", said)
        self.assertIn("your choice", said)
        self.assertIn("close the popup", said)

    def test_a_screen_with_no_way_to_decline_is_left_for_the_user(self):
        popup = MagicMock()
        popup.window_text.return_value = "Licence"
        with patch.object(popups, "_find", return_value=(1, popup)), patch.object(popups, "_locate", return_value=1), \
                patch.object(popups, "_contents", return_value=([], ["I accept"])), \
                self.assertRaisesRegex(ValueError, "yourself"):
            popups.close_popup(1)

    def test_spoken_popup_commands(self):
        for phrase, tool in (("what's on this popup", "read_popup"), ("read the dialog", "read_popup"),
                             ("what does the message box say", "read_popup"), ("close the popup", "close_popup"),
                             ("skip the welcome screen", "close_popup"), ("not now", "close_popup")):
            with self.subTest(phrase=phrase):
                self.assertIsNone(app_target(phrase))
                self.assertEqual(match_window_command(phrase, 7).name, tool)
