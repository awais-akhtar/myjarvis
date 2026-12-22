"""Observe the foreground Chromium document without reading browsing history or storing page text."""
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from . import desktop
from .browser import BrowserPolicy, guarded_launch


@dataclass(frozen=True)
class PageState:
    handle: int
    address: str
    error: str
    loaded: bool
    words: frozenset[str] = frozenset()


def root_address(value: str) -> str:
    """Restrict automatic retries to landing pages without private paths, credentials or query strings."""
    if not value or any(c in value for c in "@?#\\") or any(c.isspace() for c in value):
        return ""
    try:
        parts = urlsplit(value if "://" in value else "//" + value)
        if parts.scheme not in ("", "https", "http") or parts.path not in ("", "/") or not parts.hostname:
            return ""
        if not re.fullmatch(r"[a-zA-Z0-9.-]+", parts.hostname):
            return ""
        port = parts.port
        if port == 0 or (port and port not in (80, 443) and parts.hostname != "127.0.0.1"):
            return ""
        return parts.netloc.lower()
    except ValueError:
        return ""


def has_content(lines) -> bool:
    """Reject common HTTP error responses that still render as ordinary documents."""
    sample = " ".join(lines)[:1000].strip()
    return bool(sample) and not re.search(
        r"\b(?:40[01348]|429|50[0-9]|bad gateway|service unavailable|internal server error|"
        r"access denied|page not found|connection timed out|gateway timeout|ERR_[A-Z_]+)\b", sample, re.I)


def content_words(text):
    """A bounded in-memory reference, discarded at the end of the check."""
    return frozenset(w for w in re.findall(r"\w{3,}", text[:1000].casefold())
                     if w not in {"the", "and", "for", "you", "with", "this", "that", "your", "www"})


def matches_reference(current, reference):
    if not current.loaded or not reference:
        return False
    common = len(current.words & reference)
    return common >= min(2, len(reference)) and common / len(reference) >= .25


def observe(browser: str, expected: PageState | None = None) -> PageState:
    import psutil
    import win32process
    from pywinauto import Desktop

    handle = desktop.active_window()["handle"]
    if expected and handle != expected.handle:
        raise ValueError("Browser focus changed")
    pid = win32process.GetWindowThreadProcessId(handle)[1]
    if psutil.Process(pid).name().lower() != {"chrome": "chrome.exe", "edge": "msedge.exe"}[browser]:
        raise ValueError("Wrong application")
    window = Desktop(backend="uia").window(handle=handle)
    docs = [d for d in window.descendants(control_type="Document") if d.is_visible()]
    if len(docs) != 1:
        raise ValueError("Ambiguous document")
    doc = docs[0]
    url = doc.iface_value.CurrentValue
    if url.startswith(("chrome-error://", "edge-error://")):
        edits = [e for e in window.descendants(control_type="Edit")
                 if e.is_visible() and e.rectangle().width() > 0 and e.rectangle().bottom <= doc.rectangle().top]
        address = root_address(edits[0].iface_value.CurrentValue) if len(edits) == 1 else ""
        codes = [t.window_text() for t in doc.descendants(control_type="Text")
                 if re.fullmatch(r"(?:ERR|DNS_PROBE)_[A-Z_]+", t.window_text())]
        return PageState(handle, address, codes[0] if len(codes) == 1 else "UNKNOWN", False)
    address = root_address(url)
    if not expected or address != expected.address or not url.startswith(("http://", "https://")):
        return PageState(handle, address, "", False)
    lines = [t.window_text() for t in doc.descendants(control_type="Text")[:30] if t.is_visible()]
    return PageState(handle, address, "", has_content(lines), content_words(" ".join(lines)))


def proxy_enabled(browser: str = "") -> bool | None:
    """Read the Windows proxy flags, and the browser's policy flags when one is named; never the proxy addresses."""
    import winreg

    locations = [(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Internet Settings",
                  ("ProxyEnable", "AutoConfigURL"))]
    if browser in {"chrome", "edge"}:
        policy = "Software\\Policies\\" + ("Google\\Chrome" if browser == "chrome" else "Microsoft\\Edge")
        locations.extend((root, policy, ("ProxyMode", "ProxySettings")) for root in
                         (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE))
    for root, path, names in locations:
        try:
            with winreg.OpenKey(root, path) as key:
                for name in names:
                    try:
                        if winreg.QueryValueEx(key, name)[0] not in (0, "", "direct", "system"):
                            return True
                    except FileNotFoundError:
                        continue
        except FileNotFoundError:
            continue
        except OSError:
            return None
    return False


def compare(browser: str, address: str, stop, record):
    """A temporary second browser may read one landing page. No cookies, scripts, redirects or downloads."""
    from playwright.sync_api import sync_playwright

    if not address or root_address(address) != address:
        raise ValueError("Invalid address")
    host = urlsplit("//" + address).hostname
    local = host == "127.0.0.1"
    url = ("http://" if local else "https://") + address + "/"
    policy = BrowserPolicy({host})
    decision = policy.decide(url, approved=False)
    if not local:
        record("Windows resolved the host and the destination passed the network policy.")
    stop.check()
    with guarded_launch(policy, approved=False, url=url) as options, sync_playwright() as pw:
        other = pw.chromium.launch(channel="msedge" if browser == "chrome" else "chrome", timeout=6000, **options)
        try:
            page = other.new_page(java_script_enabled=False, accept_downloads=False, service_workers="block")
            page.route("**/*", lambda route: route.continue_() if route.request.url == decision.url
                       and route.request.resource_type == "document" else route.abort())
            stop.check()
            response = page.goto(url, wait_until="domcontentloaded", timeout=4500)
            if response and response.ok and page.url == url:
                body = page.locator("body").inner_text(timeout=800)
                if has_content([body]):
                    return content_words(body)
            return frozenset()
        finally:
            other.close()
