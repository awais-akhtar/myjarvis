"""The larger model is asked only after the local one fails, and only with the user's approval."""
import unittest
from unittest.mock import MagicMock

from jarvis.agent.loop import Agent

FAILED = "Task incomplete. nothing worked"


class EscalationTests(unittest.TestCase):
    def agent(self, approve):
        agent = Agent(MagicMock(), {}, MagicMock(), MagicMock(), approve)
        agent.escalation = MagicMock()
        agent.escalation.settings.model = "big-model"
        agent._run_model_loop = MagicMock(side_effect=lambda _request: FAILED if agent.model is not agent.escalation
                                          else "done by the larger model")
        return agent

    def test_failure_goes_to_the_larger_model_after_approval(self):
        asked = []
        agent = self.agent(lambda name, arguments: asked.append((name, arguments)) or True)
        local = agent.model
        self.assertEqual(agent._run_with_escalation("organise my desktop"), "done by the larger model")
        self.assertEqual(asked[0][0], "ask_larger_model")
        self.assertIn("organise my desktop", asked[0][1]["sends"])
        self.assertIs(agent.model, local)
        agent.store.count.assert_called_with("cloud")

    def test_declined_approval_keeps_the_local_result(self):
        agent = self.agent(lambda *_: False)
        self.assertEqual(agent._run_with_escalation("organise my desktop"), FAILED)
        agent.store.count.assert_not_called()

    def test_success_never_leaves_the_computer(self):
        agent = self.agent(lambda *_: self.fail("approval must not be requested"))
        agent._run_model_loop = MagicMock(return_value="all done")
        self.assertEqual(agent._run_with_escalation("hello"), "all done")

    def test_without_a_larger_model_nothing_changes(self):
        agent = self.agent(lambda *_: True)
        agent.escalation = None
        self.assertEqual(agent._run_with_escalation("organise my desktop"), FAILED)


if __name__ == "__main__":
    unittest.main()
