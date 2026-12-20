import threading
import unittest

from jarvis.agent.writing_commands import ACTIONS, match_writing
from jarvis.tools.writing import Writer, clean_reply


class Desk:
    """A fake desktop that records keystrokes."""

    def __init__(self, title="Untitled - Notepad"):
        self.window = {"handle": 1, "title": title}
        self.sent, self.erased, self.secret = [], [], ""

    def writer(self, compose=lambda prompt: "Teamwork matters.", **options):
        return Writer(compose, target=lambda: dict(self.window),
                      typer=lambda handle, text: self.sent.append(text),
                      press=lambda handle, key: self.sent.append(f"<{key}>"),
                      erase=lambda handle, count: self.erased.append(count),
                      refuse_if=lambda: self.secret, sleep=lambda seconds: None, **options)


PHRASES = [
    ("give two lines space", "blank_lines", {"count": 2}),  # as speech recognition writes it
    ("give a tap", "press_tab", {"count": 1}),
    ("write hello team", "write_text", {"text": "hello team"}),
    ("Okay, and then type Netflix.com please", "write_text", {"text": "Netflix.com"}),
    ("write I am watching movies.", "write_text", {"text": "I am watching movies"}),
    ('type "a report"', "write_text", {"text": "a report"}),
    ("write a first line saying hello team", "write_line", {"text": "hello team", "position": "first"}),
    ("can you write a new line saying bye", "write_line", {"text": "bye", "position": "new"}),
    ("write a first line in it", "write_line", {"text": "in it", "position": "first"}),
    ("new line", "new_line", {"count": 1}),
    ("next line", "new_line", {"count": 1}),
    ("give 2 new lines", "new_line", {"count": 2}),
    ("give two line space", "blank_lines", {"count": 2}),
    ("give 2-line space", "blank_lines", {"count": 2}),
    ("leave three blank lines", "blank_lines", {"count": 3}),
    ("give a tab", "press_tab", {"count": 1}),
    ("add 2 tabs", "press_tab", {"count": 2}),
    ("give a space", "add_space", {"count": 1}),
    ("start writing a paragraph about teamwork", "compose_text", {"kind": "paragraph", "topic": "teamwork"}),
    ("write 3 lines about cats", "compose_text", {"kind": "lines", "topic": "cats", "lines": 3}),
    ("write an email body about leave", "compose_text", {"kind": "email body", "topic": "leave"}),
    ("write a list of fruit", "compose_text", {"kind": "list", "topic": "fruit"}),
    ("write a list on fruit", "compose_text", {"kind": "list", "topic": "fruit"}),
    ("save it", "save_file", {}),
    ("please save the file", "save_file", {}),
    ("delete that", "delete_typed", {}),
    ("undo that typing", "delete_typed", {}),
]


def test_phrases(said, name, args):
    call = match_writing(said)
    assert call and (call.name, call.arguments) == (name, args)
    tool = Desk().writer().tools()[name]
    tool.validate(call.arguments)


OTHERS = [
    "write an email to a@b.com", "write a report about sales", "write a presentation on AI",
    "write me a document about dogs", "write an email about leave", "save it as notes.txt", "delete this",
    "undo that", "press tab", "new tab", "type hello into the search box", "write 5 in cell A1",
    "type 'hi' into Notepad", "write hello in notepad", "write to my journal that I slept",
    "create a note called a.txt saying hi", "type today's date", "open notepad", "write a letter", "start writing",
    "write him an email", "write her a message saying sorry",
]


def test_left_alone(said):
    assert match_writing(said) is None


def test_actions_are_the_tools():
    assert set(Desk().writer().tools()) == ACTIONS


def test_session_newlines_and_spacing():
    desk = Desk()
    writer = desk.writer()
    writer.write_line("hello team", "first")
    writer.blank_lines(2)
    writer.press_tab()
    writer.write_text("one")
    writer.write_text("two")
    writer.write_line("three")
    assert desk.sent == ["hello team", "<enter>", "<enter>", "<enter>", "<tab>", "one", " two", "<enter>", "three"]


def test_delete_that_only_in_the_same_document():
    desk = Desk()
    writer = desk.writer()
    writer.write_text("hello")
    desk.window["title"] = "other.txt - Notepad"
    assert not writer.delete_typed()["verified"] and not desk.erased
    desk.window["title"] = "*Untitled - Notepad"
    assert writer.delete_typed()["verified"] and desk.erased == [5]
    assert not writer.delete_typed()["verified"]


def test_password_box_is_refused():
    desk = Desk()
    desk.secret = "That is a password box; type it yourself."
    writer = desk.writer()
    assert writer.write_text("x")["say"] == desk.secret
    assert writer.compose_text("paragraph", "x")["say"] == desk.secret
    assert desk.sent == []


def test_compose_is_cleaned_and_typed_without_a_final_enter():
    desk = Desk()
    reply = "Sure! Here is your paragraph:\n\n**Team** work.\n* one\n"
    assert desk.writer(lambda prompt: reply).compose_text("list", "teamwork")["verified"]
    assert desk.sent == ["Team work.", "<enter>", "- one"]


def test_chat_windows_get_no_enter():
    desk = Desk("WhatsApp")
    desk.writer(lambda prompt: "a\nb").compose_text("paragraph", "x")
    assert desk.sent == ["a b"]


