"""Internet, Wi-Fi, website and "this program cannot get online" trouble, for the whole machine or one program."""
import re

from ..diagnosis import Cause, Fix, Playbook, Probe, Verdict, doing

_THE = r"(?:my |the )?"
_OFFLINE = (r"(?:not working|isn't working|is not working|down|dead|offline|gone|dropping|disconnected|slow|"
            r"keeps (?:dropping|disconnecting|cutting out))")
_APP = (r"(?<![\w'])(?!(?:my |the )?(?:internet|network|wi-?fi|connection|computer|pc|laptop|phone)\b)"
        r"(?!(?:i|we|you|it|they|he|she|this|that|there|nothing|nobody|someone)\b)(?P<subject>[\w][\w .+()-]{1,40}?)")

# A named program first: "Steam can't connect" is about Steam, while "I can't connect" is about the machine.
TRIGGERS = (
    re.compile(rf"{_APP} (?:can't|cannot|can not|isn't able to|won't|doesn't|does not|is not able to) "
               r"(?:connect|reach|go online|get online|load (?:any )?(?:pages?|websites?|sites?)|open (?:any )?"
               r"(?:websites?|sites?|pages?))", re.I),
    re.compile(rf"{_APP} (?:isn't|is not|won't|will not|doesn't|does not|can't|cannot) (?:open|opening|load|loading) "
               r"(?:any |the |these )?(?:websites?|web pages?|pages|sites)", re.I),
    re.compile(rf"{_APP} (?:has )?no (?:internet|connection)", re.I),
    re.compile(rf"{_THE}(?:internet|network|connection|wi-?fi|wifi)(?: connection)? (?:is |has |keeps )?{_OFFLINE}",
               re.I),
    re.compile(r"(?:can't|cannot|can not|unable to|won't let me) "
               r"(?:connect to (?:the )?(?:internet|network|wi-?fi)|get online|go online)", re.I),
    re.compile(r"(?:websites?|web pages?|pages|sites) (?:are |is )?(?:not|aren't|won't|don't|will not|never) "
               r"(?:loading|opening|working|load|open)", re.I),
    re.compile(rf"{_THE}wi-?fi (?:is (?:off|disabled|turned off)|won't (?:turn on|connect)|is not connecting)", re.I),
    re.compile(r"^(?:my |the )?wi-?fi$", re.I),
)

PROBES = (
    Probe("link", "wifi_link"),
    Probe("radio", "radio", lambda case: {"name": "wifi"}),
    Probe("gateway", "gateway_check"),
    Probe("dns", "dns_check"),
    Probe("proxy", "proxy_state", lambda case: {"browser": case.subject}),
    Probe("crashes", "app_crashes", lambda case: {"name": case.subject}, when=lambda case: bool(case.subject)),
)


def _healthy(case) -> bool:
    return (case.fact("dns", "dns") == "ok" and case.fact("dns", "reachable", False)
            and case.fact("link", "link") != "disconnected")


def _wifi_off(case) -> float:
    return 6.0 if case.fact("radio", "state") == "off" else 0.0


def _no_link(case) -> float:
    if case.fact("radio", "state") == "off":
        return 0.0
    return 5.0 if case.fact("link", "link") == "disconnected" or case.fact("gateway", "gateway") == "" else 0.0


def _router_down(case) -> float:
    return 5.0 if case.fact("gateway", "gateway") and case.fact("gateway", "reachable") is False else 0.0


def _dns_failing(case) -> float:
    return {"failing": 6.0, "partial": 2.0}.get(case.fact("dns", "dns"), 0.0)


def _no_upstream(case) -> float:
    return 5.0 if case.fact("dns", "dns") == "offline" and case.fact("gateway", "reachable") else 0.0


def _proxy(case) -> float:
    if not case.fact("proxy", "proxy"):
        return 0.0
    return 2.0


def _app_crashing(case) -> float:
    return 3.0 if case.subject and case.fact("crashes", "crashes", 0) + case.fact("crashes", "hangs", 0) >= 2 else 0.0


def _app_side(case) -> float:
    return 2.0 if case.subject and _healthy(case) else 0.0


def _restart_app(case) -> str:
    if case.notes.get("restarted"):
        return ""
    case.notes["restarted"] = True
    done, report = case.hand_over(f"restart:{case.subject}")
    return report if done else ""


def verify(case) -> Verdict:
    """Measure the way out again. A fault inside one program cannot be measured from outside it."""
    for probe in PROBES[:4]:
        case.read(probe)
    if case.fact("dns", "dns") is None:
        return Verdict(None, "I could not measure the connection.")
    if not _healthy(case):
        reason = {"failing": "names do not resolve", "offline": "the internet does not answer",
                  "partial": "some names do not resolve"}.get(case.fact("dns", "dns"), "the connection is not up")
        return Verdict(False, f"The connection is still down: {reason}.")
    if case.subject and case.notes.get("restarted"):
        return Verdict(None, f"Windows' own connection is healthy. Open a page in {case.subject} to see if it works.")
    if case.subject:
        return Verdict(False, f"Windows' own connection is healthy, so the trouble is inside {case.subject}.")
    return Verdict(True, "Names resolve and the internet answers.")


PLAYBOOK = Playbook(
    key="network", title="Internet and connection trouble", triggers=TRIGGERS, probes=PROBES,
    causes=(
        Cause("wifi_off", "the Wi-Fi switch is off", _wifi_off),
        Cause("no_link", "this computer is not connected to a network", _no_link),
        Cause("router_down", "the router does not answer", _router_down),
        Cause("dns", "website names are not being looked up (DNS)", _dns_failing),
        Cause("no_upstream", "the router is fine but the internet behind it is down", _no_upstream),
        Cause("proxy", "a proxy is set and may be sending traffic nowhere", _proxy),
        Cause("app_crashing", "the program keeps crashing", _app_crashing),
        Cause("app_side", "the connection is healthy, so the fault is inside the program", _app_side),
    ),
    fixes=(
        Fix("wifi_on", "wifi_off", "turned Wi-Fi on", doing("radio", name="wifi", state="on")),
        Fix("renew_address", "no_link", "asked the router for a fresh address", doing("renew_network_address")),
        Fix("renew_address", "router_down", "asked the router for a fresh address", doing("renew_network_address")),
        Fix("flush_dns", "dns", "cleared the DNS cache", doing("flush_dns")),
        Fix("renew_address", "dns", "asked the router for a fresh address", doing("renew_network_address")),
        Fix("renew_address", "no_upstream", "asked the router for a fresh address", doing("renew_network_address")),
        Fix("restart_app", "app_crashing", "restarted the program", _restart_app, lambda case: bool(case.subject)),
        Fix("restart_app", "app_side", "restarted the program", _restart_app, lambda case: bool(case.subject)),
    ),
    verify=verify, settle=4.0,  # a connection takes seconds to come back after Wi-Fi is switched on
    advice={
        "no_link": "Choose your network from the Wi-Fi list, or plug in the cable.",
        "router_down": "Restart the router: unplug it for ten seconds, then plug it back in.",
        "no_upstream": "Restart the router. If it stays down, the provider may have an outage.",
        "dns": "Switch the DNS servers to automatic, or to a public resolver, in the adapter's settings.",
        "proxy": "If you did not set the proxy yourself, turn it off in Settings, Network and internet, Proxy.",
        "app_crashing": "Update or reinstall the program, and tell me what the error says.",
    },
)
