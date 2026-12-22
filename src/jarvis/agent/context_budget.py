"""Keep what is sent to a small local model inside its context window.

The window also holds the tool list, so both the offered tools and the conversation are trimmed. Cloud models have
room for everything and are left alone.
"""
import json
import re

from ..models import hardware

MAX_STORED_CHARS = 8000  # the most of one tool result or reply that is remembered
MIN_SHRUNK_CHARS = 600
CUT_MARK = " ...[cut to fit the model]"
IMAGE_TOKENS = 800
DIRECT_PROMPT_TOKENS = 6200  # an 8192 window less the reply and the protocol wording
OLLAMA_REPLY_TOKENS = 512
SCHEMA_SHARE = 0.55
# The tools a desktop request nearly always needs, offered whatever the wording.
CORE_TOOLS = ("list_windows", "active_window", "inspect_window", "window_action", "control_action",
              "input_action", "press_key", "open_app", "open_url", "read_screen", "run_command", "read_file",
              "write_file", "list_files", "system_info")
# Without these a desktop request cannot be done at all, so they are offered before anything the wording points to.
ESSENTIAL_TOOLS = CORE_TOOLS[:5]
# Words so common in tool names ("find_files", "word_frequency", "windows_updates") that matching them says nothing.
GENERIC_WORDS = frozenset({"find", "list", "add", "text", "number", "type", "word", "window", "file", "count", "check",
                           "info", "log", "show", "get", "set", "make", "read", "pick", "time", "date", "today",
                           "summary", "update", "help", "base", "case", "line", "task"})


def estimate(text: str) -> int:
    """A cautious token count: about three Latin characters to a token, one for every other character."""
    plain = sum(1 for char in text if char.isascii())
    return plain // 3 + (len(text) - plain) + 1


def prompt_limit(model) -> int | None:
    """How many prompt tokens the model can take, or None when it needs no trimming."""
    provider = getattr(getattr(model, "settings", None), "provider", None)
    if provider in ("llama", "qwen"):
        return DIRECT_PROMPT_TOKENS
    if provider == "ollama":
        return max(hardware.context_tokens() - OLLAMA_REPLY_TOKENS, 2000)
    return None


def capped(text: str, limit: int = MAX_STORED_CHARS) -> str:
    return text if len(text) <= limit else text[:limit - len(CUT_MARK)] + CUT_MARK


def _cost(message) -> int:
    content = message.get("content")
    tokens = IMAGE_TOKENS * len(content) if isinstance(content, list) else estimate(content or "")
    if message.get("tool_calls"):
        tokens += estimate(json.dumps(message["tool_calls"]))
    return tokens + 4


def select_tools(schemas: list, messages: list, budget: int, favoured=()) -> list:
    """The tools most likely to be wanted, within ``budget`` tokens and in their original order.

    ``favoured`` names tools another judge (the tool finder) already picked for this request."""
    sizes = [estimate(json.dumps(schema, separators=(",", ":"))) for schema in schemas]
    if sum(sizes) <= budget:
        return schemas
    asked = [m["content"] for m in messages if m.get("role") == "user" and isinstance(m.get("content"), str)]
    words = {word.rstrip("s") for word in re.findall(r"[a-z]{3,}", " ".join(asked[-2:]).lower())}
    used = {call["function"]["name"] for m in messages for call in m.get("tool_calls") or ()}

    def rank(index):
        name = schemas[index]["name"]
        named = {part.rstrip("s") for part in name.split("_")}
        if name not in CORE_TOOLS:
            named -= GENERIC_WORDS  # a core tool's own words are meaningful; an everyday tool's generic ones are not
        described = {w.rstrip("s") for w in re.findall(r"[a-z]{3,}", schemas[index].get("description", "").lower())}
        score = 3 * len(words & named) + len(words & described)
        core = CORE_TOOLS.index(name) if name in CORE_TOOLS else len(CORE_TOOLS)
        # Tools already called, the few every desktop request needs, those picked for the request, those its words
        # point to, then the rest of the core set, then whatever still fits.
        return (name not in used, name not in ESSENTIAL_TOOLS, name not in favoured, score < 3,
                core == len(CORE_TOOLS), -score, core, index)

    chosen, total = set(), 0
    for index in sorted(range(len(schemas)), key=rank):
        if total + sizes[index] <= budget:
            chosen.add(index)
            total += sizes[index]
    return [schema for index, schema in enumerate(schemas) if index in chosen]


def _drop_oldest(messages: list, start: int, stop: int) -> bool:
    """Remove the message at ``start``, with the tool results that belong to it, if it lies before ``stop``."""
    if start >= stop:
        return False
    del messages[start]
    while start < len(messages) and messages[start].get("role") == "tool":
        del messages[start]
    return True


def _last_request(messages: list) -> int:
    return next((i for i in range(len(messages) - 1, 0, -1)
                 if messages[i].get("role") == "user" and isinstance(messages[i].get("content"), str)), 1)


def fit_messages(messages: list, budget: int) -> list:
    """A copy that fits: old turns go first, then long results are shortened, then old tool rounds."""
    messages = list(messages)

    def over():
        return sum(map(_cost, messages)) > budget

    while over() and _drop_oldest(messages, 1, _last_request(messages)):
        pass
    while over():
        long = [i for i in range(1, len(messages)) if isinstance(messages[i].get("content"), str)
                and len(messages[i]["content"]) > MIN_SHRUNK_CHARS]
        if not long:
            break
        index = max(long, key=lambda i: len(messages[i]["content"]))
        content = messages[index]["content"]
        messages[index] = {**messages[index], "content": capped(content, max(MIN_SHRUNK_CHARS, len(content) // 2))}
    while over():
        rounds = [i for i, m in enumerate(messages) if m.get("tool_calls")]
        if len(rounds) < 2 or not _drop_oldest(messages, rounds[0], rounds[-1]):
            break
    return messages


def fit(model, messages: list, schemas: list, favoured=()) -> tuple[list, list]:
    """``messages`` and ``schemas`` cut down to what ``model`` can hold."""
    limit = prompt_limit(model)
    if limit is None:
        return messages, schemas
    schemas = select_tools(schemas, messages, int(limit * SCHEMA_SHARE), favoured)
    taken = estimate(json.dumps(schemas, separators=(",", ":"))) if schemas else 0
    return fit_messages(messages, limit - taken), schemas
