"""Routines, website lookups, the system report and addressing an application by name."""
import unittest
from datetime import datetime
from unittest.mock import patch

from jarvis.agent.commands import (
    SPOKEN_KEYS,
    app_target,
    match_command,
    match_front_command,
    match_window_command,
    resolve_app,
)
from jarvis.agent.routines import _MODES, ROUTINES, routine_steps
from jarvis.tools import system
from jarvis.tools.keys import KEY_SEQUENCES

NOW = datetime(2026, 12, 17, 9, 30).astimezone()
WINDOWS = [{"title": "Untitled - Notepad", "handle": 11}, {"title": "Budget - Excel", "handle": 22},
           {"title": "Docs - Microsoft Edge", "handle": 33}, {"title": "Notes - Notepad", "handle": 44}]


class RoutineTests(unittest.TestCase):
    def test_routines_expand_to_ordinary_steps(self):
        cases = {
            "make a backup of report.docx": ["create a folder backups", "copy report.docx to backups"],
            "back up notes.md": ["create a folder backups", "copy notes.md to backups"],
            "archive old.txt": ["create a folder archive", "move old.txt to archive"],
            "open a scratchpad": ["open notepad", "press ctrl+n"],
            "paste my clipboard into notepad": ["open notepad", "press ctrl+n", "press ctrl+v"],
            "screenshot and note it": ["take a screenshot", "add to my notes: screenshot taken at 09:30"],
            "clean slate": ["clear the clipboard", "show desktop"],
            "focus mode": ["minimize all windows", "open notepad", "press ctrl+n"],
            "i'm leaving my desk": ["clear the clipboard", "lock the computer"],
            "start a new project called Atlas": ["create a folder Atlas", "create a folder Atlas/docs",
                                                 "create a folder Atlas/src",
                                                 "create a note Atlas/README.md saying '# Atlas'"],
            "set up notes for Physics": ["create a folder Physics",
                                         "create a note Physics/notes.md saying '# Physics notes'"],
        }
        for text, steps in cases.items():
            with self.subTest(text):
                self.assertEqual(routine_steps(text, NOW), steps)

    def test_journal_and_review_use_the_date(self):
        journal = routine_steps("start a daily journal", NOW)
        self.assertEqual(journal, ["create a note journal-2026-12-17-0930.md saying '# Thursday, 17 December 2026'",
                                   "open journal-2026-12-17-0930.md"])
        self.assertTrue(routine_steps("start a weekly review", NOW)[1].startswith("open review-2026-W51"))

    def test_dated_file_routines_create_then_open_the_same_file(self):
        cases = {
            "start meeting notes for Budget Review": "meeting-2026-12-17-budget-review.md",
            "start a reading list": "reading-list-2026-12.md", "create a daily to-do list": "todo-2026-12-17.md",
            "start a shopping list": "shopping-2026-12-17.md", "start stand-up notes": "standup-2026-12-17.md",
            "start a gratitude journal": "gratitude-2026-12-17.md", "start a goals list": "goals-2026-12-17.md",
        }
        for text, name in cases.items():
            with self.subTest(text):
                create, opened = routine_steps(text, NOW)
                self.assertTrue(create.startswith(f"create a note {name} saying '#"))
                self.assertEqual(opened, f"open {name}")
                self.assertTrue(match_command(create) and match_command(opened))
        self.assertEqual(routine_steps("rename a.txt to b.txt and open it", NOW),
                         ["rename a.txt to b.txt", "open b.txt"])

    def test_blank_document_routines_name_a_dated_file_and_open_it(self):
        cases = {
            "start a bug report for login page": "bug-2026-12-17-login-page.md",
            "create a recipe for lentil soup": "recipe-2026-12-17-lentil-soup.md",
            "start study notes for Physics": "study-2026-12-17-physics.md",
            "start a project plan for Atlas": "plan-2026-12-17-atlas.md",
            "start release notes for 2.1": "release-2026-12-17-2-1.md",
            "start a blog post about tea": "post-2026-12-17-tea.md",
            "start an essay outline on rivers": "essay-2026-12-17-rivers.md",
            "start book notes for Dune": "book-2026-12-17-dune.md",
            "start a retrospective": "retro-2026-12-17.md",
            "start an okr for Q1": "okr-2026-12-17-q1.md",
            "start a decision log for hosting": "decision-2026-12-17-hosting.md",
            "start a timeline for the launch": "timeline-2026-12-17-the-launch.md",
            "start a faq for onboarding": "faq-2026-12-17-onboarding.md",
            "start a glossary for finance": "glossary-2026-12-17-finance.md",
            "start a workout log": "workout-2026-12-17.md",
            "start an expense log": "expenses-2026-12-17.csv",
            "start a contacts file": "contacts-2026-12-17.csv",
            "start a habit tracker": "habits-2026-12-17.md",
            "start a weekly plan": "week-2026-12-17.md",
            "start a daily log": "log-2026-12-17.md",
        }
        for text, name in cases.items():
            with self.subTest(text):
                create, opened = routine_steps(text, NOW)
                self.assertTrue(create.startswith(f"create a note {name} saying '"), create[:80])
                self.assertEqual(opened, f"open {name}")
                self.assertTrue(match_command(create) and match_command(opened))

    def test_ordinary_sentences_are_not_routines(self):
        for text in ("open notepad", "back up my feelings", "archive", "start a project", "what is focus"):
            with self.subTest(text):
                self.assertIsNone(routine_steps(text, NOW))
        self.assertGreaterEqual(len(ROUTINES), 40)

    def test_every_step_of_every_routine_is_a_known_command(self):
        for text in ("make a backup of a.txt", "archive a.txt", "open a scratchpad", "focus mode", "clean slate",
                     "screenshot and note it", "start a new project called Atlas", "set up notes for Physics",
                     "start a daily journal", "paste my clipboard into notepad", "lock up"):
            for step in routine_steps(text, NOW):
                with self.subTest(step):
                    known = match_command(step) or match_window_command(step, 1) or match_front_command(step, 1)
                    self.assertTrue(known)


