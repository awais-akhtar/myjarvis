"""Home Assistant control over its REST API, for lights, switches, fans, covers, climate, media and scenes.

Configuration, read only from here:
  * the token from the environment variable ``JARVIS_HA_TOKEN``, or the ``token`` key of
    ``data_dir/home_assistant.json``. It is sent as a bearer header and never printed, logged or returned.
  * ``data_dir/home_assistant.json`` also holds ``url`` (``https://...``, or ``http://`` only for localhost or a
    private LAN address) and an optional ``allow`` list of the tool names (``turn``, ``set_brightness``, ...)
    that may run without asking.

Entities are found by friendly name. When a name fits several entities they are listed and nothing is changed:
switching the wrong device in a house is worse than asking once more.
"""
import ipaddress
import json
import os
import re
from pathlib import Path
from urllib.parse import urlparse

import requests

TIMEOUT = 8
DOMAINS = ("light", "switch", "fan", "cover", "climate", "media_player", "scene")
CONFIG_NAME = "home_assistant.json"
HOW_TO_CONFIGURE = (f"Home Assistant is not set up. Put its address in {CONFIG_NAME} in the Jarvis data folder as "
                    '{"url": "http://homeassistant.local:8123"} and set the JARVIS_HA_TOKEN environment variable '
                    "to a long-lived access token from your Home Assistant profile.")
_ACTIONS = {"on": "turn_on", "off": "turn_off", "toggle": "toggle"}


def _words(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", text.casefold()).strip()


def _local_host(host: str) -> bool:
    if host in ("localhost", "homeassistant.local") or host.endswith((".local", ".lan")):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_private


class HomeAssistant:
    def __init__(self, data_dir, http=requests):
        self._path = Path(data_dir) / CONFIG_NAME
        self._http = http

    def _config(self) -> dict:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def needs_approval(self, tool_name: str) -> bool:
        """True unless the user listed this exact tool name in ``allow``."""
        allow = self._config().get("allow", [])
        return tool_name not in (allow if isinstance(allow, list) else [])

    def _connection(self) -> tuple[str, dict]:
        config = self._config()
        token = os.environ.get("JARVIS_HA_TOKEN") or str(config.get("token", ""))
        url = str(config.get("url", "")).rstrip("/")
        if not url or not token:
            raise ValueError(HOW_TO_CONFIGURE)
        parts = urlparse(url)
        if parts.scheme == "http" and not _local_host(parts.hostname or ""):
            raise ValueError("Use https, or an http address on this computer or home network.")
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError(f"The Home Assistant address in {CONFIG_NAME} is not a valid web address.")
        return url, {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    def _request(self, method: str, path: str, body: dict | None = None):
        url, headers = self._connection()
        try:
            response = self._http.request(method, url + path, headers=headers, json=body, timeout=TIMEOUT)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as error:
            status = getattr(getattr(error, "response", None), "status_code", None)
            raise ValueError("Home Assistant refused the token." if status == 401 else
                             "Home Assistant could not be reached or returned an error.") from None

    def _entities(self, domains=DOMAINS) -> list[dict]:
        return [state for state in self._request("GET", "/api/states")
                if state["entity_id"].split(".")[0] in domains]

    @staticmethod
    def _name(state: dict) -> str:
        return str(state.get("attributes", {}).get("friendly_name") or state["entity_id"])

    def _find(self, query: str, domains=DOMAINS) -> dict:
        """The one entity named by ``query``; an ambiguous or unknown name raises with the choices."""
        wanted = _words(query)
        if not wanted:
            raise ValueError("Say which device.")
        states = self._entities(domains)
        exact = [s for s in states if _words(self._name(s)) == wanted]
        loose = exact or [s for s in states if all(w in _words(self._name(s)).split() for w in wanted.split())]
        if len(loose) == 1:
            return loose[0]
        if not loose:
            raise ValueError(f"No device matches {query}. Say 'list my smart home devices' to hear them.")
        names = ", ".join(sorted(self._name(s) for s in loose)[:8])
        raise ValueError(f"Several devices match {query}: {names}. Which one do you mean?")

    def _service(self, state: dict, service: str, data: dict | None = None, said: str = ""):
        domain = state["entity_id"].split(".")[0]
        self._request("POST", f"/api/services/{domain}/{service}", {"entity_id": state["entity_id"], **(data or {})})
        return {"entity": state["entity_id"], "say": said, "verified": False}

    def list_devices(self) -> dict:
        names = sorted(f"{self._name(s)} ({s['entity_id'].split('.')[0]})" for s in self._entities())
        return {"count": len(names), "verified": True,
                "say": "\n".join(names[:60]) or "Home Assistant has no controllable devices."}

    def turn(self, entity_query: str, state: str):
        if state not in _ACTIONS:
            raise ValueError("State must be on, off or toggle")
        found = self._find(entity_query)
        name = self._name(found)
        return self._service(found, _ACTIONS[state], said=f"Asked Home Assistant to turn {state} {name}.")

    def set_brightness(self, entity_query: str, percent: int):
        if not 0 <= percent <= 100:
            raise ValueError("Brightness is a percentage from 0 to 100")
        found = self._find(entity_query, ("light",))
        if percent == 0:
            return self._service(found, "turn_off", said=f"Asked Home Assistant to turn off {self._name(found)}.")
        return self._service(found, "turn_on", {"brightness_pct": percent},
                             f"Asked Home Assistant to set {self._name(found)} to {percent} percent.")

    def set_temperature(self, entity_query: str, degrees: int):
        if not 5 <= degrees <= 35:
            raise ValueError("Give a temperature between 5 and 35 degrees")
        found = self._find(entity_query, ("climate",))
        return self._service(found, "set_temperature", {"temperature": degrees},
                             f"Asked Home Assistant to set {self._name(found)} to {degrees} degrees.")

    def activate_scene(self, name: str):
        found = self._find(re.sub(r"\bscene\b", "", name, flags=re.I), ("scene",))
        return self._service(found, "turn_on", said=f"Asked Home Assistant to activate {self._name(found)}.")

    def state_of(self, entity_query: str) -> dict:
        found = self._find(entity_query)
        return {"state": found["state"], "verified": True, "say": f"{self._name(found)} is {found['state']}."}
