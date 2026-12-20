"""One entry point for the spoken commands of the optional strengths, tried in a fixed order."""
from ..models.types import Call
from .activity_commands import match_activity
from .clipboard_commands import match_clipboard
from .dictation_commands import match_dictation
from .doc_search_commands import match_doc_search
from .home_commands import match_home
from .mcp_commands import match_mcp
from .page_commands import match_page
from .permission_commands import match_permission
from .planner_commands import match_planner
from .proactive_commands import match_proactive
from .screen_memory_commands import match_screen_memory
from .selfcheck_commands import match_selfcheck
from .sight_commands import match_sight
from .voice_commands import match_voice

EARLY = (match_voice, match_selfcheck, match_dictation, match_permission, match_activity, match_proactive,
         match_screen_memory, match_clipboard, match_planner, match_doc_search, match_page, match_sight)
# Smart-home and plug-in phrases are broad ("turn on ..."), so they only run after the core device commands.
LATE = (match_home, match_mcp)


def match_extras(text: str) -> Call | None:
    return _first(EARLY, text)


def match_extras_late(text: str) -> Call | None:
    return _first(LATE, text)


def _first(matchers, text):
    for matcher in matchers:
        if call := matcher(text):
            return call
    return None
