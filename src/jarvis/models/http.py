"""JSON-over-HTTP transport shared by remote and loopback model endpoints."""
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def post(url: str, headers: dict, payload: dict, timeout=90) -> dict:
    request = Request(url, json.dumps(payload).encode(), {
        "Content-Type": "application/json", **headers
    }, method="POST")
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except HTTPError as exc:
        raise RuntimeError(f"Model endpoint returned HTTP {exc.code}") from exc
    except (URLError, TimeoutError) as exc:
        reason = exc.reason if isinstance(exc, URLError) else "timeout"
        raise RuntimeError(f"Model endpoint unavailable: {reason}") from exc


def stream_post(url: str, headers: dict, payload: dict, on_content, timeout=90) -> dict:
    """Read an OpenAI-compatible SSE response and emit accumulated message content."""
    request = Request(url, json.dumps({**payload, "stream": True}).encode(), {
        "Content-Type": "application/json", **headers
    }, method="POST")
    parts = []
    try:
        with urlopen(request, timeout=timeout) as response:
            for line in response:
                line = line.strip()
                if not line.startswith(b"data:"):
                    continue
                data = line[5:].lstrip()
                if data == b"[DONE]":
                    break
                chunk = json.loads(data)
                choices = chunk.get("choices") or []
                if choices:
                    delta = choices[0].get("delta") or {}
                    content = delta.get("content") or ""
                    if content:
                        parts.append(content)
                        on_content("".join(parts))
        return {"choices": [{"message": {"content": "".join(parts)}}]}
    except HTTPError as exc:
        raise RuntimeError(f"Model endpoint returned HTTP {exc.code}") from exc
    except (URLError, TimeoutError) as exc:
        reason = exc.reason if isinstance(exc, URLError) else "timeout"
        raise RuntimeError(f"Model endpoint unavailable: {reason}") from exc
