"""Which local model Jarvis uses when the user has not chosen one."""
import io
import json
import os
import unittest
from unittest.mock import patch

from jarvis import config


def tags(*names):
    return io.BytesIO(json.dumps({"models": [{"name": name} for name in names]}).encode())


class DefaultProviderTests(unittest.TestCase):
    def test_phi4_mini_in_ollama_is_preferred(self):
        with patch("urllib.request.urlopen", side_effect=lambda *a, **k: tags("qwen2.5-coder:3b", "phi4-mini:latest")):
            self.assertTrue(config.ollama_has("phi4-mini"))
            self.assertEqual(config.default_provider(), "ollama")

    def test_other_models_or_no_server_fall_back_to_the_bundled_local_model(self):
        for opened in ({"side_effect": lambda *a, **k: tags("qwen2.5-coder:3b")}, {"side_effect": OSError("refused")}):
            with self.subTest(opened), patch("urllib.request.urlopen", **opened), \
                 patch.object(config, "vision_assets_available", return_value=True):
                self.assertEqual(config.default_provider(), "qwen")

    def test_an_explicit_choice_always_wins(self):
        with patch.dict(os.environ, {"JARVIS_PROVIDER": "llama"}), \
             patch("urllib.request.urlopen", side_effect=lambda *a, **k: tags("phi4-mini:latest")):
            self.assertEqual(config.Settings.load().provider, "llama")


if __name__ == "__main__":
    unittest.main()
