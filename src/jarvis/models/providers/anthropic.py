"""Anthropic Messages API adapter."""
import json

from ..http import post
from ..types import Call, Reply

MAX_TOKENS = 2048
API_VERSION = "2023-06-01"


def _image_block(part: dict) -> dict:
    media, data = part["image_url"]["url"].split(",", 1)
    return {"type": "image", "source": {
        "type": "base64", "media_type": media[5:].split(";")[0], "data": data}}


def _convert(messages: list[dict]) -> list[dict]:
    converted = []
    for message in messages:
        role = message["role"]
        if role == "system":
            continue
        if role == "tool":
            block = {"type": "tool_result", "tool_use_id": message["tool_call_id"],
                     "content": message["content"]}
            previous = converted[-1] if converted else None
            if previous and previous["role"] == "user" and isinstance(previous["content"], list):
                previous["content"].append(block)
            else:
                converted.append({"role": "user", "content": [block]})
        elif role == "assistant" and message.get("tool_calls"):
            blocks = [{"type": "text", "text": message["content"]}] if message["content"] else []
            blocks.extend({"type": "tool_use", "id": call["id"], "name": call["function"]["name"],
                           "input": json.loads(call["function"]["arguments"])}
                          for call in message["tool_calls"])
            converted.append({"role": "assistant", "content": blocks})
        elif role == "user" and isinstance(message["content"], list):
            converted.append({"role": "user", "content": [
                _image_block(part) for part in message["content"] if part["type"] == "image_url"]})
        else:
            converted.append({"role": role, "content": message["content"]})
    return converted


def complete(settings, messages: list[dict], tools: list[dict]) -> Reply:
    payload = {"model": settings.model, "max_tokens": MAX_TOKENS,
               "system": "\n".join(m["content"] for m in messages if m["role"] == "system"),
               "messages": _convert(messages)}
    if tools:
        payload["tools"] = [{"name": t["name"], "description": t["description"],
                             "input_schema": t["parameters"]} for t in tools]
    content = post(settings.base_url + "/messages",
                   {"x-api-key": settings.api_key, "anthropic-version": API_VERSION},
                   payload)["content"]
    return Reply("\n".join(b["text"] for b in content if b["type"] == "text"),
                 [Call(b["id"], b["name"], b["input"]) for b in content if b["type"] == "tool_use"])
