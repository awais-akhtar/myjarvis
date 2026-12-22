"""The kinds of trouble Jarvis can diagnose and repair, in the order their wording is checked.

More specific wording goes first: "my computer is slow" must not be read as a program called "computer". The older
recovery kinds in ``repair.py`` (a program that will not open, a frozen window, sound, brightness, radios, printers
and a browser error page) are matched before any of these.
"""
from ..diagnosis import Playbook, classify
from . import app_load, microphone, network, slow_pc, storage

PLAYBOOKS: tuple[Playbook, ...] = (slow_pc.PLAYBOOK, storage.PLAYBOOK, microphone.PLAYBOOK, network.PLAYBOOK,
                                   app_load.PLAYBOOK)
BY_KEY = {playbook.key: playbook for playbook in PLAYBOOKS}


def find(goal: str):
    """(playbook, subject) for what was said, or None when no playbook claims it."""
    return classify(PLAYBOOKS, goal)