class ModeTests(unittest.TestCase):
    def test_every_mode_expands_to_steps_that_the_command_matcher_understands(self):
        for name, steps in _MODES.items():
            with self.subTest(name):
                for phrase in (f"{name} mode", f"start {name} mode", f"turn on the {name} mode",
                               f"switch to {name} mode"):
                    self.assertEqual(routine_steps(phrase, NOW), steps, phrase)
                for step in steps:
                    self.assertTrue(match_command(step) or match_front_command(step, 1), step)

    def test_mode_words_in_other_sentences_are_not_routines(self):
        for text in ("what is dim mode in a game", "the night mode setting is broken", "mode"):
            with self.subTest(text):
                self.assertIsNone(routine_steps(text, NOW))

    def test_there_are_at_least_twenty_modes(self):
        self.assertGreaterEqual(len(_MODES), 20)

    def test_switching_to_a_mode_is_not_addressed_to_an_application(self):
        self.assertIsNone(app_target("switch to night mode"))


class WebLookupTests(unittest.TestCase):
    def url(self, text):
        call = match_command(text)
        return call.arguments["url"] if call and call.name == "open_url" else None

    def test_site_searches_encode_the_words(self):
        self.assertEqual(self.url("search youtube for lofi music"),
                         "https://www.youtube.com/results?search_query=lofi+music")
        self.assertEqual(self.url("look up black holes on wikipedia"),
                         "https://en.wikipedia.org/w/index.php?search=black+holes")
        self.assertEqual(self.url("find laptop stands on amazon"), "https://www.amazon.com/s?k=laptop+stands")
        self.assertEqual(self.url("play jazz on youtube"), "https://www.youtube.com/results?search_query=jazz")
        self.assertEqual(self.url("search stack overflow for python sort"),
                         "https://stackoverflow.com/search?q=python+sort")

    def test_directions_translation_definitions_and_weather(self):
        self.assertIn("destination=Lahore+Fort", self.url("directions to Lahore Fort"))
        self.assertEqual(self.url("translate good morning to french"),
                         "https://translate.google.com/?sl=auto&tl=fr&text=good+morning&op=translate")
        # Words and weather are answered in the reply (and spoken) instead of opening a web page.
        self.assertIsNone(self.url("define serendipity"))
        self.assertIsNone(self.url("weather in Karachi"))

    def test_unsafe_or_empty_queries_and_a_generic_search_are_left_alone(self):
        self.assertIsNone(self.url("translate hello to klingon"))
        self.assertEqual(self.url("search for cheap flights"), "https://duckduckgo.com/?q=cheap+flights")
        self.assertNotIn("youtube.com", self.url("search youtube for " + "x" * 300) or "")


class SystemReportTests(unittest.TestCase):
    def test_a_failing_reading_is_skipped(self):
        def fake(topic):
            if topic == "cpu":
                raise RuntimeError("no cpu data")
            return {"say": f"{topic} ok"}
        with patch.object(system, "system_info", fake):
            report = system.system_report()
        self.assertEqual(report["say"], "battery ok | memory ok | disk ok | uptime ok | internet ok")

    def test_the_command_routes_to_the_report(self):
        for text in ("system report", "health check", "how is my computer doing", "check my pc"):
            self.assertEqual(match_command(text).name, "system_report")


class AppControlTests(unittest.TestCase):
    def test_apps_can_be_switched_to_snapped_and_restored_by_name(self):
        cases = {
            "switch to Excel": ("Excel", "focus it", True), "focus Word": ("Word", "focus it", True),
            "bring up Calculator": ("Calculator", "focus it", True), "show Paint": ("Paint", "focus it", True),
            "restore Notepad": ("Notepad", "restore it", True), "snap Notepad left": ("Notepad", "snap it left", True),
            "put Word to the right": ("Word", "snap it right", True),
            "type hello into Notepad": ("Notepad", "type hello", False),
        }
        for text, expected in cases.items():
            with self.subTest(text):
                self.assertEqual(app_target(text), expected)

    def test_window_commands_focus_restore_and_bring_forward(self):
        for text, action in (("focus it", "focus"), ("switch to it", "focus"), ("bring it to the front", "focus"),
                             ("restore it", "restore"), ("minimize it", "minimize"), ("maximize it", "maximize")):
            with self.subTest(text):
                call = match_window_command(text, 7)
                self.assertEqual((call.name, call.arguments), ("window_action", {"handle": 7, "action": action}))

    def test_pronouns_and_places_are_not_application_names(self):
        for text in ("show my notes", "go to the desktop", "switch to it", "show the page", "focus this"):
            with self.subTest(text):
                self.assertIsNone(app_target(text))


