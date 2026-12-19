"""Regression tests for multi-window planning and verification."""
import unittest

from jarvis.agent.desktop_plan import (
    active_search_text,
    compile_window_tasks,
    execute_grounded_plan,
    execute_window_tasks,
    ground_field_requests,
    ground_search_requests,
    resolve_window_titles,
    select_controls_schema,
    selected_search_steps,
    semantic_search_entries,
    validate_window_plan,
)
from jarvis.agent.stop import Stop

REQUEST = ("Using the available tools, put 'first report' in the Search field of window 12 "
           "and 'second report' in the Search field of window 34. "
           "Activate Find in each window and check both results.")


class FakeDesktop:
    def __init__(self, verified=True, denied=False):
        self.stop = Stop()
        self.calls = []
        self.verified = verified
        self.denied = denied

    def execute(self, call):
        self.calls.append((call.name, call.arguments))
        if self.denied:
            return {"error": "User declined action"}
        if call.name == "verify_window_text":
            return {"verified": self.verified}
        return {"value_verified": True}


class DesktopPlanTests(unittest.TestCase):
    def test_compiles_shared_action(self):
        tasks = compile_window_tasks(REQUEST)
        self.assertEqual([(t.handle, t.field, t.text, t.button) for t in tasks],
                         [(12, "Search", "first report", "Find"),
                          (34, "Search", "second report", "Find")])

    def test_executes_and_verifies_each_window(self):
        desktop = FakeDesktop()
        answer = execute_window_tasks(desktop, compile_window_tasks(REQUEST))
        self.assertIn("Verified", answer)
        self.assertEqual([name for name, _ in desktop.calls],
                         ["window_action", "control_action", "control_action", "verify_window_text"] * 2)

    def test_stops_when_result_is_unverified(self):
        desktop = FakeDesktop(verified=False)
        self.assertIn("incomplete", execute_window_tasks(desktop, compile_window_tasks(REQUEST)))
        self.assertEqual(len(desktop.calls), 4)

    def test_declined_action_stops_plan(self):
        desktop = FakeDesktop(denied=True)
        self.assertIn("declined", execute_window_tasks(desktop, compile_window_tasks(REQUEST)))
        self.assertEqual(len(desktop.calls), 1)

    def test_rejects_extra_instructions_and_duplicate_windows(self):
        self.assertIsNone(compile_window_tasks(REQUEST + " Delete the files."))
        self.assertIsNone(compile_window_tasks(REQUEST.replace("window 34", "window 12")))


