"""Spoken commands of the skill packs, tried before the older rules.

Several of these phrases are narrower versions of ones the older rules claim ("find large files" is also a
file search), so the narrow reading has to be tried first.
"""
from ..models.types import Call
from .brain_commands import match_brain
from .files_commands import match_files
from .life_commands import match_life
from .media_commands import match_media
from .navigation_commands import match_navigation
from .steering_commands import match_steering
from .system_commands import match_system
from .writing_commands import match_writing

# Writing and steering come first: they act on whatever the person is working in, as a follow-on order.
MATCHERS = (match_steering, match_writing, match_brain, match_files, match_system, match_life, match_media)


def match_skills(text: str) -> Call | None:
    for matcher in MATCHERS:
        if call := matcher(text):
            # "open this one" opens the file selected in Explorer; that older meaning stays.
            if call.name == "steer_this" and match_navigation(text):
                continue
            return call
    return None
