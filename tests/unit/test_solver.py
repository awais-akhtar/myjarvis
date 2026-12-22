import json
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from jarvis.agent import loop
from jarvis.agent.sensitivity import why_sensitive
from jarvis.agent.solver import APPROACHES, MAX_ATTEMPTS, TRY_AGAIN, Solver, rule_check, solve_goal
from jarvis.models.types import Call
from jarvis.storage.store import Store
from jarvis.tools.base import Tool
from jarvis.tools.takeover import Takeover


class FakeAgent:
    """Enough of the agent for a solver: scripted attempts, a real memory, and a model that judges the screen."""

    def __init__(self, outcomes, verdicts, folder):
        self.outcomes, self.verdicts, self.prompts, self.trace = list(outcomes), list(verdicts), [], None
        self.stop, self.solving, self.store = MagicMock(), False, Store(folder)
        self.interpreter = None
        self.takeover = Takeover(self.stop)

    def model_choice(self):
        def ask(messages, schema):
            if "cause" in schema["properties"]:  # asked why a try failed, with no opinion
                return json.dumps({"cause": "unclear", "next": -1})
            return json.dumps({"done": self.verdicts.pop(0), "reason": "the screen shows it"})
        return ask

    def attempt(self, prompt, goal):
        self.prompts.append(prompt)
        self.trace.append("press_key ctrl+n")
        return self.outcomes.pop(0)


def solver(outcomes, verdicts, folder, clock=None):
    agent = FakeAgent(outcomes, verdicts, folder)
    return agent, Solver(agent, clock=clock or (lambda: 0.0), evidence=lambda: ("Notes", ["Notes"], ["Save"], ""))


class SolverTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.folder = Path(tempfile.mkdtemp())

    def test_a_failed_try_is_checked_remembered_and_followed_by_a_different_way(self):
        agent, work = solver(["Done, I clicked it.", "Opened it with the keyboard."], [False, True], self.folder)
        said = work.solve("get the printer queue showing")
        self.assertIn("attempt 2", said)
        self.assertNotIn("Task incomplete", said)
        self.assertIn("Already tried", agent.prompts[1])
        self.assertIn(APPROACHES[1], agent.prompts[1])
        self.assertNotIn(APPROACHES[0], agent.prompts[1].split("This time:")[1])

    def test_claiming_success_is_not_enough_when_the_screen_disagrees(self):
        agent, work = solver(["I did it.", "Done."], [False, True], self.folder)
        self.assertIn("attempt 2", work.solve("make the printer queue show"))
        # and a model that says yes cannot override an attempt that itself failed
        agent, work = solver(["Task incomplete. Not found."] * MAX_ATTEMPTS, [True] * MAX_ATTEMPTS, self.folder)
        self.assertTrue(work.solve("make the printer queue show").startswith("Task incomplete."))

    def test_giving_up_says_what_was_tried(self):
        agent, work = solver(["I tried."] * MAX_ATTEMPTS, [False] * MAX_ATTEMPTS, self.folder)
        said = work.solve("clear the stuck queue")
        self.assertTrue(said.startswith("Task incomplete."))
        self.assertIn(f"{MAX_ATTEMPTS} ways", said)
        self.assertIn("try another way", said)
        self.assertEqual(len(agent.prompts), MAX_ATTEMPTS)

    def test_a_refusal_or_a_human_check_ends_it_at_once(self):
        for blocked in ("Stopped because an action was declined.", "Manual action needed. A CAPTCHA is showing."):
            agent, work = solver([blocked, "never reached"], [True], self.folder)
            said = work.solve("finish the signup")
            self.assertEqual(len(agent.prompts), 1)
            self.assertTrue(said.startswith("Task incomplete."))

    def test_a_question_for_the_person_is_passed_on_not_retried(self):
        agent, work = solver(["Which printer do you mean?"], [], self.folder)
        agent.trace = []
        agent.attempt = lambda prompt, goal: "Which printer do you mean?"
        self.assertEqual(work.solve("fix the printer"), "Which printer do you mean?")

    def test_exact_rules_decide_open_and_close_goals_without_the_model(self):
        self.assertFalse(rule_check("open calculator", ["Calculator instructions.txt - Notepad"], "")[0])
        self.assertTrue(rule_check("open Windows Calculator", ["Calculator"], "")[0])
        self.assertTrue(rule_check("open notepad", ["Untitled - Notepad"], "")[0])
        self.assertFalse(rule_check("open notepad", ["Paint"], "")[0])
        self.assertTrue(rule_check("close notepad", ["Paint"], "")[0])
        self.assertIsNone(rule_check("make the printer work", [], ""))

    def test_time_runs_out(self):
        now = iter([0, 0, 1000, 1000, 1000])
        agent, work = solver(["x", "y"], [False, False], self.folder, clock=lambda: next(now))
        self.assertIn("time", work.solve("clear the stuck queue"))

    def test_what_worked_is_remembered_and_offered_next_time(self):
        agent, work = solver(["ok"], [True], self.folder)
        work.solve("get the printer queue showing")
        again, second = solver(["ok"], [True], self.folder)
        second.solve("get the printer queue showing again")
        self.assertIn("What worked for something similar before: press_key ctrl+n", again.prompts[0])

    def test_a_bare_verb_or_odd_text_is_not_a_goal_and_never_crashes(self):
        for odd in ("solve", "fix", "figure out", "solve \ud83d", "get  working", "solve " + "x " * 500):
            self.assertIsInstance(solve_goal(odd), str, odd)
        self.assertEqual(solve_goal("solve"), "")

    def test_phrases(self):
        self.assertEqual(solve_goal("fix my audio yourself"), "my audio")
        self.assertEqual(solve_goal("solve the wifi problem"), "the wifi problem")
        self.assertEqual(solve_goal("get bluetooth working"), "bluetooth working")
        self.assertEqual(solve_goal("get the weather"), "")
        self.assertEqual(solve_goal("fix it"), "")
        self.assertTrue(TRY_AGAIN.fullmatch("that didn't work, try another way"))
        self.assertTrue(TRY_AGAIN.fullmatch("keep trying"))

    def test_the_next_approach_follows_the_reason_for_the_failure(self):
        agent, work = solver(["Task incomplete. I cannot see 'Save' here.", "Task incomplete. It timed out.",
                              "Done."], [False, False, True], self.folder)
        said = work.solve("make the printer queue show")
        self.assertIn("attempt 3", said)
        self.assertIn(APPROACHES[2], agent.prompts[1])  # not found by name: look at the screen and click what is seen
        self.assertIn("could not be found by name", agent.prompts[1])
        self.assertIn(APPROACHES[1], agent.prompts[2])  # it did not respond: try the keyboard
        self.assertIn("On screen now", agent.prompts[2])

    def test_when_no_rule_fits_the_model_is_asked_why_and_what_next(self):
        agent, work = solver(["I tried it.", "Done."], [False, True], self.folder)
        agent.model_choice = lambda: (lambda messages, schema: json.dumps(
            {"cause": "the app was minimised", "next": 3} if "cause" in schema["properties"]
            else {"done": agent.verdicts.pop(0), "reason": "checked"}))
        work.solve("make the printer queue show")
        self.assertIn("the app was minimised", agent.prompts[1])
        self.assertIn(APPROACHES[3], agent.prompts[1])


