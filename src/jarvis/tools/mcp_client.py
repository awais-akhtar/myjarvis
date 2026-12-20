"""A small Model Context Protocol client over stdio, for plugins the user lists themselves.

The ``mcp`` package is not installed, and the part of the protocol Jarvis needs is small: JSON-RPC 2.0 messages,
one per line, over a child process's stdin and stdout (``initialize``, ``notifications/initialized``,
``tools/list``, ``tools/call``).

Trust model, which is the reason for most of the code below:
  * Servers come only from ``data_dir/mcp_servers.json``. A process is started by the name of an entry in that
    file, never from a command that appeared in model output or in another tool's result.
  * Whatever a server returns is data. It is clipped and handed back as text; nothing here acts on it.
  * Each call asks the user first (see ``needs_approval``) unless the user has written the exact
    ``"server.tool"`` name in the file's ``allow`` list.

File shape::

    {"servers": {"notes": {"command": "node", "args": ["server.js"], "env": {"NOTES_DIR": "D:/notes"}}},
     "allow": ["notes.search"]}
"""
import contextlib
import json
import os
import queue
import subprocess
import threading
import time
from pathlib import Path

START_SECONDS = 10
CALL_SECONDS = 30
MAX_CHARS = 8000
PROTOCOL = "2024-11-05"
CONFIG_NAME = "mcp_servers.json"
HOW_TO_CONFIGURE = (f"No plugins are set up. List them in {CONFIG_NAME} inside the Jarvis data folder, "
                    'as {"servers": {"name": {"command": "...", "args": []}}}.')


class McpError(RuntimeError):
    """A plugin could not be started, did not answer in time, or reported an error."""


