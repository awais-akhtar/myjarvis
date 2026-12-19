"""Compare local models on choosing a workflow for voice-style requests.

Each request has one correct outcome: the exact steps the workflow should produce, or no workflow at all.
A model passes a case only when the steps match exactly, so a right workflow with a wrong slot still fails.
Usage: python workflow_selection.py provider:model [provider:model ...]
"""
import sys
import time
from dataclasses import replace

from jarvis.agent.workflows import choose_workflow
from jarvis.app.factory import create_agent
from jarvis.config import Settings

DOC = lambda text, path: ["open Word", f"type '{text}'", f"save it as {path}"]  # noqa: E731
CASES = [
    ("Make me a Word document that says 'Meeting at noon' and keep a copy as notes/meeting.docx",
     DOC("Meeting at noon", "notes/meeting.docx")),
    ("write 'Call the bank on Monday' in word and save it as todo.docx", DOC("Call the bank on Monday", "todo.docx")),
    ("I need a document with the words 'Dear team, welcome aboard' saved as letters/welcome.docx",
     DOC("Dear team, welcome aboard", "letters/welcome.docx")),
    ("create a Word file called plan.docx containing 'Phase one starts today'",
     DOC("Phase one starts today", "plan.docx")),
    ("Jarvis, put 'Buy milk' into a new Word page and store it as shopping.docx", DOC("Buy milk", "shopping.docx")),
    ("Put the values 'Alpha, Beta, Gamma' in a new Excel workbook and keep it as data/list.xlsx",
     ["open Excel", "type 'Alpha'", "press enter", "type 'Beta'", "press enter", "type 'Gamma'", "press enter",
      "save it as data/list.xlsx"]),
    ("make a spreadsheet with 'Rent, Food' down the first column and save it as budget.xlsx",
     ["open Excel", "type 'Rent'", "press enter", "type 'Food'", "press enter", "save it as budget.xlsx"]),
    ("excel sheet with the items 'Pens, Paper' please, name it supplies.xlsx",
     ["open Excel", "type 'Pens'", "press enter", "type 'Paper'", "press enter", "save it as supplies.xlsx"]),
    ("start a workbook listing 'Mon, Tue, Wed' and keep it as days.xlsx",
     ["open Excel", "type 'Mon'", "press enter", "type 'Tue'", "press enter", "type 'Wed'", "press enter",
      "save it as days.xlsx"]),
    ("Create a PowerPoint slide titled 'Quarterly review' and keep it as decks/q1.pptx",
     ["open PowerPoint", "press ctrl+enter", "type 'Quarterly review'", "press escape", "save it as decks/q1.pptx"]),
    ("make a presentation whose title is 'Launch plan' and save it as launch.pptx",
     ["open PowerPoint", "press ctrl+enter", "type 'Launch plan'", "press escape", "save it as launch.pptx"]),
    ("new powerpoint with the heading 'Team update', store it as update.pptx",
     ["open PowerPoint", "press ctrl+enter", "type 'Team update'", "press escape", "save it as update.pptx"]),
    ("Copy the words on https://example.com/docs into a notes file called web/docs.txt",
     ["save the text of https://example.com/docs as web/docs.txt"]),
    ("grab the text from https://example.org/about and keep it in about.txt",
     ["save the text of https://example.org/about as about.txt"]),
    ("I want what's written on https://example.net/news saved to news.md",
     ["save the text of https://example.net/news as news.md"]),
    ("Look up solar panels on the web and keep the results in research/solar.txt",
     ["save the text of https://duckduckgo.com/html/?q=solar+panels as research/solar.txt"]),
    ("search the internet for best pasta recipes and store the results in pasta.txt",
     ["save the text of https://duckduckgo.com/html/?q=best+pasta+recipes as pasta.txt"]),
    ("google electric bikes for me and write the results to bikes.txt",
     ["save the text of https://duckduckgo.com/html/?q=electric+bikes as bikes.txt"]),
    ("I'd like a PDF that says 'Invoice paid in full', call it receipt.pdf",
     ["make a pdf receipt.pdf saying 'Invoice paid in full'"]),
    ("put 'Office closed Friday' into a pdf named notice.pdf", ["make a pdf notice.pdf saying 'Office closed Friday'"]),
    ("jot down 'ring the dentist' for me in reminders.txt", ["create a note reminders.txt saying 'ring the dentist'"]),
    ("take a note that says 'wifi guy comes at 3' and keep it in home.md",
     ["create a note home.md saying 'wifi guy comes at 3'"]),
    ("What's the weather like today?", None),
    ("Tell me a joke", None),
    ("what time is it in Tokyo", None),
    ("Explain how photosynthesis works", None),
    ("How many days until Christmas?", None),
]


def evaluate(spec):
    provider, _, model = spec.partition(":")
    settings = replace(Settings.load(), provider=provider, **({"model": model} if model else {}),
                       base_url="http://localhost:11434" if provider == "ollama" else "")
    agent = create_agent(settings, lambda *_: False)
    passed, failures, started = 0, [], time.monotonic()
    for request, expected in CASES:
        try:
            steps = choose_workflow(agent, request)
            actual = [s.goal for s in steps] if steps else None
        except Exception as exc:  # noqa: BLE001 - a model error is a failed case, not a crash
            actual = f"error: {str(exc)[:80]}"
        if actual == expected:
            passed += 1
        else:
            failures.append((request, expected, actual))
    return passed, failures, time.monotonic() - started


def main():
    for spec in sys.argv[1:]:
        passed, failures, seconds = evaluate(spec)
        print(f"RESULT {spec}: {passed}/{len(CASES)} correct in {seconds:.0f}s", flush=True)
        for request, expected, actual in failures:
            print(f"  MISS {request[:70]!r}\n       expected {expected}\n       got      {actual}", flush=True)


if __name__ == "__main__":
    main()
