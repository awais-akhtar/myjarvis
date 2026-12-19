"""Tests for direct inference configuration and command routing."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jarvis.agent.commands import match_command
from jarvis.models.direct import DirectModel, resolve_gguf
from jarvis.models.protocol import format_messages, parse_text_calls


class StubEngine:
    def tokenize(self, value):
        return value.split()

    def create_chat_completion(self, **kwargs):
        self.messages = kwargs["messages"]
        return {"choices": [{"message": {"content": json.dumps(
            {"action": "list_files", "arguments": {}})}}]}


class LocalTests(unittest.TestCase):
    def test_direct_command(self):
        self.assertEqual(match_command("set volume to 30").arguments, {"level": 30})
        self.assertEqual(match_command("open notepad").name, "open_app")
        self.assertIsNone(match_command("Plan the next task"))

    def test_literal_tool_calls_reject_code(self):
        self.assertEqual(parse_text_calls("[list_files()]", {"list_files"}), [("list_files", {})])
        self.assertEqual(parse_text_calls("list_files(path=__import__('os'))", {"list_files"}), [])
        self.assertEqual(
            parse_text_calls('choose_workflow(workflow=make_slide, app=PowerPoint, text="Hi", path="a.pptx")',
                             {"choose_workflow"}),
            [("choose_workflow", {"workflow": "make_slide", "app": "PowerPoint", "text": "Hi", "path": "a.pptx"})])

    def test_direct_tool_request(self):
        model = DirectModel("phi4-mini")
        model.engine = StubEngine()
        reply = model.complete([{"role": "system", "content": "Safety rules"},
                                {"role": "user", "content": "List files"}], [{"name": "list_files"}])
        self.assertEqual(reply.calls[0].name, "list_files")
        self.assertIn("Safety rules", model.engine.messages[0]["content"])

    def test_direct_answer_streams_without_exposing_tool_json(self):
        class StreamingEngine:
            def create_chat_completion(self, **kwargs):
                self.stream = kwargs["stream"]
                for part in ('{"action":"answer","text":"Hel', 'lo"}'):
                    yield {"choices": [{"delta": {"content": part}}]}

        model = DirectModel("phi4-mini")
        model.engine = StreamingEngine()
        updates = []
        model.on_delta = updates.append
        reply = model.complete([{"role": "user", "content": "Greet me"}], [])
        self.assertTrue(model.engine.stream)
        self.assertEqual(reply.text, "Hello")
        self.assertEqual(updates, ["Hel", "Hello"])

    def test_no_tool_prompt_requests_only_an_answer(self):
        prompt = format_messages([{"role": "user", "content": "Hello"}], [])[0]["content"]
        self.assertIn("No tools are available", prompt)
        self.assertNotIn("tool_name", prompt)

    def test_resolve_local_gguf(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "model.gguf"
            path.write_bytes(b"GGUFtest")
            with patch.dict(os.environ, {"JARVIS_GGUF_PATH": str(path)}):
                self.assertEqual(resolve_gguf("phi4-mini"), path.resolve())
