"""Every document and application workflow: the steps a phrase becomes, and what it refuses."""

import unittest
from datetime import datetime

from jarvis.agent.workflows import WORKFLOWS, _steps, build_steps, grounded
from jarvis.models.types import Call

NOW = datetime(2026, 12, 17, 9, 30).astimezone()


def steps(name, text, path, app=""):
    built = _steps(name, {"app": app, "text": text, "path": path}, NOW)
    return [step.goal for step in built] if built else None


def note(path, content):
    return [f"create a note {path} saying {content}"]


class FileWorkflowTests(unittest.TestCase):
    def test_each_template_writes_the_expected_file(self):
        cases = {
            ("write_csv", "Ann,90;Bob,85", "s.csv"): note("s.csv", "'Ann,90\\nBob,85'"),
            ("write_checklist", "milk, tea", "l.md"): note("l.md", "'- [ ] milk\\n- [ ] tea'"),
            ("write_bullet_list", "red, blue", "b.md"): note("b.md", "'- red\\n- blue'"),
            ("write_numbered_list", "intro, demo", "a.md"): note("a.md", "'1. intro\\n2. demo'"),
            ("write_markdown_table", "Name,Score;Ann,90", "t.md"): note(
                "t.md", "'| Name | Score |\\n| --- | --- |\\n| Ann | 90 |'"
            ),
            ("write_journal_entry", "good day", "j.md"): note("j.md", "'# Thursday, 17 December 2026\\n\\ngood day'"),
            ("write_email_draft", "Hello; See you soon", "e.txt"): note(
                "e.txt", "'Subject: Hello\\n\\nSee you soon\\n'"
            ),
            ("write_readme", "Jarvis; A local assistant", "r.md"): note(
                "r.md", "'# Jarvis\\n\\nA local assistant\\n\\n## Usage\\n\\n## License\\n'"
            ),
            ("write_json_file", "name=Ann", "d.json"): note("d.json", """'{\\n  "name": "Ann"\\n}'"""),
            ("write_letter_file", "Sam; Thanks; Ann", "l.txt"): note(
                "l.txt", "'Dear Sam,\\n\\nThanks\\n\\nSincerely,\\nAnn'"
            ),
        }
        for (name, text, path), expected in cases.items():
            with self.subTest(name):
                self.assertEqual(steps(name, text, path), expected)

    def test_dated_and_structured_templates_hold_their_parts(self):
        meeting = steps("write_meeting_notes", "Budget review", "m.md")[0]
        for part in ("Meeting notes: Budget review", "Date: 17 December 2026", "## Action items"):
            self.assertIn(part, meeting)
        invoice = steps("write_invoice", "Acme; 450; Design work", "i.md")[0]
        for part in ("Bill to: Acme", "Amount due: 450", "Date: 17 December 2026"):
            self.assertIn(part, invoice)
        pros = steps("write_pros_and_cons", "Move; cheaper, closer; noisy", "p.md")[0]
        for part in ("# Move", "## Pros\\n- cheaper\\n- closer", "## Cons\\n- noisy"):
            self.assertIn(part, pros)
        self.assertIn("## Blockers\\nNone", steps("write_standup", "fixed bug; write tests", "s.md")[0])
        self.assertIn("<title>Hi</title>", steps("write_html_page", "Hi; Welcome here", "p.html")[0])

    def test_incomplete_or_unsafe_input_makes_no_steps(self):
        refused = [
            ("write_email_draft", "only a subject", "e.txt"),
            ("write_readme", "name only", "r.md"),
            ("write_invoice", "Acme; 450", "i.md"),
            ("write_json_file", "no pairs here", "d.json"),
            ("write_html_page", "Hi; <script>", "p.html"),
            ("write_markdown_table", "just a header", "t.md"),
            ("write_csv", ";;", "s.csv"),
            ("write_checklist", "milk", "..\\\\l.md"),
            ("write_checklist", "milk", "C:\\l.md"),
            ("write_checklist", "milk", "l.docx"),
            ("write_checklist", "x" * 600, "l.md"),
        ]
        for name, text, path in refused:
            with self.subTest(name, text=text[:12], path=path):
                self.assertIsNone(steps(name, text, path))


