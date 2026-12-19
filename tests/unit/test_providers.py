"""Tests for provider adapters and local inference sizing."""
import unittest
from contextlib import contextmanager
from unittest.mock import patch

from jarvis.config import Settings
from jarvis.models import hardware
from jarvis.models.gateway import Model
from jarvis.models.http import stream_post
from jarvis.models.protocol import answer_prefix


class ProviderTests(unittest.TestCase):
    def test_openai_tool_call(self):
        result = {"choices": [{"message": {"content": None, "tool_calls": [
            {"id": "a", "function": {"name": "list_files", "arguments": "{}"}}]}}]}
        with patch("jarvis.models.providers.openai_compatible.post", return_value=result):
            reply = Model(Settings(provider="compatible")).complete([{"role": "user", "content": "Hi"}], [])
        self.assertEqual(reply.calls[0].name, "list_files")

    def test_anthropic_tool_call(self):
        result = {"content": [{"type": "tool_use", "id": "a", "name": "list_files", "input": {}}]}
        with patch("jarvis.models.providers.anthropic.post", return_value=result):
            reply = Model(Settings(provider="anthropic", api_key="test")).complete(
                [{"role": "system", "content": "Test"}, {"role": "user", "content": "Hi"}], [])
        self.assertEqual(reply.calls[0].id, "a")

    def test_ollama_text_tool_call(self):
        result = {"message": {"content": "list_files(path='.')", "tool_calls": []}}
        tools = [{"name": "list_files", "description": "", "parameters": {}}]
        with patch("jarvis.models.providers.ollama.post", return_value=result):
            reply = Model(Settings(provider="ollama")).complete([{"role": "user", "content": "Hi"}], tools)
        self.assertEqual(reply.calls[0].arguments, {"path": "."})

    def test_cloud_provider_requires_key(self):
        with self.assertRaises(ValueError):
            Model(Settings(provider="openai", model="gpt", base_url="https://example.test"))

    def test_hardware_sizing_is_positive(self):
        self.assertGreaterEqual(hardware.cpu_threads(), 1)
        self.assertIn(hardware.batch_size(), {128, 256})
        self.assertGreaterEqual(hardware.context_tokens(), 1024)

    def test_answer_prefix_never_displays_a_tool_request(self):
        self.assertIsNone(answer_prefix('{"action":"write_file","arguments":{"text":"secret"}}'))
        self.assertEqual(answer_prefix('{"action":"answer","text":"Hello'), "Hello")
        self.assertEqual(answer_prefix('{"action":"answer","text":"Hello \\u263a'), "Hello ☺")

    def test_stream_post_assembles_sse_content(self):
        @contextmanager
        def response(*_args, **_kwargs):
            yield [b'data: {"choices":[{"delta":{"content":"Hel"}}]}\n',
                   b'data: {"choices":[{"delta":{"content":"lo"}}]}\n', b'data: [DONE]\n']

        seen = []
        with patch("jarvis.models.http.urlopen", side_effect=response):
            result = stream_post("http://localhost", {}, {"model": "test"}, seen.append)
        self.assertEqual(seen, ["Hel", "Hello"])
        self.assertEqual(result["choices"][0]["message"]["content"], "Hello")
