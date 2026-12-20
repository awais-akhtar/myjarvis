"""Whole-computer switches: sound, colour theme, radios, display mode and power."""
import subprocess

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


def sound(action: str):
    """Report the volume, or mute or unmute. Unlike the mute key, asking twice does not undo it."""
    if action not in SOUND_ACTIONS:
        raise ValueError("Sound actions are get, mute and unmute")
    endpoint = _endpoint()
    if action != "get":
        endpoint.SetMute(action == "mute", None)
    level, muted = round(endpoint.GetMasterVolumeLevelScalar() * 100), bool(endpoint.GetMute())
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


def power(action: str):
    """Sleep, or shut down or restart after a minute, or cancel a pending shutdown."""
    if action not in POWER:
        raise ValueError("Power actions are sleep, shut down, restart and cancel")
    done = subprocess.run(POWER[action], capture_output=True, text=True, timeout=30, check=False)
    if done.returncode:
        raise RuntimeError(done.stderr.strip()[:200] or "Windows refused")
    later = " in one minute. Say 'cancel shutdown' to stop it" if action in {"shut down", "restart"} else ""
    return {"power": action, "say": f"{action.capitalize()}{later}.", "verified": True}