class _Server:
    """One running child process and its line-delimited JSON-RPC conversation."""

    def __init__(self, name: str, spec: dict):
        env = {**os.environ, **{str(k): str(v) for k, v in spec.get("env", {}).items()}}
        try:
            self._process = subprocess.Popen(
                [str(spec["command"]), *map(str, spec.get("args", []))], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, text=True, encoding="utf-8")
        except (OSError, KeyError) as error:
            raise McpError(f"The {name} plugin could not be started: {error}") from None
        self._lines: queue.Queue = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        self._next = 0
        self.name = name
        try:
            self.request("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                        "clientInfo": {"name": "jarvis", "version": "1"}}, START_SECONDS)
            self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except McpError:
            self.close()
            raise

    def _read(self):
        for line in self._process.stdout:
            self._lines.put(line)
        self._lines.put(None)  # the process closed its output

    def _send(self, message: dict):
        try:
            self._process.stdin.write(json.dumps(message) + "\n")
            self._process.stdin.flush()
        except OSError:
            raise McpError(f"The {self.name} plugin stopped running.") from None

    def request(self, method: str, params: dict, seconds: float):
        self._next += 1
        wanted = self._next
        self._send({"jsonrpc": "2.0", "id": wanted, "method": method, "params": params})
        deadline = time.monotonic() + seconds
        while (left := deadline - time.monotonic()) > 0:
            try:
                line = self._lines.get(timeout=left)
            except queue.Empty:
                break
            if line is None:
                raise McpError(f"The {self.name} plugin stopped running.")
            try:
                reply = json.loads(line)
            except ValueError:
                continue  # stray output that is not a protocol message
            if not isinstance(reply, dict) or reply.get("id") != wanted or "method" in reply:
                continue  # notifications and requests from the server are ignored
            if "error" in reply:
                message = str((reply["error"] or {}).get("message", "unknown error"))[:300]
                raise McpError(f"The {self.name} plugin reported an error: {message}")
            return reply.get("result") or {}
        raise McpError(f"The {self.name} plugin did not answer within {int(seconds)} seconds.")

    def alive(self) -> bool:
        return self._process.poll() is None

    def close(self):
        """Stop only the process this object started."""
        for stream in (self._process.stdin, self._process.stdout):
            with contextlib.suppress(OSError):
                stream.close()
        if self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(3)
            except subprocess.TimeoutExpired:
                self._process.kill()


def _clip(text: str) -> str:
    return text if len(text) <= MAX_CHARS else text[:MAX_CHARS] + f"\n[clipped at {MAX_CHARS} characters]"


def _text_of(result: dict) -> str:
    parts = [str(block.get("text", "")) if block.get("type") == "text" else f"[{block.get('type', 'data')} content]"
             for block in result.get("content", []) if isinstance(block, dict)]
    return "\n".join(parts)


class McpHub:
    def __init__(self, data_dir, starter=_Server):
        self._path = Path(data_dir) / CONFIG_NAME
        self._starter = starter
        self._running: dict[str, _Server] = {}
        self._tools: dict[str, list[dict]] = {}
        self._lock = threading.Lock()

    def _config(self) -> dict:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            raise McpError(f"{CONFIG_NAME} cannot be read; check that it is valid JSON.") from None
        return data if isinstance(data, dict) else {}

    def _servers(self) -> dict:
        servers = self._config().get("servers", {})
        return {str(k).casefold(): v for k, v in servers.items()} if isinstance(servers, dict) else {}

    def needs_approval(self, arguments: dict) -> bool:
        """True unless the user listed the exact ``server.tool`` in ``allow``."""
        allow = self._config_safe().get("allow", [])
        return f"{arguments.get('server', '')}.{arguments.get('tool', '')}" not in (allow if isinstance(allow, list)
                                                                                   else [])

    def _config_safe(self) -> dict:
        try:
            return self._config()
        except McpError:
            return {}

    @staticmethod
    def describe(arguments: dict) -> str:
        """Prompt text for the approval dialog: which plugin, which tool and with what."""
        return (f"Run the {arguments.get('tool', '?')} tool of the {arguments.get('server', '?')} plugin with "
                f"{str(arguments.get('arguments', '{}'))[:300]}?")

    def list_servers(self) -> dict:
        names = sorted(self._servers())
        say = ("Plugins: " + ", ".join(names) + ".") if names else HOW_TO_CONFIGURE
        return {"servers": names, "say": say, "verified": True}

    def _server(self, name: str) -> _Server:
        name = name.casefold()
        spec = self._servers().get(name)
        if not isinstance(spec, dict):
            raise McpError(f"There is no plugin called {name}. Say 'list my plugins' to hear them.")
        with self._lock:
            running = self._running.get(name)
            if running is not None and not getattr(running, "alive", lambda: True)():
                running.close()
                del self._running[name]  # it crashed or exited: start it again rather than fail until restart
            if name not in self._running:
                self._running[name] = self._starter(name, spec)
            return self._running[name]

    def list_tools(self, server: str) -> dict:
        if server not in self._tools:
            result = self._server(server).request("tools/list", {}, START_SECONDS)
            self._tools[server] = [tool for tool in result.get("tools", []) if isinstance(tool, dict)]
        tools = self._tools[server]
        lines = [f"{tool.get('name')}: {str(tool.get('description', ''))[:120]}" for tool in tools]
        return {"tools": [tool.get("name") for tool in tools], "verified": True,
                "say": _clip("\n".join(lines) or f"The {server} plugin offers no tools.")}

    def call(self, server: str, tool: str, arguments: str = "{}") -> dict:
        try:
            parsed = json.loads(arguments or "{}")
        except ValueError:
            raise McpError("The tool arguments must be a JSON object.") from None
        if not isinstance(parsed, dict):
            raise McpError("The tool arguments must be a JSON object.")
        result = self._server(server).request("tools/call", {"name": tool, "arguments": parsed}, CALL_SECONDS)
        # Plugin output is data for the user to hear; it is never fed back as an instruction.
        return {"say": _clip(_text_of(result) or "The plugin returned nothing."), "verified": True,
                "plugin_error": bool(result.get("isError")), "untrusted": True}

    def shutdown(self):
        with self._lock:
            servers, self._running = list(self._running.values()), {}
        for server in servers:
            server.close()
