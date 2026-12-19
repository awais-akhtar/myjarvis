"""Always-on listening: with no wake word, only speech that is plainly a command is acted on."""
from .commands import match_command, strip_address
from .compose import compose_request
from .macro_commands import match_macro
from .timer_commands import match_timer
from .wake import after_wake

STOP_LISTENING = {"stop", "stop listening", "that's all", "that is all", "goodbye", "go to sleep"}


def wants_to_exit(transcript: str) -> bool:
    """Require an explicit reference to Jarvis to close the whole application."""
    return transcript.casefold().strip(" .!?") in {"exit jarvis", "quit jarvis", "close jarvis completely"}


def is_command(transcript: str, macro_names=()) -> bool:
    """Whether this speech is for Jarvis: it names Jarvis, or a rule recognises it as a command.

    Chat, television and background talk match no rule, so they are ignored instead of being sent to the model.
    """
    text = strip_address(transcript).strip(" .!?")
    if not text:
        return False
    if after_wake(transcript):
        return True
    return bool(match_command(text) or match_timer(text) or compose_request(text) or match_macro(text, macro_names))


def wants_to_stop(transcript: str) -> bool:
    return strip_address(transcript).lower().strip(" .!?") in STOP_LISTENING
