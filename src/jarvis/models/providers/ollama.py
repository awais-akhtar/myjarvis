"""Ollama native chat adapter."""
import json
import os
from uuid import uuid4

from .. import hardware
from ..http import post, stream_lines
from ..protocol import normalize_model_name, parse_text_calls
from ..types import Call, Reply, require_arguments
from .openai_compatible import function_tools

OUTPUT_TOKENS = 512
KEEP_ALIVE = os.getenv("JARVIS_KEEP_ALIVE", "20m")  # reloading the model costs about ten seconds


def _options() -> dict:
    options = {"num_ctx": hardware.context_tokens(), "num_predict": OUTPUT_TOKENS,
               "num_thread": hardware.cpu_threads(), "num_batch": hardware.batch_size(),
               "temperature": 0.35, "top_p": 0.9, "use_mmap": True, "use_mlock": False}
    if os.getenv("JARVIS_OLLAMA_CPU") == "1":
        options["num_gpu"] = 0
    return options


def _convert(messages: list[dict]) -> list[dict]:
    converted = []
    tool_names = {}
    for message in messages:
        item = {"role": message["role"], "content": message["content"]}
        if isinstance(item["content"], list):
            item["images"] = [part["image_url"]["url"].split(",", 1)[1]
                              for part in item["content"] if part["type"] == "image_url"]
            item["content"] = ""
        if message.get("tool_calls"):
            item["tool_calls"] = []
            for call in message["tool_calls"]:
                function = call["function"]
                tool_names[call["id"]] = function["name"]
                item["tool_calls"].append({"function": {
                    "name": function["name"], "arguments": json.loads(function["arguments"])}})
        if message["role"] == "tool":
            item["tool_name"] = tool_names.get(message["tool_call_id"], "")
        converted.append(item)
    return converted


def complete(settings, messages: list[dict], tools: list[dict], on_delta=None) -> Reply:
    """``on_delta`` hears a plain answer as it is written; replies that may call tools are read whole."""
    payload = {"model": normalize_model_name(settings.model), "messages": _convert(messages),
               "stream": False, "keep_alive": KEEP_ALIVE, "options": _options()}
    if tools:
        payload["tools"] = function_tools(tools)
    headers = {"Authorization": f"Bearer {settings.api_key}"} if settings.api_key else {}
    url = settings.base_url.removesuffix("/v1") + "/api/chat"
    if on_delta and not tools:
        return Reply(stream_lines(url, headers, payload, on_delta), [])
    message = post(url, headers, payload)["message"]
    calls = [Call(call.get("id") or uuid4().hex, call["function"]["name"],
                  require_arguments(call["function"].get("arguments", {})))
             for call in message.get("tool_calls") or []]
    if not calls:
        # Small models sometimes emit a tool request as plain text.
        text_calls = parse_text_calls(message.get("content") or "", {t["name"] for t in tools})
        if text_calls:
            return Reply("", [Call(uuid4().hex, name, args) for name, args in text_calls])
    return Reply(message.get("content") or "", calls)


def choose(settings, messages: list[dict], schema: dict) -> str:
    """One short answer held to ``schema``, at temperature 0 so the same order is read the same way."""
    payload = {"model": normalize_model_name(settings.model), "messages": _convert(messages), "stream": False,
               "format": schema, "keep_alive": KEEP_ALIVE, "options": {**_options(), "temperature": 0.0,
                                                                        "num_predict": 120}}
    headers = {"Authorization": f"Bearer {settings.api_key}"} if settings.api_key else {}
    url = settings.base_url.removesuffix("/v1") + "/api/chat"
    return post(url, headers, payload)["message"].get("content") or ""


def warm_up(settings) -> None:
    """Load the model before the first order, so that order does not wait for it."""
    payload = {"model": normalize_model_name(settings.model), "messages": [], "keep_alive": KEEP_ALIVE,
               "options": _options()}
    post(settings.base_url.removesuffix("/v1") + "/api/chat", {}, payload)
