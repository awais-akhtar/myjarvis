import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from jarvis.agent.activity_commands import match_activity
from jarvis.agent.permission_commands import match_permission
from jarvis.agent.permissions import ALLOWED, DENIED, NEEDS_APPROVAL, PermissionPolicy
from jarvis.agent.proactive import Proactive
from jarvis.agent.proactive_commands import match_proactive
from jarvis.models.types import Call
from jarvis.storage.store import Store
from jarvis.tools.activity_log import ActivityLog


class ActivityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name))
        self.now = datetime.now().astimezone()
        self.log = ActivityLog(self.store, lambda: self.now)

    def tearDown(self):
        self.tmp.cleanup()

    def test_summary_and_clear(self):
        for tool, outcome in (("open_app", "completed"), ("open_app", "completed"), ("power", "denied")):
            self.store.audit(tool, outcome)
        with self.store.session() as db:
            db.execute("INSERT INTO audit(created, tool, outcome) VALUES ('2000-01-01 00:00:00','old','failed')")
        out = self.log.activity_summary(1)
        self.assertEqual(out["total"], 3)
        self.assertIn("2 done: open app", out["summary"])
        self.assertEqual(self.log.activity_summary(1, "power")["total"], 1)
        self.assertEqual(self.log.activity_summary(-1)["total"], 4)
        self.assertEqual(self.log.activity_clear()["cleared"], 4)
        self.assertEqual(self.log.activity_summary(1)["total"], 0)

    def test_commands(self):
        self.assertEqual(match_activity("What did you do today?").arguments, {"hours": 0, "match": ""})
        self.assertEqual(match_activity("what did you do in the last hour").arguments["hours"], 1)
        self.assertEqual(match_activity("what did you do with Word").arguments["match"], "Word")
        self.assertEqual(match_activity("clear the activity log").name, "activity_clear")
        self.assertIsNone(match_activity("open word"))


class PermissionTests(unittest.TestCase):
    def test_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            policy = PermissionPolicy(Path(tmp))
            click = Call("x", "control_action", {})
            self.assertEqual(policy.check(click, "Word").kind, ALLOWED)
            policy.permissions("deny_app", "Banking")
            self.assertEqual(policy.check(click, "My Banking - Chrome").kind, DENIED)
            self.assertEqual(policy.check(click, "").kind, ALLOWED)
            policy.permissions("disable", "power controls")
            self.assertEqual(policy.check(Call("x", "power", {}), "").kind, DENIED)
            policy.permissions("tier", "ask-everything")
            self.assertEqual(policy.check(click, "Word").kind, NEEDS_APPROVAL)
            self.assertEqual(PermissionPolicy(Path(tmp)).tier, "ask-everything")  # persisted
            self.assertTrue(policy.loosens({"action": "tier", "value": "normal"}))
            self.assertTrue(policy.loosens({"action": "allow_app", "value": "banking"}))
            self.assertFalse(policy.loosens({"action": "deny_app", "value": "x"}))
            self.assertFalse(policy.loosens({"action": "tier", "value": "ask-everything"}))

    def test_bad_file_and_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "permissions.json").write_text("{nope")
            self.assertEqual(PermissionPolicy(Path(tmp)).tier, "normal")
        self.assertEqual(match_permission("set permissions to ask everything").arguments["value"], "ask-everything")
        self.assertEqual(match_permission("never touch Banking").arguments, {"action": "deny_app", "value": "Banking"})
        self.assertEqual(match_permission("allow Banking again").arguments["action"], "allow_app")
        self.assertEqual(match_permission("disable power controls").arguments["action"], "disable")
        self.assertEqual(match_permission("what are my permissions").arguments["action"], "show")


class ProactiveTests(unittest.TestCase):
    def test_rate_limits(self):
        now, sent = [datetime(2026, 1, 1, 9)], []
        with tempfile.TemporaryDirectory() as tmp:
            tips = Proactive(sent.append, lambda: now[0], Path(tmp),
                             {"battery": lambda: (10, False), "disk": lambda: 3.0}, idle=lambda: 60.0)
            self.assertEqual(tips.tick(), [])  # off by default
            tips.proactive_tips("on")
            self.assertEqual(len(tips.tick()), 2)
            self.assertEqual(tips.tick(), [])  # cooldown
            now[0] += timedelta(hours=3)
            self.assertEqual(len(tips.tick()), 2)
            now[0] += timedelta(hours=3)
            self.assertEqual(tips.tick(), [])  # daily cap of 4 reached
            now[0] += timedelta(days=1)
            self.assertEqual(len(Proactive(sent.append, lambda: now[0], Path(tmp),
                                           {"battery": lambda: (10, True), "disk": lambda: 3.0},
                                           idle=lambda: 60.0).tick()), 1)

    def test_a_tip_waits_for_a_pause_in_typing_and_then_arrives(self):
        sent, quiet = [], [0.5]
        with tempfile.TemporaryDirectory() as tmp:
            tips = Proactive(sent.append, lambda: datetime(2026, 1, 1, 9), Path(tmp),
                             {"battery": lambda: (10, False), "disk": lambda: 300.0}, idle=lambda: quiet[0])
            tips.proactive_tips("on")
            self.assertEqual(tips.tick(), [])  # the person is typing right now
            quiet[0] = 12.0
            self.assertEqual(len(tips.tick()), 1)

    def test_commands(self):
        self.assertEqual(match_proactive("turn on proactive tips").arguments, {"action": "on"})
        self.assertEqual(match_proactive("what proactive tips are on?").arguments, {"action": "status"})


if __name__ == "__main__":
    unittest.main()
