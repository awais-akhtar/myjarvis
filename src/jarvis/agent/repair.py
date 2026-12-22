"""Bounded repairs. Only fresh device observations can establish success."""
import json
import re
import time

from ..models.types import Call
from ..security.redaction import redact_text
from ..tools import browser_health, focus
from ..tools.skills_system import ALIASES, PROTECTED, executable_name
from ..util.waiting import wait_until
from . import diagnosis, playbooks
from .playbooks import network
from .solver import WINDOWS_APPS

_AUDIO = re.compile(
    r"(?:(?:my|the|computer|windows|pc) )?(?:sound|audio|volume) "
    r"(?:is (?:muted|off|at zero|not working)|isn't working|doesn't work|stopped working)|"
    r"(?:my )?(?:computer|pc|laptop) has no sound|no (?:sound|audio)(?: on my (?:pc|computer|laptop))?|"
    r"i (?:can't|cannot) hear anything|(?:my |the )?(?:sound|audio|volume)", re.I)
_RADIO = re.compile(r"(?:my |the )?bluetooth (?:is (?:off|disabled)|won't turn on)", re.I)
_HEADPHONES = re.compile(r"(?:headphones|earbuds|earphones|headset|speakers|airpods).{0,60}(?:can't|cannot|no|not)\W+"
                         r"(?:hear|sound|audio)|(?:can't|cannot) hear (?:anything|any sound)", re.I)