class GroundedPlanTests(unittest.TestCase):
    def setUp(self):
        self.inventory = {
            h: {"controls": [{"name": "Search", "type": "Edit"},
                             {"name": "Find", "type": "Button"}]} for h in (12, 34)}
        self.steps = []
        for handle, text in ((12, "first report"), (34, "second report")):
            self.steps.extend([
                {"handle": handle, "action": "focus", "name": "", "text": ""},
                {"handle": handle, "action": "set_text", "name": "Search", "text": text},
                {"handle": handle, "action": "invoke", "name": "Find", "text": ""},
                {"handle": handle, "action": "verify_text", "name": "", "text": text}])

    def test_valid_grounded_plan(self):
        self.assertTrue(validate_window_plan(self.steps, REQUEST, self.inventory))
        desktop = FakeDesktop()
        self.assertIn("Verified", execute_grounded_plan(desktop, self.steps))
        self.assertEqual(len(desktop.calls), 8)

    def test_rejects_missing_verification_or_window(self):
        self.assertFalse(validate_window_plan(self.steps[:-1], REQUEST, self.inventory))
        self.assertFalse(validate_window_plan(self.steps[:4], REQUEST, self.inventory))

    def test_rejects_unrequested_text_and_unknown_controls(self):
        self.steps[1]["text"] = "invented"
        self.assertFalse(validate_window_plan(self.steps, REQUEST, self.inventory))
        self.steps[1]["text"] = "first report"
        self.steps[2]["name"] = "Delete"
        self.assertFalse(validate_window_plan(self.steps, REQUEST, self.inventory))

    def test_rejects_passwords_and_duplicate_controls(self):
        self.inventory[12]["controls"][0]["password"] = True
        self.assertFalse(validate_window_plan(self.steps, REQUEST, self.inventory))
        self.inventory[12]["controls"][0]["password"] = False
        self.inventory[12]["controls"].append({"name": "Search", "type": "Edit"})
        self.assertFalse(validate_window_plan(self.steps, REQUEST, self.inventory))

    def test_stops_on_failed_check(self):
        desktop = FakeDesktop(verified=False)
        self.assertIn("incomplete", execute_grounded_plan(desktop, self.steps))
        self.assertEqual(len(desktop.calls), 4)

    def test_search_requests_are_grounded_without_model(self):
        request = ("In window 12 search for 'alpha'. In window 34 search for 'beta'. "
                   "Verify the result in each window.")
        steps = ground_search_requests(request, self.inventory)
        self.assertIsNotNone(steps)
        self.assertEqual([s["text"] for s in steps if s["action"] == "set_text"], ["alpha", "beta"])
        self.inventory[12]["controls"].append({"name": "Find", "type": "Button"})
        self.assertIsNone(ground_search_requests(request, self.inventory))

    def test_rejects_incompatible_control_patterns(self):
        self.steps[1]["action"] = "expand"
        self.assertFalse(validate_window_plan(self.steps, REQUEST, self.inventory))

    def test_resolves_titles_without_changing_quoted_input(self):
        windows = [{"handle": 12, "title": "Notepad"}, {"handle": 34, "title": "Calculator"}]
        request = 'In window "Notepad" type \'window "Calculator"\'.'
        self.assertEqual(resolve_window_titles(request, windows),
                         'In window 12 type \'window "Calculator"\'.')

    def test_ambiguous_titles_are_rejected(self):
        windows = [{"handle": 12, "title": "Report A"}, {"handle": 34, "title": "Report B"}]
        with self.assertRaises(ValueError):
            resolve_window_titles('In window "Report" search for \'test\'.', windows)

    def test_generic_quoted_controls_across_windows(self):
        inventory = {h: {"controls": [{"name": "Query", "type": "Edit"},
                                     {"name": "Go", "type": "Button"}]} for h in (12, 34)}
        request = ("in window 12 set 'alpha' in 'Query' field and click 'Go' and verify 'alpha'. "
                   "in window 34 set 'beta' in 'Query' field and click 'Go' and verify 'beta'.")
        steps = ground_field_requests(request, inventory)
        self.assertIsNotNone(steps)
        self.assertEqual([s["handle"] for s in steps if s["action"] == "set_text"], [12, 34])

    def test_model_selected_controls_are_validated(self):
        request = ("In window 12 look up 'alpha'. In window 34 look up 'beta'. "
                   "Check results in both windows.")
        entries = semantic_search_entries(request)
        inventory = {h: {"controls": [{"name": "Query", "type": "Edit"},
                                     {"name": "Go", "type": "Button"},
                                     {"name": "Cancel", "type": "Button"}]} for h in (12, 34)}
        self.assertEqual(entries, [(12, "alpha"), (34, "beta")])
        self.assertIsNotNone(select_controls_schema(inventory[12]))
        choices = {h: {"field": "Query", "button": "Go"} for h in (12, 34)}
        self.assertIsNotNone(selected_search_steps(entries, choices, inventory, request))
        choices[34]["button"] = "Missing"
        self.assertIsNone(selected_search_steps(entries, choices, inventory, request))

    def test_active_search_requires_explicit_window_scope(self):
        self.assertEqual(active_search_text("Find 'alpha' in the active window"), "alpha")
        self.assertIsNone(active_search_text("Find 'alpha'"))
