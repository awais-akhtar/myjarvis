"""Spoken commands of the skill packs, tried before the older rules.

Several of these phrases are narrower versions of ones the older rules claim ("find large files" is also a
file search), so the narrow reading has to be tried first.
"""
from ..models.types import Call
from .brain_commands import match_brain
from .daily_commands import match_daily
from .editing_commands import match_editing
from .files_commands import match_files
from .finder_commands import match_finder
from .language_commands import match_language
from .life_commands import match_life
from .media_commands import match_media
from .navigation_commands import match_navigation
from .repair_commands import match_repair
from .steering_commands import match_steering
from .system_commands import match_system
from .tab_commands import match_tabs
from .writing_commands import match_writing

# Writing and steering come first: they act on whatever the person is working in, as a follow-on order.
MATCHERS = (match_steering, match_writing, match_editing, match_language, match_tabs, match_brain, match_files,
            match_repair, match_system, match_life, match_media, match_finder, match_daily)


def match_skills(text: str) -> Call | None:
    for matcher in MATCHERS:
        if call := matcher(text):
            # "open this one" opens the file selected in Explorer; that older meaning stays.
            if call.name == "steer_this" and match_navigation(text):
                continue
            return call
    return None