MORE = {
    "write_recipe": (
        "Soup; water, salt; boil, serve",
        "r.md",
        ["## Ingredients\\n- water\\n- salt", "1. boil\\n2. serve"],
    ),
    "write_cover_letter": (
        "Acme; Engineer; Ann",
        "c.txt",
        ["Dear Hiring Manager at Acme,", "Engineer position", "Ann"],
    ),
    "write_thank_you": ("Sam; the help; Ann", "t.txt", ["Dear Sam,", "Thank you for the help", "Warm regards,\\nAnn"]),
    "write_apology": ("Sam; being late; Ann", "a.txt", ["I am sorry for being late"]),
    "write_birthday_message": ("Sam; Ann", "b.txt", ["Happy birthday, Sam!", "\\n\\nAnn"]),
    "write_invitation": ("Tea party; Friday; My house; Ann", "i.txt", ["invited to Tea party", "Where: My house"]),
    "write_project_plan": ("Atlas; ship, test; design, build", "p.md", ["# Project plan: Atlas", "- [ ] build"]),
    "write_contacts_csv": ("Ann,a@x.com,123;Bob,b@x.com,456", "c.csv", ["Name,Email,Phone\\nAnn,a@x.com,123"]),
    "write_expense_csv": ("2026-12-01,tea,3", "e.csv", ["Date,Item,Amount\\n2026-12-01,tea,3"]),
    "write_study_notes": ("Physics; Motion; speed, velocity", "s.md", ["# Physics: Motion", "- speed\\n- velocity"]),
    "write_bug_report": (
        "Crash; open app, click save; saves; crashes",
        "b.md",
        ["# Bug: Crash", "1. open app\\n2. click save", "## Actual\\ncrashes"],
    ),
    "write_release_notes": ("2.1; faster, safer", "r.md", ["# Release 2.1", "- faster\\n- safer"]),
    "write_faq": ("What is it; A tool", "f.md", ["## What is it\\n\\nA tool"]),
    "write_glossary": ("API=interface, CPU=processor", "g.md", ["- **API**: interface", "- **CPU**: processor"]),
    "write_reading_notes": ("Dune; Herbert; sand, spice", "n.md", ["# Dune", "Author: Herbert", "- sand"]),
    "write_workout_plan": ("Mon=squats, Tue=run", "w.md", ["| Mon | squats |", "| Tue | run |"]),
    "write_habit_tracker": ("read, walk", "h.md", ["| Habit | Mon", "| read | [ ] | [ ]"]),
    "write_yaml_file": ("name=Ann, age=30", "d.yml", ["name: Ann\\nage: 30"]),
    "write_ini_file": ("server; host=local, port=80", "d.ini", ["[server]\\nhost = local\\nport = 80"]),
    "write_timeline": ("2020=start, 2021=growth", "t.md", ["- **2020**: start", "- **2021**: growth"]),
    "write_decision_log": ("Use Python; fast, familiar", "d.md", ["# Decision: Use Python", "- fast\\n- familiar"]),
    "write_retrospective": (
        "teamwork; delays; fix process",
        "r.md",
        ["## Went well\\n- teamwork", "- [ ] fix process"],
    ),
    "write_okr": ("Grow; double users, cut churn", "o.md", ["# Objective: Grow", "- [ ] cut churn"]),
    "write_blog_post": ("Tea; Tea is good", "p.md", ["---\\ntitle: Tea\\ndate: 2026-12-17\\n---", "Tea is good"]),
    "write_essay_outline": ("Rivers; source, delta", "e.md", ["# Essay: Rivers", "1. source\\n2. delta"]),
}


class MoreTemplateTests(unittest.TestCase):
    def test_each_new_template_holds_its_parts(self):
        for name, (text, path, parts) in MORE.items():
            with self.subTest(name):
                made = steps(name, text, path)
                self.assertEqual(len(made), 1, made)
                for part in parts:
                    self.assertIn(part, made[0])

    def test_incomplete_input_is_refused(self):
        free_form = {"write_contacts_csv", "write_expense_csv", "write_habit_tracker"}  # any rows or habits will do
        for name in MORE.keys() - free_form:
            with self.subTest(name):
                path = MORE[name][1]
                self.assertIsNone(steps(name, "only one field", path))

    def test_the_cue_picks_the_template_for_a_shared_file_type(self):
        cases = {
            "Write a recipe to r.md": "write_recipe",
            "Write a cover letter to c.txt": "write_cover_letter",
            "Write a thank-you note to t.txt": "write_thank_you",
            "Write an apology to a.txt": "write_apology",
            "Write a birthday message to b.txt": "write_birthday_message",
            "Write an invitation to i.txt": "write_invitation",
            "Make a project plan in p.md": "write_project_plan",
            "Make a contacts list as c.csv": "write_contacts_csv",
            "Make an expense log as e.csv": "write_expense_csv",
            "Write study notes to s.md": "write_study_notes",
            "Write a bug report to b.md": "write_bug_report",
            "Write release notes to r.md": "write_release_notes",
            "Write a FAQ to f.md": "write_faq",
            "Write a glossary to g.md": "write_glossary",
            "Write book notes to n.md": "write_reading_notes",
            "Write a workout plan to w.md": "write_workout_plan",
            "Make a habit tracker in h.md": "write_habit_tracker",
            "Save config as d.yml": "write_yaml_file",
            "Save settings as d.ini": "write_ini_file",
            "Make a timeline in t.md": "write_timeline",
            "Write a decision log to d.md": "write_decision_log",
            "Write a retro to r.md": "write_retrospective",
            "Write OKRs to o.md": "write_okr",
            "Write a blog post to p.md": "write_blog_post",
            "Write an essay outline to e.md": "write_essay_outline",
        }
        for request, expected in cases.items():
            path = request.rsplit(" ", 1)[1]
            with self.subTest(expected):
                found = grounded({"workflow": "write_note", "app": "", "text": "x", "path": path}, request)
                self.assertEqual(found["workflow"], expected)


