import unittest

from jarvis.agent.commands import match_command, match_front_command
from jarvis.agent.planner import Step
from jarvis.agent.workflows import TOOL_NAME, build_steps, choose_workflow, grounded, rule_workflow
from jarvis.models.types import Call, Reply


def call(**overrides):
    arguments = {"workflow": "write_document", "app": "Word", "text": "Hello there", "path": "notes/a.docx"}
    return Call("1", TOOL_NAME, {**arguments, **overrides})


class FakeAgent:
    def __init__(self, reply):
        self.reply, self.seen = reply, []

    def _complete(self, messages, schemas):
        self.seen.append((messages, schemas))
        return self.reply


class WorkflowTests(unittest.TestCase):
    def test_write_document_becomes_three_steps(self):
        self.assertEqual(build_steps(call()), [Step("open Word"), Step("type 'Hello there'"),
                                               Step("save it as notes/a.docx")])

    def test_spreadsheet_types_each_value_then_presses_enter(self):
        steps = build_steps(call(workflow="fill_spreadsheet", app="Excel", text="Alpha, Beta", path="t.xlsx"))
        self.assertEqual([s.goal for s in steps], ["open Excel", "type 'Alpha'", "press enter", "type 'Beta'",
                                                   "press enter", "save it as t.xlsx"])

    def test_spreadsheet_values_are_capped(self):
        steps = build_steps(call(workflow="fill_spreadsheet", app="Excel", text="a,b,c,d,e,f,g", path="t.xlsx"))
        self.assertEqual(sum(s.goal.startswith("type") for s in steps), 5)

    def test_slide_enters_the_title_placeholder_before_typing(self):
        steps = build_steps(call(workflow="make_slide", app="PowerPoint", text="Quarterly review", path="s.pptx"))
        self.assertEqual([s.goal for s in steps], ["open PowerPoint", "press ctrl+enter", "type 'Quarterly review'",
                                                   "press escape", "save it as s.pptx"])

    def test_each_workflow_accepts_only_its_own_app_and_extension(self):
        self.assertIsNone(build_steps(call(workflow="make_slide", app="Word", path="s.pptx")))
        self.assertIsNone(build_steps(call(workflow="fill_spreadsheet", app="Excel", path="t.docx")))

    def test_page_text_workflow_uses_the_address_as_written(self):
        steps = build_steps(call(workflow="save_page_text", app="Browser", text="https://example.com/a?b=1&c=2",
                                 path="notes/page.txt"))
        self.assertEqual([s.goal for s in steps],
                         ["save the text of https://example.com/a?b=1&c=2 as notes/page.txt"])

    def test_search_workflow_encodes_the_phrase(self):
        steps = build_steps(call(workflow="search_web", app="Browser", text="rust & go", path="r.txt"))
        self.assertEqual(steps[0].goal, "save the text of https://duckduckgo.com/html/?q=rust+%26+go as r.txt")

    def test_page_text_rejects_other_schemes_and_extensions(self):
        for bad in ({"text": "file:///C:/secret.txt"}, {"text": "javascript:alert(1)"}, {"text": "not a url"},
                    {"path": "page.docx"}, {"path": "../page.txt"}):
            with self.subTest(bad=bad):
                arguments = {"workflow": "save_page_text", "app": "Browser", "text": "https://example.com",
                             "path": "p.txt", **bad}
                self.assertIsNone(build_steps(Call("1", TOOL_NAME, arguments)))

    def test_the_address_in_the_request_replaces_the_models_copy(self):
        found = grounded({"workflow": "save_page_text", "text": "https://exmple.com"},
                         "Save https://example.com/docs. as notes.txt")
        self.assertEqual(found["text"], "https://example.com/docs")

    def test_double_quotes_are_used_when_text_has_an_apostrophe(self):
        self.assertEqual(build_steps(call(text="It's fine"))[1], Step('type "It\'s fine"'))

    def test_unusable_slots_are_rejected(self):
        for bad in ({"workflow": "format_disk"}, {"app": "Photoshop"}, {"text": ""}, {"text": "a'b\"c"},
                    {"path": "note.txt"}, {"path": "C:\\x.docx"}, {"path": "../x.docx"}, {"path": "/x.docx"}):
            with self.subTest(bad=bad):
                self.assertIsNone(build_steps(call(**bad)))

    def test_missing_slot_is_rejected(self):
        incomplete = Call("1", TOOL_NAME, {"workflow": "write_document", "app": "Word"})
        self.assertIsNone(build_steps(incomplete))

    def test_choose_workflow_offers_only_the_selection_tool(self):
        agent = FakeAgent(Reply("", [call()]))
        self.assertEqual(len(choose_workflow(agent, "make a note as notes/a.docx")), 3)
        self.assertEqual([s["name"] for s in agent.seen[0][1]], [TOOL_NAME])

    def test_values_found_in_the_request_replace_the_models_copy(self):
        request = "Make a Word file saying 'Real words' and keep it as reports/q1.docx"
        found = grounded({"text": "reworded", "path": "q1.docx"}, request)
        self.assertEqual((found["text"], found["path"]), ("Real words", "reports/q1.docx"))
        found = grounded({"path": "x"}, "a workbook called sales/q1.xlsx")
        self.assertEqual(found["path"], "sales/q1.xlsx")

    def test_ambiguous_requests_keep_the_models_values(self):
        found = grounded({"text": "t", "path": "p.docx"}, "write 'a' and 'b' into x.docx and y.docx")
        self.assertEqual((found["text"], found["path"]), ("t", "p.docx"))

    def test_an_answer_instead_of_a_call_means_no_workflow(self):
        self.assertIsNone(choose_workflow(FakeAgent(Reply("none applies", [])), "tell a joke"))

    def test_model_cannot_invent_a_file_for_an_unrelated_question(self):
        agent = FakeAgent(Reply("", [call(path="weather.txt", workflow="search_web", app="Browser")]))
        self.assertIsNone(choose_workflow(agent, "What's the weather like today?"))
        self.assertEqual(agent.seen, [])

    def test_google_used_as_a_verb_is_removed_from_the_query(self):
        found = grounded({"workflow": "search_web", "text": "google electric bikes", "path": "bikes.txt"},
                         "google electric bikes for me and write the results to bikes.txt")
        self.assertEqual(found["text"], "electric bikes")


