"""Exercise device recovery against simulated observations without changing Windows."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from jarvis.agent.loop import Agent
from jarvis.agent.stop import Stop
from jarvis.storage.store import Store
from jarvis.tools.base import Tool
from jarvis.tools.browser_health import PageState, has_content, root_address


class RepairTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.sound = Mock()
        self.radio = Mock()
        self.volume = Mock(return_value={"verified": True})
        self.key = Mock(return_value={"verified": True})
        self.approve = Mock(return_value=False)
        tools = {
            "sound": Tool("", self.sound, {"action": "string"}, ("action",), lambda a: a["action"] != "get"),
            "volume": Tool("", self.volume, {"level": "integer"}, ("level",), True),
            "media_key": Tool("", self.key, {"key": "string"}, ("key",), True),
            "radio": Tool("", self.radio, {"name": "string", "state": "string"}, ("name",), lambda a: "state" in a),
        }
        self.agent = Agent(Mock(), tools, Store(Path(folder.name)), Stop(), self.approve)

    def test_claimed_success_is_checked_before_using_alternative(self):
        silent = {"verified": True, "muted": False, "volume": 0}
        self.sound.side_effect = [silent, silent, dict(silent, volume=2)]
        self.assertIn("2%", self.agent.run("fix my audio"))
        self.volume.assert_called_once_with(level=20)
        self.key.assert_called_once_with(key="volumeup")
        self.approve.assert_not_called()
        self.assertFalse(self.agent.store.problem()["solved"])

    def test_sensitive_or_non_landing_pages_are_never_automatic_targets(self):
        for value in ("data:text/plain,ok", "https://a@b.com", "example.com/pay", "example.com?token=abc",
                      "example.com:1234", "example.com#hash", "file:///c:/"):
            self.assertEqual(root_address(value), "")
        self.assertFalse(has_content(["503 Service Unavailable"]))
        self.assertFalse(has_content(["Page not found"]))
        self.assertTrue(has_content(["Real page title"]))

    @patch("jarvis.agent.repair.browser_health")
    def test_external_comparison_requires_permission(self, browser):
        browser.observe.return_value = PageState(17, "example.com", "ERR_CONNECTION_REFUSED", False)
        self.assertIn("declined", self.agent.run("My internet is working, but Chrome isn't opening websites. Fix it."))
        browser.compare.assert_not_called()
        self.assertFalse(self.agent.store.problem()["solved"])
        self.assertIn("1 were unconfirmed", self.agent.run("show repair statistics"))

    @patch("jarvis.agent.repair.browser_health")
    def test_changed_browser_target_prevents_shortcut(self, browser):
        browser.observe.side_effect = [PageState(17, "127.0.0.1:5678", "ERR_CONNECTION_RESET", False),
                                       PageState(17, "another.example", "ERR_CONNECTION_RESET", False)]
        self.assertIn("changed", self.agent.run("fix Edge won't load pages"))
        self.approve.assert_not_called()
        self.assertFalse(self.agent.store.problem()["solved"])

    @patch("jarvis.agent.repair.browser_health")
    def test_no_override_of_certificate_warning(self, browser):
        browser.observe.return_value = PageState(17, "example.com", "ERR_CERT_DATE_INVALID", False)
        self.agent.run("fix Chrome won't load websites")
        browser.compare.assert_not_called()
        self.approve.assert_not_called()

    def test_abort_after_refusal(self):
        self.radio.return_value = {"state": "off", "verified": True}
        self.assertIn("declined", self.agent.run("fix Bluetooth is off"))
        self.approve.assert_called_once()
        self.radio.assert_called_once_with(name="bluetooth")

    def test_one_off_radio_check_preserves_open_audio_case(self):
        self.sound.return_value = {"muted": False, "volume": 12, "verified": True}
        self.radio.return_value = {"state": "on", "verified": True}
        self.agent.run("Fix my sound")
        original = self.agent.store.problem()
        self.assertIn("Pairing has not been verified", self.agent.run("Fix my Bluetooth"))
        self.assertEqual(self.agent.store.problem(), original)

    def test_loud_output_requires_approval(self):
        self.sound.return_value = {"muted": True, "volume": 90, "verified": True}
        self.agent.run("fix my sound")
        self.approve.assert_called_once()
        self.sound.assert_called_once_with(action="get")

    def test_never_repeat_failed_actions(self):
        self.sound.return_value = {"muted": False, "volume": 0, "verified": True}
        self.assertIn("still", self.agent.run("fix no sound"))
        self.assertEqual((self.volume.call_count, self.key.call_count), (1, 1))

    def test_stop_after_observation_prevents_change(self):
        def interrupt(action):
            self.agent.stop.event.set()
            return {"verified": True, "muted": False, "volume": 0}

        self.sound.side_effect = interrupt
        with self.assertRaises(InterruptedError):
            self.agent.run("fix my volume")
        self.volume.assert_not_called()

    def test_app_solver_retries_and_confirms_from_independent_observation(self):
        self.agent.solver_fallback = True
        solver = self.agent.solver
        solver._attempt = Mock(return_value="Done")
        solver._evidence = Mock(side_effect=[("", [], [], ""), ("Notepad", ["Notepad"], [], "")])
        solver.diagnose = Mock(return_value="No application appeared")
        result = self.agent.run("help me solve open Notepad")
        self.assertTrue(result.startswith("Done"), result)
        self.assertEqual(solver._attempt.call_count, 2)
        self.assertTrue(self.agent.store.problem()["solved"])

    def test_dark_screen_uses_second_method_if_set_fails(self):
        dim = {"brightness": 55, "verified": True}
        brightness = Mock(side_effect=[dim, {}, dim, {}, dict(dim, brightness=65)])
        self.agent.tools["brightness"] = Tool("", brightness, {"action": "string", "level": "integer"}, (), True)
        self.assertIn("65%", self.agent.run("fix my screen is too dim"))
        self.assertEqual([c.kwargs["action"] for c in brightness.call_args_list], ["get", "set", "get", "up", "get"])
        self.approve.assert_not_called()

    def test_qwen_receives_only_the_evidence_and_can_reject_claimed_success(self):
        model = self.agent.model
        model.settings.provider = "qwen"
        model.choose.return_value = None
        verify = model.vision_runtime.return_value.structured
        verify.side_effect = ['{"done":false,"reason":"Offline"}', '{"done":true,"reason":"Connected"}']
        solver = self.agent.solver
        solver._evidence = Mock(side_effect=[("Device", [], [label], "") for label in ("Offline", "Connected")])
        for expected in (False, True):
            self.assertEqual(solver.check("Show Connected", "I claim success")[0], expected)
            self.assertNotIn("I claim success", str(verify.call_args))

    def test_no_evidence_means_no_success(self):
        solver = self.agent.solver
        solver._evidence = lambda: ("", [], [], "")
        self.assertFalse(solver.check("Fix the display", "Done")[0])
