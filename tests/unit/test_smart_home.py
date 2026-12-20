import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from jarvis.agent.home_commands import match_home
from jarvis.tools.smart_home import HomeAssistant

STATES = [
    {"entity_id": "light.living", "state": "off", "attributes": {"friendly_name": "Living Room Light"}},
    {"entity_id": "light.bed", "state": "on", "attributes": {"friendly_name": "Bedroom Light"}},
    {"entity_id": "light.bed2", "state": "on", "attributes": {"friendly_name": "Bedroom Lamp Light"}},
    {"entity_id": "climate.main", "state": "heat", "attributes": {"friendly_name": "Thermostat"}},
    {"entity_id": "scene.movie", "state": "x", "attributes": {"friendly_name": "Movie"}},
    {"entity_id": "sensor.t", "state": "1", "attributes": {"friendly_name": "Sensor"}},
]


class HomeAssistantTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.write({"url": "http://192.168.1.5:8123", "allow": ["state_of"]})
        self.http = MagicMock()
        self.http.request.return_value.json.return_value = STATES
        self.env = patch.dict(os.environ, {"JARVIS_HA_TOKEN": "secret"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.ha = HomeAssistant(self.dir.name, http=self.http)

    def write(self, config):
        Path(self.dir.name, "home_assistant.json").write_text(json.dumps(config), encoding="utf-8")

    def test_not_configured(self):
        with (tempfile.TemporaryDirectory() as empty, patch.dict(os.environ, {"JARVIS_HA_TOKEN": ""}),
              self.assertRaisesRegex(ValueError, "JARVIS_HA_TOKEN")):
            HomeAssistant(empty).list_devices()

    def test_public_http_refused(self):
        self.write({"url": "http://example.com"})
        with self.assertRaisesRegex(ValueError, "https"):
            self.ha.list_devices()

    def test_list_excludes_other_domains(self):
        self.assertEqual(self.ha.list_devices()["count"], 5)

    def test_turn_calls_service_with_bearer(self):
        self.ha.turn("living room light", "on")
        method, url = self.http.request.call_args.args
        self.assertEqual((method, url), ("POST", "http://192.168.1.5:8123/api/services/light/turn_on"))
        self.assertEqual(self.http.request.call_args.kwargs["headers"]["Authorization"], "Bearer secret")

    def test_ambiguous_never_guesses(self):
        with self.assertRaisesRegex(ValueError, "Several devices match"):
            self.ha.turn("bedroom", "off")
        self.assertEqual(self.http.request.call_count, 1)  # only the state listing

    def test_brightness_temperature_scene_state(self):
        self.ha.set_brightness("living room", 40)
        self.assertEqual(self.http.request.call_args.kwargs["json"]["brightness_pct"], 40)
        self.ha.set_temperature("thermostat", 22)
        self.assertEqual(self.http.request.call_args.kwargs["json"]["temperature"], 22)
        self.ha.activate_scene("movie scene")
        self.assertIn("scene/turn_on", self.http.request.call_args.args[1])
        self.assertIn("off", self.ha.state_of("living room light")["say"])

    def test_approval_allowlist(self):
        self.assertFalse(self.ha.needs_approval("state_of"))
        self.assertTrue(self.ha.needs_approval("turn"))


class HomeCommandTests(unittest.TestCase):
    def test_phrases(self):
        self.assertEqual(match_home("turn on the living room light").arguments,
                         {"entity_query": "living room light", "state": "on"})
        self.assertEqual(match_home("turn off the fan").arguments["state"], "off")
        self.assertEqual(match_home("set bedroom light to 40 percent").arguments,
                         {"entity_query": "bedroom light", "percent": 40})
        self.assertEqual(match_home("is the garage door open?").name, "home_state")
        self.assertEqual(match_home("set the thermostat to 22").arguments,
                         {"entity_query": "thermostat", "degrees": 22})
        self.assertEqual(match_home("activate movie scene").arguments, {"name": "movie"})
        self.assertEqual(match_home("list my smart home devices").name, "home_list")
        self.assertIsNone(match_home("hello there"))


if __name__ == "__main__":
    unittest.main()
