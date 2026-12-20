"""Builds the five skill packs and gathers their tools."""
from .skills_brain import BrainSkills
from .skills_files import FileSkills
from .skills_life import LifeSkills
from .skills_media import MediaSkills
from .skills_system import SystemSkills
from .system import clipboard

PACKS = (BrainSkills, FileSkills, SystemSkills, LifeSkills, MediaSkills)
ACTIONS = frozenset().union(*(pack.ACTIONS for pack in PACKS))


def build_skills(data_dir, timers) -> dict:
    """One long-lived instance of each pack, so stopwatches and remembered wallpapers survive between commands."""
    packs = (BrainSkills(), FileSkills(data_dir), SystemSkills(),
             LifeSkills(data_dir, timers, clipboard_set=lambda text: clipboard("set", text)), MediaSkills())
    tools = {}
    for pack in packs:
        tools.update(pack.tools())
    return tools
