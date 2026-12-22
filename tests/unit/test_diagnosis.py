"""The repair engine on a made-up playbook: ranking, checking after every change, and stopping when told."""
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from jarvis.agent.diagnosis import MAX_FIXES, Cause, Declined, Fix, Playbook, Probe, Verdict, classify, doing, run
from jarvis.agent.loop import Agent
from jarvis.agent.stop import Stop
from jarvis.storage.store import Store
from jarvis.tools.base import Tool


class Machine:
    """A made-up machine: a thing that is broken, and the fixes that set it right."""

    def __init__(self, broken=True, works_after=("fix_b",)):
        self.broken, self.works_after, self.calls = broken, set(works_after), []

    def tool(self, name):
        def call(**args):
            self.calls.append(name)
            if name in self.works_after:
                self.broken = False
            return {"say": f"{name} done", "verified": True}
        return Tool("", call, {}, (), False)

    def look(self):
        return {"say": "looked", "verified": True, "broken": self.broken}


def build(machine, approve=None, causes=None, fixes=None, verify=None):
    folder = tempfile.TemporaryDirectory()
    tools = {"look": Tool("", machine.look, {}), **{n: machine.tool(n) for n in ("fix_a", "fix_b", "fix_c", "fix_d",
                                                                                 "fix_e", "fix_f")}}
    agent = Agent(Mock(), tools, Store(Path(folder.name)), Stop(), approve or Mock(return_value=True))
    playbook = Playbook(
        key="demo", title="Demo", triggers=(re.compile(r"demo (?P<subject>\w+)"),),
        probes=(Probe("look", "look"),),
        causes=causes or (Cause("a", "cause a", lambda case: 5.0), Cause("b", "cause b", lambda case: 3.0)),
        fixes=fixes or (Fix("fix_a", "a", "did a", doing("fix_a")), Fix("fix_b", "b", "did b", doing("fix_b"))),
        verify=verify or (lambda case: Verdict(not machine.look()["broken"], "ok" if not machine.broken else "broken")),
        advice={"a": "call the shop"})
    return agent, playbook, folder


class EngineTests(unittest.TestCase):
    def setUp(self):
        settle = patch("jarvis.agent.diagnosis.SETTLE_SCALE", 0)
        settle.start()
        self.addCleanup(settle.stop)

    def go(self, machine, **kw):
        agent, playbook, folder = build(machine, **kw)
        self.addCleanup(folder.cleanup)
        self.lines = []
        return agent, playbook, run(agent, playbook, "thing", "demo thing", self.lines.append)

    def test_a_working_machine_is_not_reported_as_fixed_and_nothing_is_changed(self):
        machine = Machine(broken=False)
        _, _, result = self.go(machine)
        self.assertFalse(result.fixed)
        self.assertIn("could not reproduce", result.report)
        self.assertEqual(machine.calls, [])

    def test_the_first_check_reuses_what_the_probes_read_and_later_checks_read_again(self):
        reads = []
        machine = Machine(works_after=("fix_a",))
        machine.look = lambda: reads.append(1) or {"say": "looked", "verified": True, "broken": machine.broken}
        agent, playbook, folder = build(machine, verify=lambda case: (case.read(playbook.probes[0]),
                                                                      Verdict(not machine.broken, "x"))[1])
        self.addCleanup(folder.cleanup)
        agent.tools["look"] = Tool("", machine.look, {})
        run(agent, playbook, "thing", "demo thing", lambda line: None)
        self.assertEqual(len(reads), 2)  # once before any change, once to measure the change

    def test_the_likelier_cause_is_tried_first_and_the_report_says_what_was_measured(self):
        machine = Machine(works_after=("fix_a",))
        _, _, result = self.go(machine)
        self.assertTrue(result.fixed)
        self.assertEqual(machine.calls, ["fix_a"])
        self.assertIn("Possible cause: cause a. Also possible: cause b.", result.report)  # 5 against 3 is no landslide

    def test_a_cause_far_ahead_of_the_rest_is_called_likely(self):
        causes = (Cause("a", "cause a", lambda case: 5.0), Cause("b", "cause b", lambda case: 1.0))
        _, _, result = self.go(Machine(works_after=("fix_a",)), causes=causes)
        self.assertIn("Likely cause: cause a", result.report)

    def test_a_fix_that_does_not_help_moves_on_to_the_next_cause(self):
        machine = Machine(works_after=("fix_b",))
        agent, _, result = self.go(machine)
        self.assertTrue(result.fixed)
        self.assertEqual(machine.calls, ["fix_a", "fix_b"])
        self.assertEqual([row[4:] for row in agent.store.repair_history()][::-1], [("fix_a", 0), ("fix_b", 1)])

    def test_when_nothing_works_the_report_says_it_is_not_fixed_and_what_to_do(self):
        _, _, result = self.go(Machine(works_after=()))
        self.assertFalse(result.fixed)
        self.assertIn("still not fixed", result.report)
        self.assertIn("call the shop", result.report)

    def test_the_same_fix_is_never_tried_twice_and_the_number_of_tries_is_capped(self):
        machine = Machine(works_after=())
        causes = tuple(Cause(key, key, lambda case: 5.0) for key in "abcdef")
        fixes = tuple(Fix(f"fix_{key}", key, key, doing(f"fix_{key}")) for key in "abcdef") + (
            Fix("fix_a", "b", "again", doing("fix_a")),)
        self.go(machine, causes=causes, fixes=fixes)
        self.assertEqual(len(machine.calls), MAX_FIXES)
        self.assertEqual(len(set(machine.calls)), MAX_FIXES)

    def test_a_declined_step_stops_everything_and_nothing_further_changes(self):
        machine = Machine(works_after=("fix_b",))
        approve = Mock(return_value=False)
        agent, playbook, folder = build(machine, approve=approve)
        self.addCleanup(folder.cleanup)
        agent.tools["fix_a"] = Tool("", machine.tool("fix_a").function, {}, (), True)
        result = run(agent, playbook, "thing", "demo thing", lambda line: None)
        self.assertFalse(result.fixed)
        self.assertIn("declined", result.report)
        self.assertEqual(machine.calls, [])

    def test_stop_ends_the_repair_even_between_the_probe_and_the_fix(self):
        machine = Machine()
        agent, playbook, folder = build(machine)
        self.addCleanup(folder.cleanup)
        agent.stop.event.set()
        with self.assertRaises(InterruptedError):
            run(agent, playbook, "thing", "demo thing", lambda line: None)
        self.assertEqual(machine.calls, [])

    def test_a_check_that_cannot_measure_is_reported_as_unmeasured_not_fixed(self):
        machine = Machine(works_after=("fix_a",))
        verdicts = iter([Verdict(False, "broken"), Verdict(None, "cannot tell")])
        _, _, result = self.go(machine, verify=lambda case: next(verdicts))
        self.assertFalse(result.fixed)
        self.assertIn("cannot measure", result.report)

    def test_a_fix_that_could_not_be_done_says_nothing_about_whether_it_works(self):
        machine = Machine(works_after=("fix_b",))
        fixes = (Fix("fix_a", "a", "did a", lambda case: ""), Fix("fix_b", "b", "did b", doing("fix_b")))
        agent, _, result = self.go(machine, fixes=fixes)
        self.assertTrue(result.fixed)
        self.assertEqual([row[4] for row in agent.store.repair_history()], ["fix_b"])

    def test_a_cause_with_no_support_is_ruled_out_and_never_tried(self):
        machine = Machine(works_after=("fix_b",))
        causes = (Cause("a", "cause a", lambda case: 0.0), Cause("b", "cause b", lambda case: 2.0))
        _, _, result = self.go(machine, causes=causes)
        self.assertTrue(result.fixed)
        self.assertEqual(machine.calls, ["fix_b"])

    def test_what_worked_before_on_this_machine_lifts_a_cause(self):
        machine = Machine(works_after=("fix_b",))
        causes = (Cause("a", "a", lambda c: 3.0), Cause("b", "b", lambda c: 2.5))
        agent, playbook, folder = build(machine, causes=causes)
        self.addCleanup(folder.cleanup)
        for _ in range(4):
            agent.store.record_repair("demo", "x", "b", "fix_b", True)
            agent.store.record_repair("demo", "x", "a", "fix_a", False)
        run(agent, playbook, "thing", "demo thing", lambda line: None)
        self.assertEqual(machine.calls, ["fix_b"])

    def test_a_refusal_raised_inside_a_fix_is_handled_the_same_way(self):
        def refuse(case):
            raise Declined("no")
        machine = Machine()
        _, _, result = self.go(machine, fixes=(Fix("fix_a", "a", "did a", refuse),))
        self.assertIn("declined", result.report)


class StoreTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name))

    def test_a_fix_has_no_rate_until_it_has_been_tried_twice_and_then_the_rate_is_smoothed(self):
        self.store.record_repair("network", "", "dns", "flush_dns", True)
        self.assertIsNone(self.store.repair_rate("network", "flush_dns"))
        self.store.record_repair("network", "", "dns", "flush_dns", True)
        self.assertAlmostEqual(self.store.repair_rate("network", "flush_dns"), 3 / 4)

    def test_subject_history_and_interval_ignore_expired_trials_without_another_write(self):
        from jarvis.agent.problem import repair_confidence
        for _ in range(2):
            self.store.record_repair("app_load", "Paint", "hung", "restart_app", True)
        self.assertIsNone(self.store.repair_rate("app_load", "restart_app", "Word"))
        self.assertIn("2/2 times (95% interval 34% to 100%)", repair_confidence(self.store))
        with self.store.session() as db:
            db.execute("UPDATE repairs SET created = '2000-01-01'")
        self.assertEqual(self.store.repair_history(), [])
        self.assertEqual(self.store.repair_samples(), [])

    def test_history_is_newest_first_and_can_be_narrowed_by_playbook_and_subject(self):
        self.store.record_repair("network", "Steam", "app_side", "restart_app", False)
        self.store.record_repair("slow_pc", "", "cpu_hog", "close_cpu_hog", True)
        self.assertEqual([row[1] for row in self.store.repair_history()], ["slow_pc", "network"])
        self.assertEqual([row[2] for row in self.store.repair_history(subject="STEAM")], ["steam"])
        self.assertEqual(len(self.store.repair_history(playbook="slow_pc", limit=1)), 1)

    def test_repairs_older_than_the_retention_period_are_removed_when_a_new_one_is_recorded(self):
        self.store.record_repair("network", "", "dns", "flush_dns", True)
        with self.store.session() as db:
            db.execute("UPDATE repairs SET created = datetime('now', '-400 days')")
        self.store.record_repair("network", "", "dns", "flush_dns", False)
        self.assertEqual(len(self.store.repair_history()), 1)


class ClassifyTests(unittest.TestCase):
    def test_the_subject_comes_from_the_wording_and_the_fix_word_is_ignored(self):
        playbook = Playbook("demo", "Demo", (re.compile(r"^(?P<subject>\w+) is slow"),), (), (), (), lambda c: None)
        self.assertEqual(classify([playbook], "Fix  Steam is slow."), (playbook, "Steam"))
        self.assertIsNone(classify([playbook], "something else"))


if __name__ == "__main__":
    unittest.main()