class ApplicationWorkflowTests(unittest.TestCase):
    def test_typed_documents(self):
        self.assertEqual(
            steps("write_lines_document", "Dear team; Thanks", "n.docx", "Word"),
            ["open Word", "type 'Dear team'", "press enter", "type 'Thanks'", "save it as n.docx"],
        )
        self.assertEqual(
            steps("write_report_document", "Sales; Up 5 percent", "r.docx", "Word"),
            [
                "open Word",
                "press ctrl+b",
                "type 'Sales'",
                "press ctrl+b",
                "press enter",
                "press enter",
                "type 'Up 5 percent'",
                "save it as r.docx",
            ],
        )
        letter = steps("write_letter_document", "Sam; Thanks; Ann", "l.docx", "Word")
        self.assertEqual(letter[:3], ["open Word", "type 'Dear Sam,'", "press enter"])
        self.assertEqual(letter[-1], "save it as l.docx")

    def test_spreadsheets(self):
        self.assertEqual(
            steps("make_table_spreadsheet", "Name,Score;Ann,90", "t.xlsx", "Excel"),
            [
                "open Excel",
                "type 'Name'",
                "press tab",
                "type 'Score'",
                "press enter",
                "type 'Ann'",
                "press tab",
                "type '90'",
                "press enter",
                "save it as t.xlsx",
            ],
        )
        total = steps("total_spreadsheet", "5, 10, 20", "s.xlsx", "Excel")
        self.assertIn("type '=SUM(A1:A3)'", total)

    def test_the_wrong_application_or_quotes_are_refused(self):
        self.assertIsNone(steps("write_lines_document", "a; b", "n.docx", "Excel"))
        self.assertIsNone(steps("write_lines_document", 'it\'s "odd"', "n.docx", "Word"))


class CueTests(unittest.TestCase):
    def pick(self, request, path, wrong="write_note"):
        return grounded({"workflow": wrong, "app": "", "text": "x", "path": path}, request)["workflow"]

    def test_a_word_in_the_request_picks_the_workflow_for_its_file_type(self):
        cases = {
            ("Make a shopping checklist as l.md", "l.md"): "write_checklist",
            ("Write bullet points to b.md", "b.md"): "write_bullet_list",
            ("Create a numbered agenda in a.md", "a.md"): "write_numbered_list",
            ("Create a markdown table in t.md", "t.md"): "write_markdown_table",
            ("Meeting notes for Monday in m.md", "m.md"): "write_meeting_notes",
            ("Add a journal entry to j.md", "j.md"): "write_journal_entry",
            ("Draft an email in e.txt", "e.txt"): "write_email_draft",
            ("Create a readme in r.md", "r.md"): "write_readme",
            ("Create an invoice in i.md", "i.md"): "write_invoice",
            ("Write a letter in l.txt", "l.txt"): "write_letter_file",
            ("List the pros and cons in p.md", "p.md"): "write_pros_and_cons",
            ("Write stand-up notes to s.md", "s.md"): "write_standup",
            ("Write a Word letter to l.docx", "l.docx"): "write_letter_document",
            ("Write a Word report with a title in r.docx", "r.docx"): "write_report_document",
            ("Write two lines in a Word document n.docx", "n.docx"): "write_lines_document",
            ("Put a table of scores in Excel as t.xlsx", "t.xlsx"): "make_table_spreadsheet",
            ("Put numbers in Excel with a total as s.xlsx", "s.xlsx"): "total_spreadsheet",
            ("Make a page index.html", "index.html"): "write_html_page",
            ("Save settings as config.json", "config.json"): "write_json_file",
            ("Make a CSV as data.csv", "data.csv"): "write_csv",
        }
        for (request, path), expected in cases.items():
            with self.subTest(expected):
                self.assertEqual(self.pick(request, path), expected)

    def test_plain_requests_keep_their_default_workflow(self):
        self.assertEqual(self.pick("Write a Word document that says hi as a.docx", "a.docx", "x"), "write_document")
        self.assertEqual(self.pick("Create a slide as a.pptx", "a.pptx", "x"), "make_slide")
        self.assertEqual(self.pick("Write 'hello' to a.txt", "a.txt"), "write_note")

    def test_the_catalogue_is_well_formed(self):
        self.assertGreaterEqual(len(WORKFLOWS), 30)
        for name, flow in WORKFLOWS.items():
            with self.subTest(name):
                self.assertIn("Slots", flow.description)
        call = Call(
            "1", "choose_workflow", {"workflow": "write_csv", "app": "File", "text": "a,b;c,d", "path": "x.csv"}
        )
        self.assertIsNotNone(build_steps(call))


if __name__ == "__main__":
    unittest.main()
