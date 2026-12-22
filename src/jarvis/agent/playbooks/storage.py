"""A drive that is full or nearly full: free what is safe to free, and show the big files for the rest."""
import re

from ..diagnosis import Cause, Fix, Playbook, Probe, Verdict

LOW_PERCENT = 10.0  # free percent below which the drive counts as nearly full
TEMP_MB = 100
GAIN_GB = 0.05  # free space has to grow by at least this to call a clean-up a fix

TRIGGERS = (
    re.compile(r"(?:my |the )?(?:disk|drive|c: ?drive|storage|hard drive|hard disk|ssd|computer|pc|laptop)? ?"
               r"(?:is |has |getting |keeps )?(?:full|almost full|nearly full|out of space|"
               r"low on (?:disk |storage )?space|running out of (?:disk |storage )?space)", re.I),
    re.compile(r"(?:no|not enough) (?:disk |storage |free )?space(?: left)?", re.I),
)

PROBES = (Probe("load", "system_load"), Probe("temp", "temp_preview"))


def _free(case) -> float:
    return case.fact("load", "free_percent", 100.0)


def _low(case) -> bool:
    return _free(case) < LOW_PERCENT


def _clean(case) -> str:
    case.notes["free_before"] = case.fact("load", "free_gb", 0.0)
    return case.change("temp_clean")


def verify(case) -> Verdict:
    case.read(PROBES[0])
    now = f"{case.fact('load', 'free_gb', 0)} GB ({_free(case):.0f} percent) is free on the main drive."
    if not _low(case):
        return Verdict(True, now)
    gained = case.fact("load", "free_gb", 0.0) - case.notes.get("free_before", case.fact("load", "free_gb", 0.0))
    return Verdict(False, now + (f" That is {gained:.2f} GB more than before." if gained >= GAIN_GB else ""))


PLAYBOOK = Playbook(
    key="storage", title="A full drive", triggers=TRIGGERS, probes=PROBES,
    causes=(
        Cause("temp_buildup", "old temporary files are taking space",
              lambda case: 4.0 if _low(case) and case.fact("temp", "bytes", 0) >= TEMP_MB * 1024 ** 2 else 0.0),
        Cause("big_files", "large files you chose to keep are taking the space",
              lambda case: 2.0 if _low(case) else 0.0),
    ),
    fixes=(Fix("clear_temp", "temp_buildup", "deleted the old temporary files", _clean),),
    verify=verify,
    advice={"big_files": "Ask me for the large files, the duplicate files or the folder sizes, then remove what you "
                         "no longer need. I only ever delete temporary files older than two days."},
)