class AppWorkflowTests(unittest.TestCase):
    def goals(self, request, workflow, text, path, app=""):
        found = grounded({"workflow": workflow, "app": app, "text": text, "path": path}, request)
        steps = build_steps(Call("x", "choose_workflow", found))
        return found["workflow"], [step.goal for step in steps or []]

    def test_notepad_is_chosen_only_when_the_request_names_it(self):
        self.assertEqual(self.goals("Use Notepad to write 'hi' to a.txt", "write_note", "hi", "a.txt", "Notepad"),
                         ("write_in_notepad", ["open Notepad", "press ctrl+n", "type 'hi'", "save it as a.txt"]))
        self.assertEqual(self.goals("Write 'hi' to a.txt", "write_note", "hi", "a.txt")[0], "write_note")

    def test_paint_draws_only_known_shapes(self):
        self.assertEqual(self.goals("Draw a square and a cross in Paint, save as d.png", "x", "square, cross",
                                    "d.png", "Paint")[1],
                         ["open Paint", "draw a square and a cross", "save it as d.png"])
        self.assertEqual(self.goals("Draw a dragon in Paint as d.png", "draw_in_paint", "dragon", "d.png", "Paint")[1],
                         [])

    def test_a_web_address_with_a_pdf_name_saves_the_page(self):
        self.assertEqual(self.goals("Save http://example.com as page.pdf", "make_pdf", "x", "page.pdf")[1],
                         ["save http://example.com as page.pdf"])

    def test_csv_and_checklist_files_use_line_breaks(self):
        self.assertEqual(self.goals("Make a CSV 'Ann,90;Bob,85' as s.csv", "x", "Ann,90;Bob,85", "s.csv")[1],
                         ["create a note s.csv saying 'Ann,90\\nBob,85'"])
        self.assertEqual(self.goals("Make a shopping checklist of milk, tea as l.md", "write_note", "milk, tea",
                                    "l.md")[1], ["create a note l.md saying '- [ ] milk\\n- [ ] tea'"])

    def test_the_note_command_turns_line_break_marks_into_new_lines(self):
        call = match_command("create a note l.md saying '- [ ] milk\\n- [ ] tea'")
        self.assertEqual(call.arguments["target"], "- [ ] milk\n- [ ] tea")

    def test_the_draw_command_names_a_shape(self):
        call = match_front_command("draw a triangle", 5)
        self.assertEqual((call.name, call.arguments["action"], call.arguments["text"]),
                         ("input_action", "draw", "a triangle"))


