"""How the everyday tools sit inside the agent: private entries, "do that again", undo, and what counts as done."""
import tempfile
import unittest
from pathlib import Path

from jarvis.agent import everyday_tools as groups
from jarvis.agent.loop import LOOKING_TOOLS, UNREPEATABLE_TOOLS, Agent, TaskProgress, unrepeatable
from jarvis.agent.permissions import PermissionPolicy
from jarvis.agent.stop import Stop
from jarvis.models.types import Call
from jarvis.storage.store import Store
from jarvis.tools.base import Tool
from jarvis.tools.skills_calc import CalcSkills
from jarvis.tools.skills_decide import DecideSkills
from jarvis.tools.skills_machine import MachineSkills
from jarvis.tools.skills_text import TextSkills
from jarvis.tools.skills_tracker import TrackerSkills
from jarvis.tools.tool_finder import ToolFinder
from jarvis.tools.undo import UndoLog


def every_name():
    folder = tempfile.mkdtemp()
    names = set(TrackerSkills(folder).tools()) | set(CalcSkills().tools()) | set(DecideSkills().tools())
    names |= set(TextSkills(clipboard=lambda: "", copy=lambda s: None).tools()) | set(MachineSkills().tools())
    return names | set(ToolFinder(dict).tools())


class GroupTests(unittest.TestCase):
    def test_every_everyday_tool_is_in_exactly_one_group(self):
        wanted = every_name()
        listed = [groups.SAVES, groups.LOOKS_UP, groups.ANSWERS, groups.CHOICES,
                  frozenset({"file_preview", "csv_summary", "env_variable"})]
        placed = [name for group in listed for name in group]
        self.assertEqual(sorted(placed), sorted(set(placed)), "a tool is in two groups")
        self.assertEqual(set(placed) - wanted, set(), "a group names a tool that does not exist")
        self.assertEqual(wanted - set(placed), set(), "a tool is in no group")

    def test_nothing_that_saves_is_a_lookup(self):
        self.assertFalse(groups.SAVES & groups.LOOKING)


class RepeatTests(unittest.TestCase):
    def test_do_that_again_never_adds_a_second_entry_or_deletes_another(self):
        for name in ("note_add", "medication_log", "contact_add", "remove_entry", "lend_return", "checklist_check",
                     "plant_water", "secret_santa"):
            with self.subTest(name):
                self.assertTrue(unrepeatable(Call("1", name, {})))
                self.assertIn(name, UNREPEATABLE_TOOLS)

    def test_another_glass_of_water_can_still_be_repeated(self):
        for name in ("water_log", "mood_log", "steps_log", "weight_log"):
            self.assertFalse(unrepeatable(Call("1", name, {})), name)

    def test_looking_things_up_does_not_replace_the_last_order(self):
        for name in ("find_tool", "tool_help", "tip_amount", "note_find", "file_preview", "cpu_info"):
            self.assertIn(name, LOOKING_TOOLS)


class UndoTests(unittest.TestCase):
    def test_a_saved_entry_is_not_silently_skipped_past_by_undo(self):
        log = UndoLog()
        for name in ("medication_log", "note_add", "water_log"):
            log.before(name, {"value": "x"})
            log.record(name, {"value": "x"}, {"say": "Saved.", "verified": True})
        self.assertEqual(len(log), 3)
        said = log.undo()["say"]
        self.assertIn("cannot undo", said)
        self.assertIn("say remove", said)


class PermissionTests(unittest.TestCase):
    def policy(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        return PermissionPolicy(Path(temp.name))

    def test_asking_before_every_action_includes_saving_to_the_lists(self):
        policy = self.policy()
        policy.tier = "ask-everything"
        self.assertEqual(policy.check(Call("1", "note_add", {"text": "x"})).kind, "needs_approval")
        self.assertEqual(policy.check(Call("1", "tip_amount", {"bill": "80"})).kind, "allowed")

    def test_the_normal_tier_does_not_ask_before_a_glass_of_water(self):
        self.assertEqual(self.policy().check(Call("1", "water_log", {"value": "250"})).kind, "allowed")


class CompletionTests(unittest.TestCase):
    def test_saving_something_counts_as_the_action_that_was_asked_for(self):
        progress = TaskProgress(["set"], set())
        progress.record_completion(Call("1", "mood_log", {"value": "7"}), {"say": "Saved.", "verified": True})
        self.assertEqual(progress.completed, 1)
        self.assertFalse(progress.unfinished)

    def test_a_save_that_was_not_verified_does_not_count(self):
        progress = TaskProgress(["set"], set())
        progress.record_completion(Call("1", "mood_log", {}), {"say": "Hmm.", "verified": False})
        self.assertTrue(progress.unfinished)

    def test_only_one_asked_for_action_is_ticked_off_per_save(self):
        progress = TaskProgress(["set", "save"], set())
        progress.record_completion(Call("1", "weight_log", {}), {"say": "Saved.", "verified": True})
        self.assertEqual((progress.completed, progress.unfinished), (1, True))


class PrivacyTests(unittest.TestCase):
    def agent(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        say = {"say": "Saved a quick note: dentist on Friday.", "verified": True}
        tools = {"note_add": Tool("Save a note.", lambda text="": say, {"text": "string"}),
                 "calculate": Tool("Calculate.", lambda expression="": {"say": "It is 42.", "verified": True},
                                   {"expression": "string"})}
        agent = Agent(object(), tools, Store(Path(temp.name)), Stop(), lambda *_: True)
        return agent

    def order(self, agent, said, tool, arguments):
        def route(request):
            agent.heard = request
            return agent.execute(Call("1", tool, arguments))["say"]
        agent._route = route
        return agent.run(said)

    def remembered(self, agent, query):
        return [hit.text for hit in agent.store.vectors.search(query, ("turn",), 5, floor=0.0)]

    def test_a_private_entry_is_not_kept_in_memory(self):
        agent = self.agent()
        self.order(agent, "note that my dentist visit is on friday", "note_add", {"text": "dentist on friday"})
        self.assertEqual(self.remembered(agent, "dentist visit friday"), [])
        self.assertTrue(agent.private_turn)

    def test_an_ordinary_answer_is_still_remembered(self):
        agent = self.agent()
        self.order(agent, "what is six times seven please", "calculate", {"expression": "6*7"})
        self.assertTrue(any("six times seven" in text for text in self.remembered(agent, "six times seven")))
        self.assertFalse(agent.private_turn)

    def test_the_flag_is_per_order(self):
        agent = self.agent()
        self.order(agent, "note that my dentist visit is on friday", "note_add", {"text": "x"})
        self.order(agent, "what is six times seven please", "calculate", {"expression": "6*7"})
        self.assertFalse(agent.private_turn)

    def test_a_private_answer_is_not_copied_into_the_interpreters_recent_orders(self):
        agent = self.agent()
        seen = []
        agent.interpreter = type("I", (), {"remember": lambda self, order, outcome: seen.append(outcome)})()
        self.order(agent, "note that my dentist visit is on friday", "note_add", {"text": "x"})
        self.assertEqual(seen, ["(private)"])


if __name__ == "__main__":
    unittest.main()