class StepwiseTests(unittest.TestCase):
    """The agent's interpreter picks one action at a time; the solver looks again after each."""

    def setUp(self):
        import tempfile
        self.folder = Path(tempfile.mkdtemp())

    def build(self, decisions, titles_after):
        agent = FakeAgent([], [], self.folder)
        agent.tools = {"open_app": object(), "press_key": object()}
        agent._complete = lambda m, t: None
        agent.interpreter = MagicMock()
        agent.interpreter.decide.side_effect = list(decisions)
        ran = []
        agent._run_direct = lambda call, ctx: ran.append(call.name) or "Opened it."
        screens = iter(titles_after)
        return agent, ran, Solver(agent, evidence=lambda: ("front", next(screens), [], ""))

    def test_it_acts_looks_again_and_stops_when_the_goal_is_true(self):
        agent, ran, work = self.build([(Call("d", "open_app", {"app": "calculator"}), "")],
                                      [["Desktop"], ["Desktop"], ["Desktop", "Calculator"], ["Desktop", "Calculator"]])
        outcome, acted = work._stepwise("open the calculator", 0)
        self.assertEqual((ran, acted), (["open_app"], 1))
        self.assertEqual(agent.interpreter.remember.call_count, 1)

    def test_it_looks_again_after_every_action_and_stops_when_the_model_says_done(self):
        steps = [(Call("d", "open_app", {"app": "notepad"}), ""), (Call("d", "press_key", {"key": "enter"}), ""),
                 (Call("d", "press_key", {"key": "tab"}), "")]
        agent, ran, work = self.build(steps, [["a"]] * 12)
        agent.verdicts = [False, True]  # not yet after the first action, done after the second
        outcome, acted = work._stepwise("write a note in notepad", 0)
        self.assertEqual((ran, acted), (["open_app", "press_key"], 2))

    def test_a_failed_action_ends_the_try_and_a_model_with_no_idea_says_so(self):
        agent, ran, work = self.build([(Call("d", "open_app", {"app": "x"}), "")], [["a"]] * 6)
        agent._run_direct = lambda call, ctx: "Task incomplete. App not found."
        self.assertEqual(work._stepwise("open the thing", 0), ("Task incomplete. App not found.", 1))
        agent, ran, work = self.build([(None, "")], [["a"]] * 4)
        self.assertEqual(work._stepwise("open the thing", 0)[1], 0)

    def test_with_no_actions_taken_the_models_own_tool_loop_is_tried(self):
        agent, ran, work = self.build([(None, "")], [["a"]] * 6)
        agent.attempt = lambda prompt, goal: "from the tool loop"
        self.assertEqual(work._attempt("open the thing", 0, []), "from the tool loop")

    def test_the_step_sentence_is_short_and_carries_what_failed(self):
        agent, ran, work = self.build([], [])
        work.tried = [(0, "x", "the control could not be found by name (button missing)")]
        said = work._step_request("make the printer queue show", 2)
        self.assertIn("What is the one next action?", said)
        self.assertLessEqual(len(said), 200)
        self.assertIn("Already failed", said)


