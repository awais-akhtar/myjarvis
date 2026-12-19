"""OpenAI chat-completions adapter, also used by compatible servers."""
import json

from ..http import post
from ..types import Call, Reply, require_arguments


def function_tools(tools: list[dict]) -> list[dict]:
    return [{"type": "function", "function": tool} for tool in tools]


def complete(settings, messages: list[dict], tools: list[dict]) -> Reply:
    headers = {"Authorization": f"Bearer {settings.api_key}"} if settings.api_key else {}
    payload = {"model": settings.model, "messages": messages}
    if tools:
        payload["tools"] = function_tools(tools)
    message = post(settings.base_url + "/chat/completions", headers, payload)["choices"][0]["message"]
    calls = [Call(item["id"], item["function"]["name"],
                  require_arguments(json.loads(item["function"]["arguments"])))
             for item in message.get("tool_calls") or []]
    return Reply(message.get("content") or "", calls)
