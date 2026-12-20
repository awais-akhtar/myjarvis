import json
import sys
import tempfile
import unittest
from pathlib import Path

from jarvis.agent.mcp_commands import match_mcp
from jarvis.tools.mcp_client import McpError, McpHub

FAKE = r'''
import json, sys
for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m:
        continue
    if m["method"] == "initialize":
        r = {"capabilities": {}}
    elif m["method"] == "tools/list":
        r = {"tools": [{"name": "echo", "description": "Echo text"}]}
    else:
        r = {"content": [{"type": "text", "text": "x" * 9000 if m["params"]["arguments"].get("big")
                          else json.dumps(m["params"]["arguments"])}]}
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
'''


class McpHubTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        script = Path(self.dir.name, "fake.py")
        script.write_text(FAKE, encoding="utf-8")
        config = {"servers": {"Fake": {"command": sys.executable, "args": [str(script)]}}, "allow": ["fake.echo"]}
        Path(self.dir.name, "mcp_servers.json").write_text(json.dumps(config), encoding="utf-8")
        self.hub = McpHub(self.dir.name)
        self.addCleanup(self.hub.shutdown)

    def test_list_servers_and_missing_config(self):
        self.assertEqual(self.hub.list_servers()["servers"], ["fake"])
        with tempfile.TemporaryDirectory() as empty:
            self.assertIn("mcp_servers.json", McpHub(empty).list_servers()["say"])

    def test_stdio_round_trip(self):
        self.assertEqual(self.hub.list_tools("fake")["tools"], ["echo"])
        result = self.hub.call("fake", "echo", '{"a": 1}')
        self.assertEqual(json.loads(result["say"]), {"a": 1})
        self.assertTrue(result["untrusted"])

    def test_result_is_capped(self):
        self.assertLess(len(self.hub.call("fake", "echo", '{"big": true}')["say"]), 8100)

    def test_unknown_server_and_bad_json(self):
        with self.assertRaises(McpError):
            self.hub.call("nope", "echo")
        with self.assertRaises(McpError):
            self.hub.call("fake", "echo", "[1]")

    def test_approval_allowlist(self):
        self.assertFalse(self.hub.needs_approval({"server": "fake", "tool": "echo"}))
        self.assertTrue(self.hub.needs_approval({"server": "fake", "tool": "other"}))

    def test_shutdown_stops_process(self):
        self.hub.list_tools("fake")
        process = self.hub._running["fake"]._process
        self.hub.shutdown()
        self.assertIsNotNone(process.poll())


class McpCommandTests(unittest.TestCase):
    def test_phrases(self):
        self.assertEqual(match_mcp("list my plugins").name, "mcp_list_plugins")
        self.assertEqual(match_mcp("what can the notes plugin do?").arguments, {"server": "notes"})
        call = match_mcp('use the notes plugin tool search with {"q": "hi"}')
        self.assertEqual(call.arguments, {"server": "notes", "tool": "search", "arguments": '{"q": "hi"}'})
        self.assertIsNone(match_mcp("open notepad"))


if __name__ == "__main__":
    unittest.main()
