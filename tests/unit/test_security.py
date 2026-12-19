"""Tests for network, process and redaction policies."""
import sys
import unittest
from pathlib import Path

from jarvis.security.egress import EgressError, EgressPolicy
from jarvis.security.process import ProcessPolicy, run_process
from jarvis.security.redaction import redact_payload, redact_text
from jarvis.tools.browser import BrowserPolicy


class SecurityTests(unittest.TestCase):
    def test_browser_blocks_unapproved_external_url(self):
        with self.assertRaises((EgressError, RuntimeError, PermissionError)):
            BrowserPolicy().authorize("https://example.com", approved=False)

    def test_egress_rejects_credentials_in_url(self):
        with self.assertRaises(EgressError):
            EgressPolicy().authorize("https://user:pass@example.com", approved=True)

    def test_process_policy_runs_inside_workspace(self):
        root = Path.cwd()
        result = run_process([sys.executable, "--version"], cwd=root,
                             policy=ProcessPolicy(allowed_cwd_roots=(root,)))
        self.assertEqual(result.returncode, 0)

    def test_process_policy_rejects_outside_cwd(self):
        with self.assertRaises(ValueError):
            run_process([sys.executable, "--version"], cwd=Path.cwd().anchor,
                        policy=ProcessPolicy(allowed_cwd_roots=(Path.cwd(),)))

    def test_redaction_hides_secrets(self):
        self.assertNotIn("hunter2", redact_text("password=hunter2"))
        self.assertEqual(redact_payload({"api_key": "x", "count": 2})["api_key"], "<redacted>")
