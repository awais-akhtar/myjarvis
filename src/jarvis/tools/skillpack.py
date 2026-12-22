"""Builds the five skill packs and gathers their tools."""
from .skills_brain import BrainSkills
from .skills_calc import CalcSkills
from .skills_decide import DecideSkills
from .skills_diagnose import DiagnoseSkills
from .skills_files import FileSkills
from .skills_life import LifeSkills
from .skills_machine import MachineSkills
from .skills_media import MediaSkills
from .skills_repair import RepairSkills
from .skills_system import SystemSkills
from .skills_text import TextSkills
from .skills_tracker import TrackerSkills
from .system import clipboard

PACKS = (BrainSkills, FileSkills, SystemSkills, LifeSkills, MediaSkills, RepairSkills, CalcSkills, TextSkills,
         TrackerSkills, DecideSkills, MachineSkills, DiagnoseSkills)
ACTIONS = frozenset().union(*(pack.ACTIONS for pack in PACKS))


def _speak(text: str) -> None:
    from ..voice.synthesis import speak
    speak(text)


def build_skills(data_dir, timers) -> dict:
    """One long-lived instance of each pack, so stopwatches and remembered wallpapers survive between commands."""
    packs = (BrainSkills(), FileSkills(data_dir), SystemSkills(),
             LifeSkills(data_dir, timers, clipboard_set=lambda text: clipboard("set", text)), MediaSkills(),
             RepairSkills(speak=_speak, clipboard=lambda: clipboard("get")), CalcSkills(),
             TextSkills(clipboard=lambda: clipboard("get"), copy=lambda text: clipboard("set", text)),
             TrackerSkills(data_dir), DecideSkills(copy=lambda text: clipboard("set", text)), MachineSkills(),
             DiagnoseSkills())
    tools = {}
    for pack in packs:
        tools.update(pack.tools())
    return tools