class TwoPartGoalTests(unittest.TestCase):
    def test_evidence_changes_priority_only_for_the_same_goal(self):
        from datetime import datetime, timedelta

        agent, work = solver([], [], self.folder)
        goal = "show toolbar"
        for _ in range(3):
            agent.store.record_strategy(goal, 0, False)
            agent.store.record_strategy(goal, 1, True)
            agent.store.record_strategy(goal, 3, True)
        self.assertEqual(work.next_approach("Show  toolbar"), 1)
        self.assertEqual(work.next_approach("other goal"), 0)
        work.hint = 2
        self.assertEqual(work.next_approach(goal), 2)
        self.assertEqual(agent.store.strategy_scores(goal, datetime.now() + timedelta(days=30)), {})

    def test_grouped_windows_and_immediate_references(self):
        from jarvis.agent.solver import split_goal
        self.assertEqual(split_goal("minimize Notepad and Calculator then switch to Paint and maximize it"),
                         ["minimize Notepad", "minimize Calculator", "switch to Paint", "maximize Paint"])
        self.assertEqual(split_goal("close Paint and Calculator"), ["close Paint and Calculator"])
        self.assertEqual(split_goal("switch to Paint then open Chrome then minimize it")[-1], "minimize it")

    def test_resume_skips_only_verified_prefix(self):
        work = Solver(MagicMock())
        work._work = MagicMock(side_effect=["Done", "Task incomplete", "Done"])
        saved = []
        goal = "open calculator and calculate 6 times 7"
        self.assertIn("Part 2", work.solve(goal, checkpoint=saved.append))
        self.assertEqual(saved, [["open calculator"]])
        self.assertIn("no longer match", work.solve(goal, completed=["open paint"]))
        self.assertTrue(work.solve(goal, completed=saved[0]).startswith("Done"))
        self.assertEqual([c.args[0] for c in work._work.call_args_list],
                         ["open calculator", "calculate 6 times 7", "calculate 6 times 7"])

    def test_no_launch_on_ambiguous_or_missing_minimize(self):
        agent = MagicMock()
        for action, windows in [("minimize", []), ("maximize", [{"handle": i, "title": "Calculator"} for i in (1, 2)])]:
            agent.execute.reset_mock()
            agent.execute.return_value = windows
            result = Solver(agent)._window_state("test", {"name": "calculator", "action": action})
            self.assertIn("incomplete", result)
            agent.execute.assert_called_once()

    def test_local_diagnosis_can_change_approach(self):
        agent = MagicMock()
        agent.model_choice.return_value = None
        agent.model.settings.provider = "qwen"
        agent.model.vision_runtime.return_value.structured.return_value = '{"cause":"menu collapsed","next":2}'
        work = Solver(agent)
        self.assertIn("menu collapsed", work.diagnose("show tools", "panel hidden", ""))
        self.assertEqual(work.next_approach("show tools"), 2)

    def setUp(self):
        import tempfile
        self.folder = Path(tempfile.mkdtemp())

    def test_a_goal_made_of_two_is_split_and_a_sum_is_read_as_a_sum(self):
        from jarvis.agent.solver import answer_of, expression, split_goal
        self.assertEqual(split_goal("open the calculator and calculate 6 times 7"),
                         ["open the calculator", "calculate 6 times 7"])
        self.assertEqual(split_goal("fix the wifi"), ["fix the wifi"])
        self.assertEqual(split_goal("open notepad and chrome"), ["open notepad and chrome"])
        for said, sum_, result in (("calculate 6 times 7", "6*7", "42"), ("what is 12 plus 30", "12+30", "42"),
                                   ("compute 100 divided by 4", "100/4", "25"), ("calculate 2 x 3", "2*3", "6")):
            self.assertEqual((expression(said), answer_of(expression(said))), (sum_, result))
        for not_a_sum in ("what is the capital of france", "calculate my taxes", "calculate 5"):
            self.assertEqual(expression(not_a_sum), "")

    def test_a_sum_that_could_never_finish_or_is_not_plain_is_refused(self):
        from jarvis.agent.solver import answer_of, expression
        for bad in ("calculate 9 ** 9 ** 9", "calculate 9//2", "calculate " + "9+" * 30 + "9", "calculate 1/0"):
            self.assertEqual(answer_of(expression(bad)) if expression(bad) else "", "", bad)
        self.assertEqual(answer_of("(2+3)*4"), "20")
        self.assertEqual(answer_of(expression("multiply nineteen by seven")), "133")
        self.assertEqual(answer_of(expression("subtract 7 from 19")), "12")
        self.assertEqual(answer_of(expression("divide 28 by 7")), "4")

    def test_backing_out_is_not_carried_over_from_an_earlier_failure(self):
        agent, work = solver([], [], self.folder)
        work.diagnose("g", "Task incomplete. An unexpected window opened: X.", "")
        self.assertTrue(work.backtrack)
        work.diagnose("g", "Task incomplete. It timed out.", "")
        self.assertFalse(work.backtrack)
        work.diagnose("g", "something odd", "")
        self.assertFalse(work.backtrack)

    def test_the_answer_must_be_on_the_screen_not_just_claimed(self):
        self.assertFalse(rule_check("calculate 6 times 7", [], "Notepad", ["text: Display is 42"])[0])
        self.assertFalse(rule_check("calculate 6 times 7", [], "Calculator", ["text: Display is -42"])[0])
        self.assertFalse(rule_check("calculate 6 times 7", [], "Calculator", ["text: History 42"])[0])
        self.assertTrue(rule_check("calculate 6 times 7", [], "", ["text: Display is 42"])[0])
        self.assertFalse(rule_check("calculate 6 times 7", [], "", ["text: Display is 1,042"])[0])
        self.assertFalse(rule_check("calculate 6 times 7", [], "", ["text: Display is 6"])[0])
        self.assertFalse(rule_check("calculate 6 times 7", [], "", ["text: Display is 142"])[0])

    def test_the_parts_run_in_order_and_a_failed_part_is_named(self):
        agent = FakeAgent([], [], Path(__import__("tempfile").mkdtemp()))
        work = Solver(agent)
        results = iter(["Done straight away: open.", "Task incomplete. It did not show 42."])
        work._work = lambda part, first="": next(results)
        said = work.solve("open the calculator and calculate 6 times 7")
        self.assertTrue(said.startswith("Part 2 of 2 (calculate 6 times 7) did not finish."))
        results = iter(["Done a.", "Done b."])
        said = work.solve("open the calculator and calculate 6 times 7")
        self.assertTrue(said.startswith("Done: open the calculator"))

    def test_refocus_requires_the_original_calculator_handle(self):
        agent = MagicMock()
        agent.tools = dict.fromkeys(("press_key", "list_windows", "window_action"))
        window = {"title": "Calculator", "handle": 42}
        agent.execute.side_effect = [[window], {"verified": True}, dict(window, handle=43)]
        work = Solver(agent, evidence=lambda: ("Notepad", ["Calculator"], [], ""))
        self.assertIn("lost focus", work._stepwise("calculate 6 times 7", 0)[0])
        self.assertEqual([call.args[0].name for call in agent.execute.call_args_list],
                         ["list_windows", "window_action", "active_window"])

    def test_a_sum_is_typed_once_into_the_calculator_and_only_there(self):
        agent = FakeAgent([], [], Path(__import__("tempfile").mkdtemp()))
        agent.interpreter = MagicMock()
        agent.interpreter.look.return_value = ({"handle": 77}, [])
        agent.interpreter.decide.return_value = (None, "")
        work = Solver(agent)
        call, _ = work._choose("calculate 6 times 7", 0, "Calculator")
        self.assertEqual((call.name, call.arguments["text"], call.arguments["handle"]), ("input_action", "6*7=", 77))
        self.assertIsNone(work._choose("calculate 6 times 7", 0, "Calculator")[0])  # not a second time
        work.typed = set()
        self.assertIsNone(work._choose("calculate 6 times 7", 0, "Notepad")[0])  # not into the wrong program


class WrongPathTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.folder = Path(tempfile.mkdtemp())

    build = StepwiseTests.build

    def test_the_same_action_twice_ends_the_try(self):
        same = Call("d", "press_key", {"key": "enter"})
        agent, ran, work = self.build([(same, ""), (same, "")], [["a"]] * 12)
        agent.verdicts = [False] * 4
        outcome, acted = work._stepwise("write a note in notepad", 0)
        self.assertEqual((ran, acted), (["press_key"], 1))
        self.assertIn("repeating the same action", outcome)

    def test_a_window_that_has_nothing_to_do_with_the_goal_is_a_wrong_turn(self):
        agent = FakeAgent([], [], self.folder)
        agent.tools = {"press_key": object()}
        agent._complete = lambda m, t: None
        agent.interpreter = MagicMock()
        agent.interpreter.decide.side_effect = [(Call("d", "press_key", {"key": "f1"}), "")]
        agent._run_direct = lambda call, ctx: "Pressed f1."
        seen = iter([("Notepad", ["Notepad"], [], ""), ("Notepad", ["Notepad"], [], ""),
                     ("Help - Chrome", ["Notepad", "Help - Chrome"], [], ""),
                     ("Help - Chrome", ["Notepad", "Help - Chrome"], [], "")] + [("Help - Chrome", ["a"], [], "")] * 6)
        work = Solver(agent, evidence=lambda: next(seen))
        outcome, acted = work._stepwise("show me funny ones in notepad", 0)
        self.assertIn("unexpected window opened: Help - Chrome", outcome)
        self.assertEqual(acted, 1)

    def test_a_tool_that_crashes_is_a_failed_try_not_a_crash(self):
        agent, ran, work = self.build([(Call("d", "press_key", {"key": "enter"}), "")], [["a"]] * 6)

        def boom(call, ctx):
            raise OSError("access denied")
        agent._run_direct = boom
        outcome, acted = work._stepwise("write a note in notepad", 0)
        self.assertEqual(acted, 1)
        self.assertIn("press_key failed: access denied", outcome)

    def test_a_window_the_goal_names_is_not_a_wrong_turn(self):
        agent = FakeAgent([], [], self.folder)
        work = Solver(agent, evidence=lambda: ("Calculator", ["Calculator"], [], ""))
        self.assertEqual(work._unexpected("open the calculator", {"Desktop"}), "")
        self.assertEqual(work._unexpected("open the printer", {"Desktop"}), "Calculator")

    def test_a_wrong_place_is_backed_out_before_the_next_try_but_slow_progress_is_not(self):
        agent, work = solver(["Task incomplete. An unexpected window opened: Help.", "Done."], [False, True],
                             self.folder)
        agent.undo_log = MagicMock()
        agent.undo_log.undo.return_value = {"say": "Undone: 5 characters I typed."}
        said = work.solve("make the printer queue show")
        agent.undo_log.undo.assert_called_once_with(whole=True)
        self.assertIn("Backed out: Undone: 5 characters", agent.prompts[1])
        self.assertIn("attempt 2", said)
        agent, work = solver(["I tried.", "Done."], [False, True], self.folder)
        agent.undo_log = MagicMock()
        work.solve("make the printer queue show")
        agent.undo_log.undo.assert_not_called()  # merely "not done yet" erases nothing
        self.assertEqual(agent.undo_log.new_turn.call_count, 2)


