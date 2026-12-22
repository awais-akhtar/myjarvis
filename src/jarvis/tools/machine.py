"""Whole-computer switches: sound, colour theme, radios, display mode and power."""
import re
import subprocess

from . import child_process
from .system import _powershell

SOUND_ACTIONS = ("get", "mute", "unmute")
THEMES = {"dark": 0, "light": 1}
THEME_KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
DISPLAY_MODES = {"extend": "/extend", "duplicate": "/clone", "main only": "/internal", "second only": "/external"}
RADIOS = {"wifi": "WiFi", "bluetooth": "Bluetooth"}
# Waiting a minute before a shutdown or restart leaves time to say "cancel shutdown".
POWER = {
    "sleep": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
    "shut down": ["shutdown.exe", "/s", "/t", "60"],
    "restart": ["shutdown.exe", "/r", "/t", "60"],
    "cancel": ["shutdown.exe", "/a"],
}
# The three plans every Windows has: their fixed ids. A computer may offer fewer, or a vendor's own.
POWER_PLANS = {"saver": "a1841308-3541-4fab-bc81-f71556f20b4a", "balanced": "381b4222-f694-41f0-9685-ff5bb260df2e",
               "performance": "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"}
POWERCFG = child_process.system32("powercfg.exe")
# Fixed script; the radio kind and wanted state reach it through JARVIS_TEXT as "Kind State".
RADIO_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$kind, $state = $env:JARVIS_TEXT -split ' '
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and
    $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($operation, $type) { $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation))
    $task.Wait(10000) | Out-Null; $task.Result }
