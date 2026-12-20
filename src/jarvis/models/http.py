"""JSON-over-HTTP transport shared by remote and loopback model endpoints."""
import contextlib
import json
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def _failure(exc: Exception) -> RuntimeError:
    """One readable error for every way a request can fail: refused, dropped, timed out or garbled."""
    if isinstance(exc, HTTPError):
        detail = ""
        with contextlib.suppress(Exception):  # the reason, such as "model not found", when the server gives one
            error = json.load(exc)["error"]
            detail = f": {str(error.get('message', error) if isinstance(error, dict) else error)[:300]}"
        return RuntimeError(f"Model endpoint returned HTTP {exc.code}{detail}")
    if isinstance(exc, ValueError):
        return RuntimeError("Model endpoint sent an unreadable reply")
    reason = exc.reason if isinstance(exc, URLError) else "timeout" if isinstance(exc, TimeoutError) else exc
    return RuntimeError(f"Model endpoint unavailable: {reason}")


def post(url: str, headers: dict, payload: dict, timeout=90) -> dict:
    request = Request(url, json.dumps(payload).encode(), {
        "Content-Type": "application/json", **headers
    }, method="POST")
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except InterruptedError:
        raise  # Stop, raised by the listener
    except (OSError, HTTPException, ValueError) as exc:
        raise _failure(exc) from exc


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
    except InterruptedError:
        raise  # Stop, raised by the listener
    except (OSError, HTTPException, ValueError) as exc:
        raise _failure(exc) from exc


def stream_lines(url: str, headers: dict, payload: dict, on_content, timeout=90) -> str:
    """Read Ollama's one-JSON-object-per-line chat stream and emit accumulated message content."""
    request = Request(url, json.dumps({**payload, "stream": True}).encode(), {
        "Content-Type": "application/json", **headers
    }, method="POST")
    parts = []
    try:
        with urlopen(request, timeout=timeout) as response:
            for line in response:
                if not line.strip():
                    continue
                chunk = json.loads(line)
                if chunk.get("error"):
                    raise RuntimeError(f"Model endpoint failed: {str(chunk['error'])[:300]}")
                content = (chunk.get("message") or {}).get("content") or ""
                if content:
                    parts.append(content)
                    on_content("".join(parts))
                if chunk.get("done"):
                    break
        return "".join(parts)
    except InterruptedError:
        raise  # Stop, raised by the listener
    except (OSError, HTTPException, ValueError) as exc:
        raise _failure(exc) from exc
