"""Tests for request clause analysis."""
import unittest

from jarvis.agent.intents import VERB_TOOLS, requested_actions, requested_verbs, split_actions


class IntentTests(unittest.TestCase):
    def test_questions_request_no_actions(self):
        self.assertEqual(requested_actions("What does focus mean?"), 0)

    def test_quoted_verbs_are_ignored(self):
        self.assertEqual(requested_actions("type 'open the door'"), 1)

    def test_sequential_clauses_split(self):
        self.assertEqual(split_actions("open notepad then type 'a and click b'"),
                         ["open notepad", "type 'a and click b'"])

    def test_single_clause_is_unchanged(self):
        self.assertEqual(split_actions("list windows"), ["list windows"])

    def test_verbs_keep_their_order_and_ignore_quotes(self):
        self.assertEqual(requested_verbs("Open Word, type 'save me', then save it"), ["open", "type", "save"])

    def test_every_verb_names_at_least_one_tool(self):
        self.assertTrue(all(VERB_TOOLS.values()))