[Windows.Devices.Radios.Radio, Windows.System.Devices, ContentType = WindowsRuntime] | Out-Null
Await ([Windows.Devices.Radios.Radio]::RequestAccessAsync()) ([Windows.Devices.Radios.RadioAccessStatus]) | Out-Null
$all = Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) `
    ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])
$radio = $all | Where-Object { $_.Kind -eq $kind } | Select-Object -First 1
if (-not $radio) { 'Missing'; exit }
if ($state) { Await ($radio.SetStateAsync($state)) ([Windows.Devices.Radios.RadioAccessStatus]) | Out-Null }
$radio.State
"""


def _endpoint():
    from .screenmap import _join_com
    _join_com()  # tools, timers and undo call this from fresh threads, where COM is not yet set up
    from pycaw.pycaw import AudioUtilities
    return AudioUtilities.GetSpeakers().EndpointVolume


def app_mixer(app: str, instance: str = ""):
    """Select one active audio session, never another process with a similar name."""
    from .screenmap import _join_com
    from .skills_system import _stem
    _join_com()
    import psutil
    from pycaw.pycaw import AudioUtilities

    matches = []
    for session in AudioUtilities.GetAllSessions():
        try:
            if session.State == 1 and session.Process and _stem(session.Process.name()) == _stem(app):
                matches.append(session)
        except psutil.Error:
            continue
    if len(matches) != 1 or (instance and matches[0].InstanceIdentifier != instance):
        raise ValueError(f"I need one active audio session for {app}. Start playback in that application.")
    return matches[0]


def sound(action: str, app: str = ""):
    """Report the volume, or mute or unmute. Unlike the mute key, asking twice does not undo it."""
    if action not in SOUND_ACTIONS:
        raise ValueError("Sound actions are get, mute and unmute")
    endpoint = app_mixer(app).SimpleAudioVolume if app else _endpoint()
    if action != "get":
        endpoint.SetMute(action == "mute", None)
    level = round((endpoint.GetMasterVolume() if app else endpoint.GetMasterVolumeLevelScalar()) * 100)
    muted = bool(endpoint.GetMute())
    return {"volume": level, "muted": muted, "say": f"Volume is {level} percent{', muted' if muted else ''}.",
            "verified": action == "get" or muted == (action == "mute")}


def _theme_values() -> list[int]:
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, THEME_KEY) as key:
        return [winreg.QueryValueEx(key, name)[0] for name in ("AppsUseLightTheme", "SystemUsesLightTheme")]


def theme(mode: str):
    """Switch Windows and apps between dark and light mode."""
    import ctypes
    import winreg
    if mode not in THEMES:
        raise ValueError("The theme is dark or light")
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, THEME_KEY, 0, winreg.KEY_SET_VALUE) as key:
        for name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, THEMES[mode])
    # Tell running programs that the colours changed (WM_SETTINGCHANGE to all windows).
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "ImmersiveColorSet", 0x0002, 2000, None)
    return {"theme": mode, "say": f"Switched to {mode} mode.", "verified": _theme_values() == [THEMES[mode]] * 2}


def wifi_link():
    """Read the OS connectivity assessment for Wi-Fi only, without requesting an SSID or sending probes."""
    value = _powershell("""
$ErrorActionPreference = 'Stop'
$wifi = @(Get-NetAdapter -Physical | Where-Object { $_.NdisPhysicalMedium -in 1,9 })
$up = @($wifi | Where-Object { $_.Status -eq 'Up' })
if (!$wifi.Count) { 'unknown'; return }
if (!$up.Count) { 'disconnected'; return }
$profiles = @(Get-NetConnectionProfile | Where-Object { $_.InterfaceIndex -in $up.InterfaceIndex })
if (!$profiles.Count) { 'unknown'; return }
if ($profiles | Where-Object { $_.IPv4Connectivity -eq 'Internet' -or $_.IPv6Connectivity -eq 'Internet' }) {
    'internet'
} else { 'local' }
""").strip()
    if value not in {"internet", "disconnected", "local", "unknown"}:
        value = "unknown"
    return {"link": value, "verified": value != "unknown"}


def radio(name: str, state: str = ""):
    """Read Wi-Fi or Bluetooth, or turn it on or off."""
    if name not in RADIOS or state not in {"", "on", "off"}:
        raise ValueError("Radios are wifi and bluetooth, and the state is on or off")
    observed = _powershell(RADIO_SCRIPT, f"{RADIOS[name]} {state.title()}".strip()).splitlines()[-1].strip().lower()
    label = "Wi-Fi" if name == "wifi" else "Bluetooth"
    if observed == "missing":
        raise RuntimeError(f"This computer reports no {label} radio")
    return {"radio": name, "state": observed, "say": f"{label} is {observed}.",
            "verified": not state or observed == state}


def display_mode(mode: str):
    """Extend or duplicate the desktop, or use only one screen."""
    if mode not in DISPLAY_MODES:
        raise ValueError("Display modes: " + ", ".join(DISPLAY_MODES))
    subprocess.run(["DisplaySwitch.exe", DISPLAY_MODES[mode]], check=True, timeout=30)
    return {"display": mode, "say": f"Asked Windows for the {mode} display mode."}


def active_power_plan() -> str:
    """The id of the Windows power plan in use, or "" when Windows would not say."""
    found = re.search(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}",
                      child_process.run([POWERCFG, "/getactivescheme"], 10).stdout, re.I)
    return found[0].lower() if found else ""


def power_plan(plan: str = ""):
    """Say which power plan is in use, or switch to saver, balanced or performance."""
    names = {guid: name for name, guid in POWER_PLANS.items()}
    if plan and plan not in POWER_PLANS:
        raise ValueError("Power plans are " + ", ".join(POWER_PLANS))
    if plan:
        done = child_process.run([POWERCFG, "/setactive", POWER_PLANS[plan]], 10)
        if done.returncode:
            return {"say": f"Windows would not switch to the {plan} power plan on this computer.", "verified": False}
    current = active_power_plan()
    if plan:
        worked = current == POWER_PLANS[plan]
        return {"plan": names.get(current, "custom"), "verified": worked,
                "say": f"Switched to the {plan} power plan." if worked else
                f"I asked for the {plan} power plan but Windows reports {names.get(current, 'another plan')}."}
    return {"plan": names.get(current, "custom"), "verified": bool(current),
            "say": f"The {names[current]} power plan is in use." if current in names else
            "A custom power plan is in use." if current else "I could not read the power plan."}


def restore_power_plan(guid: str) -> bool:
    return not child_process.run([POWERCFG, "/setactive", guid], 10).returncode and active_power_plan() == guid


def power(action: str):
    """Sleep, or shut down or restart after a minute, or cancel a pending shutdown."""
    if action not in POWER:
        raise ValueError("Power actions are sleep, shut down, restart and cancel")
    done = subprocess.run(POWER[action], capture_output=True, text=True, timeout=30, check=False)
    if done.returncode:
        raise RuntimeError(done.stderr.strip()[:200] or "Windows refused")
    later = " in one minute. Say 'cancel shutdown' to stop it" if action in {"shut down", "restart"} else ""
    return {"power": action, "say": f"{action.capitalize()}{later}.", "verified": True}