def interpret_fault(agent, description):
    """Only a named, currently observable application may be selected from free speech."""
    if (not agent.solver_fallback or "application_health" not in agent.tools or len(description) > 500
            or not re.search(r"\b(?:window|screen|display|missing|stuck|hangs?|frozen|freezes?|responding|"
                             r"blank|black|white|working|monitor|visible|vanished|disappeared|taskbar)\b",
                             description, re.I)
            or re.search(r"\b(?:don't|never|not to|instead|except|without|only|unless|delete|uninstall)\b",
                         description, re.I)):
        return ""
    endings = {"hidden": "is off screen", "unresponsive": "is not responding",
               "display": "is not working", "other": ""}
    schema = {"type": "object", "properties": {"app": {"type": "string"},
              "symptom": {"type": "string", "enum": list(endings)}}, "required": ["app", "symptom"],
              "additionalProperties": False}
    messages = [{"role": "system", "content": (
        "Extract one Windows application failure. Copy the exact application name from the user. "
        "Use hidden for a misplaced or missing window, unresponsive for a hang, display for rendering trouble. "
        "For other problems or multiple targets return other. Return JSON only.")},
        {"role": "user", "content": redact_text(description)}]
    try:
        answer = json.loads(agent.solver.reason(messages, schema))
        name, ending = answer["app"].strip(), endings[answer["symptom"]]
    except InterruptedError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError, OSError, RuntimeError):
        return ""
    if (not ending or not re.fullmatch(r"[\w][\w .+()-]{1,60}", name)
            or not re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", description, re.I)):
        return ""
    status = agent.execute(Call("repair", "application_health", {"name": name}))
    if not isinstance(status, dict) or not status.get("verified"):
        return ""
    if status.get("status") == "ambiguous":
        return f"{name} is not working"
    if not status.get("handle"):
        return ""
    if status["status"] in {"offscreen", "minimized"}:
        ending = endings["hidden"]
    return f"{name} {ending}"


def repair_kind(goal):
    text = re.sub(r"^(?:why |fix |restore )+", "", goal.strip().rstrip(".?!").replace("’", "'"), flags=re.I)
    browser = re.fullmatch(
        r"(?:(?:my )?internet (?:is working|works)[, ]+but )?(?:my )?(?:google |microsoft )?(chrome|edge) "
        r"(?:isn't (?:opening|loading)|is not (?:opening|loading)|won't (?:open|load)|can't (?:open|load)|"
        r"cannot (?:open|load)|doesn't (?:open|load)) (?:any |this |the )?(?:websites?|pages?|sites?)", text, re.I)
    if browser:
        return "browser:" + browser[1].lower()
    if re.fullmatch(r"(?:(?:my|the) )?(?:printer|printing|print spooler)(?: is offline| isn't working|"
                    r" is not working| is stuck| won't print| is stopped)?|"
                    r"(?:i )?(?:can't|cannot) print(?: from .{1,60})?", text, re.I):
        return "printer"
    restart = re.fullmatch(r"(?:restart (?:the )?(?:app|application|program) (.+)|"
                           r"(.+?) by (?:restarting|reopening) it)", text, re.I)
    if restart:
        return "restart:" + (restart[1] or restart[2])
    if re.fullmatch(r"(?:this|the current|the active) (?:app|application|program|window)", text, re.I):
        return "fault:this app"
    explicit = re.fullmatch(r"(?:app|application|program) ([\w][\w .+()-]{0,64})", text, re.I)
    if explicit:
        text = explicit[1]
    mixer = re.fullmatch(r"no (?:sound|audio) in ([a-z0-9_-]+(?:\.exe)?)|"
                         r"(?:audio in |sound in )?([a-z0-9_-]+(?:\.exe)?) (?:is muted|has no sound|is silent)",
                         text, re.I)
    if mixer and not _AUDIO.fullmatch(text) and (mixer[1] or mixer[2]).lower() not in {"mic", "microphone"}:
        app = (mixer[1] or mixer[2]).lower()
        return "mixer:" + executable_name(app)
    misplaced = re.fullmatch(r"(?:my |the )?(.{2,80}?)(?: window)? (?:is |has gone )?"
                             r"(?:off[- ]?screen|stuck outside the screen|outside the display)", text, re.I)
    if misplaced:
        return "window:" + misplaced[1]
    text = re.sub(r"\bwi[ ‑]fi\b", "wifi", text, flags=re.I)
    if re.fullmatch(r"(?:my |the )?bluetooth(?: isn't working| is not working| won't connect)?", text, re.I):
        return "bluetooth_link"
    if _AUDIO.fullmatch(text) or _HEADPHONES.search(text):
        return "audio"
    if re.fullmatch(r"(?:my |the )?(?:screen|display) (?:is )?(?:too dim|too dark)", text, re.I):
        return "brightness"
    if _RADIO.fullmatch(text):
        return "bluetooth"
    if found := playbooks.find(text):
        return f"play:{found[0].key}:{found[1]}"
    match = re.fullmatch(r"(?:my |the )?([\w][\w .+()-]{0,64}?) (?:app |application |window )?"
                         r"(has crashed|crashed|won't open|will not open|isn't opening|disappeared|closed unexpectedly|"
                         r"is frozen|is stuck|is hung|stopped responding|is not responding|isn't responding|"
                         r"isn't working|is not working|stopped working|is blank|has a blank screen)", text, re.I)
    if match:
        issue = match[2].casefold()
        if re.search("frozen|stuck|hung|responding", issue):
            return "hung:" + match[1]
        if "blank" in issue:
            return "blank:" + match[1]
        if "working" in issue:
            return "fault:" + match[1]
        return "launch:" + match[1]
    return "fault:" + text if explicit else None


def repair(agent, kind, record):
    """Persist aggregate outcomes without storing window names, URLs or document text."""
    started = time.monotonic()
    agent.store.count("repair_started")
    try:
        verified, report = _repair(agent, kind, record)
    except InterruptedError:
        agent.store.count("repair_stopped")
        raise
    agent.store.count("repair_verified" if verified else "repair_unconfirmed")
    record(f"Elapsed {time.monotonic() - started:.1f} seconds.")
    return verified, report


def _repair(agent, kind, record):
    """Return (verified, report). Never retry an approval refusal or a failed observation."""
    attempted = set()

    def invoke(tool_name, *, routine=False, **args):
        agent.stop.check()
        result = agent.execute(Call("repair", tool_name, args), routine_repair=routine)
        agent.stop.check()
        if tool_name == "list_apps" and isinstance(result, list):
            return result, None
        if not isinstance(result, dict) or result.get("held"):
            return None, "The tool did not return a usable result."
        return result, result.get("error")

    if kind.startswith("play:"):
        _, key, subject = kind.split(":", 2)
        found = diagnosis.run(agent, playbooks.BY_KEY[key], subject, f"{key}: {subject}", record,
                              lambda other, say: _repair(agent, other, say))
        return found.fixed, found.report
    if kind.startswith("browser:"):
        return _recover_browser(agent, kind.split(":")[1], record, invoke)
    if kind == "printer":
        for attempt in range(2):
            service, error = invoke("service_status", name="Spooler")
            if error or service.get("service") != "Spooler":
                return False, "Windows did not confirm the print spooler identity."
            record(service["say"])
            if service.get("status") == "running":
                break
            if attempt or service.get("status") != "stopped":
                return False, "The spooler is not running. I left the print queue intact."
            record("Requesting recovery of the stopped print spooler.")
            result, error = invoke("restart_service", name="Spooler")
            if error or not result.get("verified"):
                return False, str(error or result["say"])
        printer, error = invoke("list_printers", diagnostic=True)
        if error or not printer.get("verified"):
            return False, str(error or printer["say"])
        prefix = "Restored the print spooler." if attempt else "The print spooler is running."
        return False, f"{prefix} {printer['say']} No jobs were cleared. Physical output remains unverified."
    if kind.startswith(("launch:", "window:", "fault:", "hung:", "blank:", "restart:")):
        return _recover_application(agent, kind, record, invoke)
    target = {}
    if kind.startswith("mixer:"):
        app = kind.partition(":")[2]
        target = {"app": app}
        kind = "audio"
    for _ in range(5):
        if kind == "audio":
            if target:
                output, error = invoke("sound", action="get")
                if error or not output.get("verified"):
                    return False, "I could not confirm Windows output settings."
                if output["muted"] or not output["volume"]:
                    return False, "Windows output is silent. I left other applications unchanged."
            state, error = invoke("sound", action="get", **target)
        elif kind == "brightness":
            state, error = invoke("brightness", action="get", routine=True)
        else:
            state, error = invoke("radio", name=kind.removesuffix("_link"))
        if error or not state or state.get("verified") is not True:
            return False, "I could not verify the device state. " + str(error or "No reliable reading.")
        if kind == "audio":
            level, muted = state.get("volume"), state.get("muted")
            if type(level) is not int or not 0 <= level <= 100 or type(muted) is not bool:
                return False, "Windows returned an invalid sound reading."
            label = target.get("app", "Windows output")
            record(f"{label} volume {level}%, muted {muted}.")
            if not muted and level > 0:
                prefix = "Restored" if attempted else "Checked"
                return bool(attempted or not target), (f"{prefix} {label}. It is unmuted at {level}%. "
                                                       "I cannot verify what you hear through the speakers.")
            if level == 0:
                choices = [("volume", {"level": 20, **target})]
                if not target:
                    choices.append(("media_key", {"key": "volumeup"}))
            else:
                choices = [("sound", {"action": "unmute", **target})]
        elif kind == "brightness":
            level = state.get("brightness")
            if type(level) is not int or not 0 <= level <= 100:
                return False, "Windows returned an invalid brightness reading."
            record(f"Brightness {level}%.")
            if level >= 60:
                return True, f"Verified display brightness at {level}%. I cannot measure the panel's actual light."
            choices = [("brightness", {"action": "set", "level": 60}), ("brightness", {"action": "up"})]
        else:
            observed = state.get("state")
            radio = kind.removesuffix("_link")
            record(f"{radio} radio is {observed}.")
            if observed == "on":
                return kind == "bluetooth", "Bluetooth is on. Pairing has not been verified."
            if observed != "off":
                return False, "The radio is not in a state I can safely change."
            choices = [("radio", {"name": radio, "state": "on"})]
        option = next(((name, args) for name, args in choices if (name, args.get("action")) not in attempted), None)
        if not option:
            return False, "The setting still has not changed. I stopped rather than repeating the same action."
        name, args = option
        attempted.add((name, args.get("action")))
        record(f"Attempting {name} {args}.")
        routine = kind == "brightness" or (kind == "audio" and (name != "sound" or level <= 50))
        if target:
            routine = output["volume"] <= 50
        _, error = invoke(name, routine=routine, **args)
        if error:
            record(str(error)[:200])
            if any(word in str(error).lower() for word in ("declin", "denied", "permission", "blocked", "cancel")):
                return False, "Repair stopped. " + str(error)
        if agent.stop.event.wait(0.25):
            raise InterruptedError("Stopped")
    return False, "The repair reached its attempt limit."


def _recover_application(agent, kind, record, invoke):
    """Work on one process identity. A replacement process must be verified as a new launch."""
    symptom, _, name = kind.partition(":")
    name = name.strip()
    if not agent.solver_fallback:
        return False, "Application recovery requires desktop control."
    fixed_handle = 0
    if name.casefold() in {"this app", "this window", "this application", "this program"}:
        target, error = invoke("target_window")
        if error or not target.get("handle"):
            return False, "I could not identify the active application."
        fixed_handle = target["handle"]

    def observe():
        state, error = invoke("application_health", name=name, partial=symptom == "window", handle=fixed_handle)
        if error or not state or not state.get("verified"):
            return {"status": "unknown", "say": error or "Windows did not return an application status."}
        return state

    state = observe()
    first = state["status"]
    record(f"Initial application state: {first}.")

    def launch(previous=None):
        app = name.casefold().removeprefix("windows ")
        executable = executable_name(app)
        if previous and (previous.get("executable") != executable or executable in PROTECTED
                         or "jarvis" in executable or previous.get("modal") or fixed_handle):
            return None, "I could not verify a safe restart target. The original application is still open."
        installed, error = invoke("list_apps")
        if error:
            return None, str(error)
        options = [alias for alias in ALIASES if alias in installed and ALIASES[alias] == executable]
        if app not in installed and len(options) == 1:
            app = options[0]
        if app not in installed or re.search(r"uninstall|remove|setup|install|reset", app):
            return None, "I could not verify an exact installed application. I did not launch a substitute."
        if previous:
            if not agent.approve("restart_application", {"application": app, "handle": previous["handle"],
                                                        "risk": "Closing this window may interrupt unsaved work."}):
                return None, "Restart declined. I left the application open."
            agent.stop.check()
            current = observe()
            if (current.get("identity") != previous["identity"] or current.get("handle") != previous["handle"]
                    or current["status"] not in {"visible", "minimized", "offscreen"}):
                return None, "The restart target changed. I stopped before closing it."
            closed, error = invoke("window_action", action="close", handle=current["handle"], routine="restart")
            if error or not closed.get("verified"):
                return None, str(error or "The window did not close. I left any save prompt for you.")
            try:
                wait_until(lambda: observe()["status"] == "absent", timeout=6, stop=agent.stop, backoff=True)
            except TimeoutError:
                return None, "The application did not exit. I stopped without forcing it or starting a copy."
            record("Confirmed that the original window and process exited.")
        record("Requesting one launch of the missing application.")
        _, error = invoke("open_app", app=app, routine="restart" if previous else app in WINDOWS_APPS)
        if error:
            return None, str(error)

        def appeared():
            current = observe()
            return current if current["status"] not in {"absent", "background"} else None

        try:
            replacement = wait_until(appeared, timeout=10, stop=agent.stop, interval=.1, backoff=True)
        except TimeoutError:
            return None, "The launch did not produce a verifiable window. I avoided a duplicate launch."
        if previous and replacement.get("identity") == previous["identity"]:
            return None, "I could not verify a replacement process."
        return replacement, ""

    if first == "absent" and not fixed_handle and symptom in {"launch", "fault", "restart"}:
        state, reason = launch()
        if reason:
            return False, reason
    elif symptom == "restart" and state.get("handle"):
        state, reason = launch(state)
        if reason:
            return False, reason
    if not state.get("handle"):
        return False, state["say"]
    handle, identity = state["handle"], state["identity"]
    attempted = set()
    if state["status"] == "hung":
        record("Windows marked the process as unresponsive. Waiting for its message loop to recover.")

        def responsive():
            current = observe()
            return current if current["status"] != "hung" else None

        try:
            state = wait_until(responsive, timeout=8, stop=agent.stop, backoff=True)
        except TimeoutError:
            return False, "The application is still unresponsive. I preserved the process and any unsaved work."
    for _ in range(6):
        if state.get("identity") != identity or state.get("handle") != handle:
            return False, "The application or window changed. I stopped."
        status = state["status"]
        if status == "dialog":
            return False, "A dialog is blocking this window. I left it open to protect unsaved work."
        if status == "visible" and (state["foreground"] or symptom == "window"):
            if symptom in {"fault", "blank"}:
                verified, report = _check_rendering(agent, handle, identity, observe, record, invoke)
                if verified or symptom != "blank" or not report.startswith("The window still appears blank"):
                    return verified, report
                replacement, reason = launch(state)
                if reason:
                    return False, reason
                if replacement.get("status") != "visible" or not replacement.get("foreground"):
                    return False, "I could not verify visible content after reopening."
                check, error = invoke("understand_screen", handle=replacement["handle"])
                if (error or not check.get("verified") or check.get("flat_interior", True) or check.get("signs")
                        or not check.get("words") or observe().get("identity") != replacement["identity"]):
                    return False, "I reopened the application but could not confirm its contents."
                return True, "A fresh process now displays readable content. Unsaved work was not verified."
            if symptom == "restart":
                return True, f"Verified a new responsive {name} process with a visible window."
            if first == "visible" and symptom == "hung":
                return False, "Windows reports the window is responding now. No freeze was reproduced."
            return True, f"Verified {name} is responding and its title bar is on screen. Initial state was {first}."
        choices = {"minimized": ("restore", "focus"), "offscreen": ("center", "maximize"),
                   "visible": ("focus",)}
        action = next((item for item in choices.get(status, ()) if item not in attempted), None)
        if not action:
            return False, f"The window is still {status}. No further reversible action was available."
        attempted.add(action)
        record(f"Window is {status}. Trying {action}.")
        tool = "move_window_to_screen" if action == "center" else "window_action"
        args = {"screen": action} if action == "center" else {"action": action}
        _, error = invoke(tool, routine=True, handle=handle, **args)
        if error:
            return False, str(error)
        state = observe()
    return False, "The window did not reach a verified state."


def _check_rendering(agent, handle, identity, observe, record, invoke):
    """A repaint may fix a stale surface. A changed title or a focus switch is insufficient evidence."""
    def same_window():
        state = observe()
        return (state.get("handle") == handle and state.get("identity") == identity
                and state["status"] == "visible" and state["foreground"])

    for attempt in range(3):
        if not same_window():
            return False, "The focused application changed. I stopped."
        screen, error = invoke("understand_screen", handle=handle)
        if error or not screen.get("verified") or not same_window():
            return False, "I could not verify the application surface."
        signs = screen.get("signs", [])
        if signs:
            record("Observed " + ", ".join(signs) + ".")
            if signs == ["something still loading"] and attempt < 2:
                if agent.stop.event.wait(1):
                    raise InterruptedError("Stopped")
                continue
            return False, f"The application shows {signs[0]}. I did not dismiss it or alter its data."
        if not screen.get("flat_interior"):
            if attempt and screen.get("words", 0) > 0:
                return True, "Verified that the same window now renders content and readable text."
            return False, "The window is visible. I could not verify the reported application fault."
        if attempt == 2:
            break
        record("The window interior appears uniform. Requesting a repaint." if not attempt
               else "Repaint did not restore content. Trying a change of window size.")
        action = "repaint" if not attempt else "restore" if focus.in_state(handle, "maximize") else "maximize"
        _, error = invoke("window_action", routine=True, handle=handle, action=action)
        if error:
            return False, str(error)
        if agent.stop.event.wait(.4):
            raise InterruptedError("Stopped")
    return False, "The window still appears blank. I left the application open."


def _recover_browser(agent, browser, record, invoke):
    """The machine's own connection first. The page itself is recovered once that is healthy or has been repaired."""
    if "dns_check" not in agent.tools or "gateway_check" not in agent.tools:
        return _recover_page(agent, browser, record, invoke)
    system = diagnosis.run(agent, network.PLAYBOOK, "", "browser cannot load pages", record)
    if system.cause and not system.fixed:
        return False, system.report
    page_fixed, page = _recover_page(agent, browser, record, invoke)
    if not system.fixed:
        return page_fixed, page
    if page_fixed:
        return True, f"{system.report} {page}"
    return False, f"The connection itself is repaired, but I could not confirm the page in {browser.title()}. {page}"


def _recover_page(agent, browser, record, invoke):
    causes = {"ERR_CONNECTION_REFUSED": "server refused the connection", "ERR_CONNECTION_RESET": "connection reset",
              "ERR_CONNECTION_TIMED_OUT": "connection timed out", "ERR_NETWORK_CHANGED": "network changed",
              "ERR_INTERNET_DISCONNECTED": "network disconnected", "ERR_NAME_NOT_RESOLVED": "DNS lookup failed",
              "DNS_PROBE_FINISHED_NXDOMAIN": "DNS name unavailable", "ERR_EMPTY_RESPONSE": "empty server response"}

    def inspect(expected=None):
        agent.stop.check()
        try:
            return browser_health.observe(browser, expected)
        except InterruptedError:
            raise
        except Exception:
            return None

    original = inspect()
    if original is None and agent.solver_fallback:
        state, error = invoke("application_health", name=browser)
        if (not error and state.get("verified") and state.get("status") in {"minimized", "visible"}
                and not state.get("foreground")):
            _, error = invoke("window_action", routine=True, action="focus", handle=state["handle"])
            if error:
                return False, str(error)
            original = inspect()
            if original and original.handle != state["handle"]:
                return False, "The browser window changed. I stopped."
    if not original or original.error not in causes or not original.address:
        return False, f"I could not verify a retryable {browser.title()} connection error on a landing page."
    record(f"{browser.title()} reported {original.error}.")
    local = original.address.split(":")[0] == "127.0.0.1"  # the machine's own connection was checked before this
    proxy = browser_health.proxy_enabled(browser)
    if proxy is not None:
        record("Windows or browser proxy configuration detected." if proxy else "No explicit proxy flag detected.")
    crashed = False
    if not local:
        events, error = invoke("recent_errors", count=10)
        executable = "chrome.exe" if browser == "chrome" else "msedge.exe"
        if events and executable in events.get("say", "").casefold():
            crashed = True
            record("Recent Windows errors mention the browser executable.")
    if not local and not agent.approve("compare_browser_connection", {"host": original.address}):
        return False, "Browser comparison declined. No page was reloaded."
    try:
        other = browser_health.compare(browser, original.address, agent.stop, record)
        record("Second browser loaded the landing page." if other else "Second browser could not confirm content.")
    except InterruptedError:
        raise
    except Exception as exc:
        other = frozenset()
        record(f"Second browser comparison inconclusive ({type(exc).__name__}).")
    reason = causes[original.error]
    ranking = {"transient connection failure": 2, "browser session fault": 1}
    if other:
        ranking["browser session fault"] += 3
    if crashed:
        ranking["browser session fault"] += 2
    if proxy:
        ranking["proxy configuration"] = 2
    if not local and not other and "DNS" in reason:
        ranking["name resolution"] = 5
    record("Possible causes in priority order: " + ", ".join(sorted(ranking, key=ranking.get, reverse=True)))
    for key, method in (("f5", "reload"), ("ctrl+f5", "cache-bypassing reload")):
        before = inspect(original)
        if not before or before.address != original.address or before.error not in causes:
            return False, "The active page changed. I stopped before sending a shortcut."
        record("Trying " + method + ".")
        _, error = invoke("press_key", routine=True, handle=original.handle, key=key)
        if error:
            return False, "Reload stopped. " + str(error)
        for _ in range(6):
            if agent.stop.event.wait(.3):
                raise InterruptedError("Stopped")
            current = inspect(original)
            if not current:
                if focus.foreground_handle() != original.handle:
                    return False, "Browser focus changed. I stopped."
                continue
            if current.address and current.address != original.address:
                return False, "Browser focus changed. I stopped."
            if current.loaded and current.address == original.address:
                if browser_health.matches_reference(current, other):
                    return True, (f"{browser.title()} reported {reason}. The {method} restored content matching "
                                  "the second browser. I did not change browser settings.")
                if not other:
                    return False, "The page now displays text. I could not independently verify the expected content."
    return False, (f"{browser.title()} reported {reason}. " +
                   ("A second browser loaded the page. " if other else "The comparison was inconclusive. ") +
                   "Neither reload verified recovery.")