class FallbackTests(unittest.TestCase):
    def agent(self, outcome):
        agent = loop.Agent(MagicMock(), {}, MagicMock(), MagicMock(), MagicMock(return_value=True))
        agent._run_model_loop = lambda request: outcome
        agent.solver = MagicMock()
        agent.solver.solve.return_value = "Done on attempt 2: it worked."
        agent.solver_fallback = True
        return agent

    def test_a_failed_try_becomes_a_solve_with_what_already_failed(self):
        agent = self.agent("Task incomplete. No such button.")
        self.assertEqual(agent._run_with_escalation("open the queue"), "Done on attempt 2: it worked.")
        agent.solver.solve.assert_called_once_with("open the queue", first_outcome="Task incomplete. No such button.")

    def test_a_refusal_or_a_human_step_is_never_retried_and_success_is_left_alone(self):
        for outcome in ("Stopped because an action was declined.", "Task incomplete. Manual action needed. A CAPTCHA.",
                        "Opened the queue."):
            agent = self.agent(outcome)
            self.assertEqual(agent._run_with_escalation("open the queue"), outcome)
            agent.solver.solve.assert_not_called()

    def test_it_stays_off_until_the_app_turns_it_on(self):
        agent = self.agent("Task incomplete. No such button.")
        agent.solver_fallback = False
        self.assertEqual(agent._run_with_escalation("open the queue"), "Task incomplete. No such button.")


class SensitivityTests(unittest.TestCase):
    def test_what_asks_and_what_does_not(self):
        asks = [Call("t", "run_command", {"command": "dir"}), Call("t", "recycle_selected", {}),
                Call("t", "press_key", {"key": "alt+f4"}), Call("t", "steer_send", {}),
                Call("t", "window_action", {"handle": 1, "action": "close"}, ),
                Call("t", "input_action", {"text": "my password is x"})]
        for call in asks[:4] + asks[5:]:
            self.assertTrue(why_sensitive(call, "Notes"), call)
        self.assertTrue(why_sensitive(asks[4], "*Untitled - Notepad"))
        self.assertFalse(why_sensitive(asks[4], "Untitled - Notepad"))
        for routine in (Call("t", "open_app", {"app": "Notepad"}), Call("t", "steer_click", {"text": "Save"}),
                        Call("t", "write_text", {"text": "hello"}), Call("t", "steer_scroll", {"direction": "down"})):
            self.assertEqual(why_sensitive(routine, "Notes"), "")


class SolvingApprovalTests(unittest.TestCase):
    def test_while_solving_only_sensitive_actions_ask(self):
        asked = []
        agent = loop.Agent(MagicMock(), {}, MagicMock(), MagicMock(), lambda name, args: asked.append(name) or True)
        agent.extras = None
        ran = []
        for name in ("steer_click", "run_command"):
            fields = {"text": "string"} if name == "steer_click" else {"command": "string"}
            agent.tools[name] = Tool("t", lambda **a: ran.append(a) or {"say": "ok", "verified": True}, fields,
                                     approval=True)
        agent.solving = True
        agent.trace = []
        agent.execute(Call("t", "steer_click", {"text": "Save"}))
        self.assertEqual(asked, [])  # routine: no interruption although the tool normally asks
        agent.execute(Call("t", "run_command", {"command": "dir"}))
        self.assertEqual(asked, ["run_command"])
        self.assertEqual(len(ran), 2)
        self.assertEqual(agent.trace[0], "steer_click Save")
        agent.solving = False
        agent.execute(Call("t", "steer_click", {"text": "Save"}))
        self.assertEqual(asked, ["run_command", "steer_click"])  # outside solving the tool asks as before


if __name__ == "__main__":
    unittest.main()