SHORTCUTS = {
    "page up": "pageup", "scroll up": "pageup", "scroll to the top": "ctrl+home", "scroll to the bottom": "ctrl+end",
    "go to the end of the line": "end", "go to the start of the line": "home", "go to line": "ctrl+g",
    "go to cell": "ctrl+g", "select to the end": "ctrl+shift+end", "select to the start": "ctrl+shift+home",
    "help": "f1", "show the context menu": "shift+f10", "show properties": "alt+enter", "new folder": "ctrl+shift+n",
    "next monitor": "win+shift+right", "previous monitor": "win+shift+left", "cancel": "escape",
    "spell check": "f7", "insert a link": "ctrl+k", "align left": "ctrl+l", "align center": "ctrl+e",
    "align right": "ctrl+r", "justify": "ctrl+j", "bigger font": "ctrl+]", "smaller font": "ctrl+[",
    "find and replace": "ctrl+h", "print preview": "ctrl+p", "zoom to 100 percent": "ctrl+0",
    "select column": "ctrl+space", "select row": "shift+space", "next sheet": "ctrl+pagedown",
    "previous sheet": "ctrl+pageup", "format cells": "ctrl+1", "fill down": "ctrl+d", "fill right": "ctrl+r",
    "autosum": "alt+equals", "start the slideshow": "f5", "slideshow from here": "shift+f5", "new slide": "ctrl+m",
}


class ShortcutTests(unittest.TestCase):
    def test_each_spoken_shortcut_presses_its_key(self):
        for text, key in SHORTCUTS.items():
            with self.subTest(text):
                call = match_window_command(text, 7)
                self.assertEqual((call.name, call.arguments), ("press_key", {"handle": 7, "key": key}))

    def test_every_spoken_key_is_a_key_the_tool_can_press(self):
        self.assertEqual({k: v for k, v in SPOKEN_KEYS.items() if v not in KEY_SEQUENCES}, {})

    def test_shortcuts_can_be_addressed_to_an_application(self):
        cases = {"next sheet in Excel": "Excel", "align center in Word": "Word", "scroll up in Notepad": "Notepad",
                 "start the slideshow in PowerPoint": "PowerPoint", "find and replace in Word": "Word"}
        for text, app in cases.items():
            with self.subTest(text):
                self.assertEqual(app_target(text)[0], app)

    def test_ordinary_sentences_with_in_are_not_application_commands(self):
        for text in ("play music on youtube", "search for tea in google", "what is the time in Tokyo"):
            with self.subTest(text):
                self.assertIsNone(app_target(text))

    def test_up_is_still_ignored_as_filler_elsewhere(self):
        self.assertEqual(match_window_command("open up a new tab", 7).arguments["key"], "ctrl+t")


class AppAddressingTests(unittest.TestCase):
    def test_phrases_are_split_into_application_and_command(self):
        self.assertEqual(app_target("click Save in Notepad"), ("Notepad", "click Save", False))
        self.assertEqual(app_target("In Excel, click File"), ("Excel", "click File", False))
        self.assertEqual(app_target("type 'hello' in the Notepad app"), ("Notepad", "type 'hello'", False))
        self.assertEqual(app_target("close notepad"), ("notepad", "close it", True))
        self.assertEqual(app_target("minimize the Edge window"), ("Edge", "minimize it", False))
        self.assertEqual(app_target("what's in Excel"), ("Excel", "inspect it", True))

    def test_other_sentences_are_not_addressed_to_an_application(self):
        for text in ("close tab", "close this window", "click Save", "read my notes", "in window 5, click Save",
                     "what's in it", "show desktop"):
            with self.subTest(text):
                self.assertIsNone(app_target(text))

    def test_a_name_resolves_to_one_window(self):
        self.assertEqual(resolve_app("Excel", WINDOWS), 22)
        self.assertEqual(resolve_app("edge", WINDOWS), 33)  # loose match, only one window has it
        self.assertEqual(resolve_app("Untitled - Notepad", WINDOWS), 11)

    def test_ambiguous_missing_and_generic_names_resolve_to_nothing(self):
        self.assertIsNone(resolve_app("Notepad", WINDOWS))  # two Notepad windows: the user must be specific
        self.assertIsNone(resolve_app("Word", WINDOWS))
        self.assertIsNone(resolve_app("tab", WINDOWS))
        self.assertIsNone(resolve_app("edge", WINDOWS, exact=True))  # a bare "close edge" needs an exact title

    def test_inspect_is_a_window_command(self):
        call = match_window_command("inspect it", 22)
        self.assertEqual((call.name, call.arguments), ("inspect_window", {"handle": 22}))


if __name__ == "__main__":
    unittest.main()
