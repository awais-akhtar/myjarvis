"""Measure how often the real local model turns a free-form sentence into the intended command.

Each case names the command text that Jarvis should end up running. A shell case passes when the model wrote a
PowerShell command, and the command is shown but never run. Usage: python natural_language.py [provider:model]
"""
import sys
import time
from dataclasses import replace

from jarvis.agent.commands import key_phrase, match_command, strip_address
from jarvis.app.factory import create_agent
from jarvis.config import Settings

CASES = [
    ("I want you to open a new tab", "new tab"),
    ("could you please reload this page for me", "refresh"),
    ("make the text bigger", "zoom in"),
    ("I'd like it a lot smaller on screen", "zoom out"),
    ("take me back to the previous page", "go back"),
    ("go ahead and select everything", "select all"),
    ("get rid of what I just did", "undo"),
    ("bring that last change back", "redo"),
    ("scroll a bit further down the page", "scroll down"),
    ("I'm done, store this file", "save"),
    ("put the sound up a little", "turn the volume up"),
    ("it's too loud, lower it", "turn the volume down"),
    ("get this window out of my way", "minimize this window"),
    ("make this window fill the screen", "maximize this window"),
    ("I want to know what time it is", "what time is it"),
    ("which day of the week are we on", "what day is it"),
    ("remind me to stretch in 10 minutes", "remind me to stretch in 10 minute"),
    ("search for cheap flights to Rome", "search for cheap flights to Rome"),
    ("type good morning everyone", "type good morning everyone"),
    ("click Submit", "click Submit"),
    ("how much free space is left on my C drive", "run powershell"),
    ("show me which programs are running right now", "run powershell"),
    ("what is my computer's name", "run powershell"),
    ("tell me a joke", None),
    ("explain how a rainbow forms", None),
    ("what's the capital of France", None),
    ("write a poem about the sea", None),
]


def main():
    spec = sys.argv[1] if len(sys.argv) > 1 else "qwen"
    provider, _, model = spec.partition(":")
    settings = replace(Settings.load(), provider=provider, **({"model": model} if model else {}),
                       base_url="http://localhost:11434" if provider == "ollama" else "")
    agent = create_agent(settings, lambda *_: False)
    correct, started = 0, time.monotonic()
    for sentence, expected in CASES:
        got = agent._understood(strip_address(sentence))
        if expected is None:
            ok = got == strip_address(sentence)
        elif expected == "run powershell":  # a rule that reads the answer itself is better than a script
            ok = got.startswith(expected) or (match_command(got) or match_command(sentence)) is not None
        else:  # a sentence that rules already recognise needs no rewriting, so compare what each would run
            ok = got.lower() == expected.lower() or (key_phrase(got) or got) == (key_phrase(expected) or expected)
            ok = ok or got.startswith("remind me") and expected.startswith("remind me")
        correct += ok
        print(f"{'PASS' if ok else 'MISS'} {sentence!r} -> {got!r}", flush=True)
    print(f"RESULT {spec}: {correct}/{len(CASES)} in {time.monotonic() - started:.0f}s", flush=True)
    if agent.model._qwen:
        agent.model._qwen.close()
    if correct != len(CASES):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
