"""JSON tool-request protocol for local models, and Ollama model-name aliases.

Model-name normalization is adapted from OpenAgent (MIT).
"""
import ast
import json
import re
from uuid import uuid4

from .types import Call, Reply


def format_messages(messages, tools):
    protocol = ('Return one JSON object. For a final response use '
                '{"action":"answer","text":"response"}. ')
    if tools:
        protocol += ('For a tool use {"action":"tool_name","arguments":{}}. '
                     'Use only the provided tools and their schemas. The workspace root is ".". '
                     'Inspect and verify actions. Screenshot coordinates are pixels in the reported image size.\n'
                     "Available tools: " + json.dumps(tools, separators=(",", ":")))
    else:
        protocol += "No tools are available. Answer the user directly."
    instructions = "\n".join(m["content"] for m in messages if m["role"] == "system")
    formatted = [{"role": "system", "content": protocol + "\n" + instructions}]
    for message in messages:
        if message["role"] == "system":
            continue
        content = message.get("content") or ""
        if message.get("tool_calls"):
            content += "\nTool request: " + json.dumps(message["tool_calls"])
        role = message["role"]
        if role == "tool":
            role, content = "user", "Tool result: " + content
        formatted.append({"role": role, "content": content})
    return formatted


def decode_reply(content, tools):
    try:
        data = json.loads(content)
    except (ValueError, TypeError) as exc:
        raise RuntimeError("Local model returned invalid JSON") from exc
    if isinstance(data, dict) and "action" not in data:
        name = data.get("name") or data.get("tool")
        if name in {t["name"] for t in tools}:
            data = {**data, "action": name}
        elif isinstance(data.get("text"), str):
            data = {**data, "action": "answer"}
    if not isinstance(data, dict) or not isinstance(data.get("action"), str):
        raise RuntimeError("Local model returned an invalid response")
    action = data["action"]
    names = {t["name"] for t in tools}
    if action == "tool" or action in names:
        name = data.get("name") if action == "tool" else action
        if name not in names:
            raise RuntimeError("Local model requested an invalid tool")
        arguments = data.get("arguments", data.get("parameters", data.get("args")))
        if arguments is None:
            arguments = {k: v for k, v in data.items() if k not in {"action", "name"}}
        if not isinstance(arguments, dict):
            raise RuntimeError("Local model requested invalid tool arguments")
        schema = next(t.get("parameters", {}) for t in tools if t["name"] == name)
        for key, value in list(arguments.items()):
            if (schema.get("properties", {}).get(key, {}).get("type") == "integer"
                    and isinstance(value, str) and value.isdecimal()):
                arguments[key] = int(value)
        return Reply("", [Call(uuid4().hex, name, arguments)])
    if action != "answer" or not isinstance(data.get("text"), str):
        raise RuntimeError("Local model returned an invalid response")
    return Reply(data["text"], [])


def answer_prefix(content: str) -> str | None:
    """Decode the available prefix of a constrained JSON answer, never a tool call."""
    if not re.match(r'^\s*\{\s*"action"\s*:\s*"answer"\s*,', content):
        return None
    match = re.match(r'^\s*\{\s*"action"\s*:\s*"answer"\s*,\s*"text"\s*:\s*"', content)
    if not match:
        return None
    tail = content[match.end():]
    end = 0
    escaped = False
    for index, char in enumerate(tail):
        if escaped:
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == '"':
            end = index
            break
    else:
        end = len(tail) - int(escaped)
    try:
        return json.loads('"' + tail[:end] + '"')
    except json.JSONDecodeError:
        return None


def response_schema(tools):
    """Constrain local responses to one valid tool request or a final answer."""
    alternatives = []
    for tool in tools:
        alternatives.append({
            "type": "object", "properties": {
                "action": {"const": tool["name"]},
                "arguments": tool["parameters"],
            }, "required": ["action", "arguments"], "additionalProperties": False,
        })
    alternatives.append({
        "type": "object", "properties": {"action": {"const": "answer"}, "text": {"type": "string"}},
        "required": ["action", "text"], "additionalProperties": False,
    })
    return {"type": "json_schema", "json_schema": {
        "name": "jarvis_response", "strict": True, "schema": {"oneOf": alternatives}}}


def parse_text_calls(text: str, allowed: set[str]):
    """Recognize literal tool requests emitted by small local models."""
    if len(text) > 8000:
        return []
    try:
        expression = ast.parse(text.strip(), mode="eval").body
        nodes = expression.elts if isinstance(expression, ast.List) else [expression]
        calls = []
        for node in nodes:
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                return []
            if node.func.id not in allowed or node.args or any(k.arg is None for k in node.keywords):
                return []
            # A bare word such as workflow=make_slide is how small models write a string without quotes.
            arguments = {k.arg: k.value.id if isinstance(k.value, ast.Name) else ast.literal_eval(k.value)
                         for k in node.keywords}
            calls.append((node.func.id, arguments))
        return calls
    except (SyntaxError, ValueError, TypeError, RecursionError):
        return []


def normalize_model_name(model_name: str | None) -> str:
    value = str(model_name or "").strip()
    aliases = {
        "phi4-mini:3.8b-instruct-q4_k_m": "phi4-mini",
        "qwen2.5-coder:3b-instruct-q4_k_m": "qwen2.5-coder:3b",
        "gemma3:2b-it-q4_k_m": "gemma3:2b",
        "deepseek-coder:1.3b-instruct-q4_k_m": "deepseek-coder:1.3b",
        "llama3.2:3b-instruct-q4_k_m": "llama3.2:3b",
        "qwen2.5:7b-instruct-q4_k_m": "qwen2.5:7b",
    }
    lower = value.lower()
    if lower.endswith(":latest"):
        lower_without_latest = lower.removesuffix(":latest")
        return aliases.get(lower_without_latest, value.removesuffix(":latest"))
    return aliases.get(lower, value)