if __name__ == "__main__":
    unittest.main()


class RuleWorkflowTests(unittest.TestCase):
    """Notepad and Paint requests are read by rules, so no model is asked and no planner guesses at the steps."""

    def goals(self, request):
        steps = rule_workflow(request)
        return [step.goal for step in steps] if steps else None

    def test_a_notepad_note_with_quoted_words_becomes_the_notepad_workflow(self):
        for request, name in (("Open Notepad, write 'buy more tea' in it and save it as tea.txt", "tea.txt"),
                              ("Use Notepad to jot 'buy more tea' and keep it as tea2.txt", "tea2.txt")):
            with self.subTest(request):
                self.assertEqual(self.goals(request), ["open Notepad", "press ctrl+n", "type 'buy more tea'",
                                                       f"save it as {name}"])

    def test_a_paint_picture_names_its_shapes_in_the_order_spoken(self):
        self.assertEqual(self.goals("Open Paint, draw a square and a triangle and save the picture as shapes.png"),
                         ["open Paint", "draw a square and a triangle", "save it as shapes.png"])
        self.assertEqual(self.goals("Make me a drawing of a rectangle in Paint and keep it as box.png"),
                         ["open Paint", "draw a rectangle", "save it as box.png"])
        self.assertEqual(self.goals("In Paint draw a cross, a cross and a line then save it as x.png"),
                         ["open Paint", "draw a cross and a line", "save it as x.png"])

    def test_an_excel_workbook_and_a_powerpoint_slide_are_read_by_rules_too(self):
        sheet = "Put the values 'Alpha, Beta, Gamma' in a new Excel workbook and keep it as b.xlsx"
        self.assertEqual(self.goals(sheet),
                         ["open Excel", "type 'Alpha'", "press enter", "type 'Beta'", "press enter", "type 'Gamma'",
                          "press enter", "save it as b.xlsx"])
        self.assertEqual(self.goals("Create a PowerPoint slide titled 'Quarterly review' and keep it as s.pptx"),
                         ["open PowerPoint", "press ctrl+enter", "type 'Quarterly review'", "press escape",
                          "save it as s.pptx"])

    def test_word_is_left_to_the_planner(self):
        self.assertIsNone(self.goals("Make me a Word document that says 'hello' and keep a copy as w.docx"))
        self.assertIsNone(self.goals("Open Word, type 'hello' into the new document, save it as w.docx"))

    def test_requests_that_do_not_fit_are_left_to_the_planner_or_the_model(self):
        for request in ("Open Notepad and save it as a.txt",               # nothing to write
                        "write 'hi' to a.txt",                             # no Notepad named
                        "draw a cross as x.png",                           # no Paint named
                        "Open Paint and save it as p.png",                 # no shape named
                        "Open Paint, draw a dragon and save it as d.png",  # not a shape Jarvis can draw
                        "Open Notepad, write 'a' and 'b' and save it as t.txt",  # two quotes are ambiguous
                        "Open Notepad, write 'hi' and save it as ../t.txt"):     # outside the workspace
            with self.subTest(request):
                self.assertIsNone(self.goals(request))