def test_model_failure_and_timeout_type_nothing():
    desk = Desk()

    def broken(prompt):
        raise RuntimeError("model offline")

    assert "model offline" in desk.writer(broken).compose_text("paragraph", "x")["say"]
    release = threading.Event()
    slow = desk.writer(lambda prompt: release.wait(5) and "late", timeout=0.05)
    assert "too long" in slow.compose_text("paragraph", "x")["say"]
    release.set()
    assert desk.sent == []


def test_typing_error_is_reported():
    def fail(handle, text):
        raise ValueError("The expected window is no longer active")

    writer = Writer(lambda p: "", target=lambda: {"handle": 1, "title": "x"}, typer=fail, refuse_if=lambda: "")
    assert not writer.write_text("hi")["verified"]
    assert not writer.delete_typed()["verified"]


def test_save():
    desk = Desk("*notes.txt - Notepad")
    writer = desk.writer()
    desk.window["title"] = "*notes.txt - Notepad"
    assert writer.save_file()["say"] == "I pressed save."
    dialog = desk.writer(popup=lambda handle: "Save as")
    assert "Save As" in dialog.save_file()["say"]


def test_clean_reply():
    assert clean_reply("<think>hm</think>```\n# Title\ntext\n```") == "Title\ntext"
    assert clean_reply('"Hello."') == "Hello."


def test_enter_is_never_pressed_in_a_chat_or_terminal():
    for title in ("WhatsApp", "Windows PowerShell", "ChatGPT - Google Chrome", "MINGW64:/d/work"):
        desk = Desk(title)
        writer = desk.writer()
        writer.write_text("hello")
        for result in (writer.new_line(), writer.blank_lines(1), writer.write_line("bye"),
                       writer.write_text("a\nb")):
            assert not result["verified"] and "Enter" in result["say"]
        assert desk.sent == ["hello"]
        assert writer.delete_typed()["verified"] and desk.erased == [5]  # nothing was typed since


def test_stop_while_the_model_writes_types_nothing():
    for reply in ("late", "One. Two"):
        desk, stop, release = Desk(), threading.Event(), threading.Event()

        def compose(prompt, on_text=None, stop=stop, release=release, reply=reply):
            stop.set()
            release.wait(5)
            return reply

        writer = desk.writer(compose, cancel_event=stop, timeout=3)
        writer._typer = lambda handle, text, *events, desk=desk: desk.sent.append(text)
        try:
            assert writer.compose_text("paragraph", "x")["say"] == "Stopped typing."
        finally:
            release.set()
        assert desk.sent == []


def _streamed(desk, partial, final, between=lambda: None, **options):
    """A writer whose model reports ``partial``, waits until it is typed, then returns ``final``."""
    typed = threading.Event()

    def stream(prompt, on_text):
        on_text(partial)
        typed.wait(3)
        between()
        return final() if callable(final) else final

    writer = desk.writer(stream=stream, timeout=5, **options)
    plain = writer._typer

    def typer(handle, text, *events):
        plain(handle, text)
        typed.set()

    writer._typer = typer
    return writer


def test_delete_after_an_interrupted_stream_erases_nothing_older():
    desk = Desk()

    def stopped():
        raise InterruptedError("Typing stopped")

    writer = _streamed(desk, "One. Two", "One. Two three.")
    writer.write_text("a long earlier sentence of mine")
    desk.sent.clear()
    writer._stream = lambda prompt, on_text: (on_text("One. Two"), threading.Event().wait(1), "x")[2]

    def typer(handle, text, *events):
        desk.sent.append(text)
        stopped()

    writer._typer = typer
    assert not writer.compose_text("paragraph", "x")["verified"]
    assert not writer.delete_typed()["verified"] and not desk.erased


def test_a_rewritten_stream_is_not_reported_as_complete():
    desk = Desk()
    result = _streamed(desk, '"One. Two', '"One. Two."').compose_text("paragraph", "x")
    assert not result["verified"] or desk.sent[-1].endswith("Two.")


def test_stream_stops_at_a_password_box():
    desk = Desk()

    def focus_password():
        desk.secret = "That is a password box; type it yourself."

    result = _streamed(desk, "One. Two", "One. Two three.", focus_password).compose_text("paragraph", "x")
    assert result["say"] == desk.secret and desk.sent == ["One."]


def load_tests(loader, tests, pattern):
    suite = unittest.TestSuite()
    for case in PHRASES:
        suite.addTest(unittest.FunctionTestCase(lambda case=case: test_phrases(*case), description=case[0]))
    for said in OTHERS:
        suite.addTest(unittest.FunctionTestCase(lambda said=said: test_left_alone(said), description=said))
    for function in (test_actions_are_the_tools, test_session_newlines_and_spacing,
                     test_delete_that_only_in_the_same_document, test_password_box_is_refused,
                     test_compose_is_cleaned_and_typed_without_a_final_enter, test_chat_windows_get_no_enter,
                     test_model_failure_and_timeout_type_nothing, test_typing_error_is_reported, test_save,
                     test_clean_reply, test_enter_is_never_pressed_in_a_chat_or_terminal,
                     test_stop_while_the_model_writes_types_nothing,
                     test_delete_after_an_interrupted_stream_erases_nothing_older,
                     test_a_rewritten_stream_is_not_reported_as_complete, test_stream_stops_at_a_password_box):
        suite.addTest(unittest.FunctionTestCase(function))
    return suite
