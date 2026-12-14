"""A launchd agent that runs `ilias-sync run --scheduled` at the configured times.

launchd runs a StartCalendarInterval job once on wake if the Mac was asleep at that time,
so a missed slot is caught up rather than lost. The random delay is added by the run
itself (launchd has no jitter option).
"""

import plistlib
import subprocess
import sys
from pathlib import Path

from . import paths
from .config import Config

LABEL = "de.kit.ilias-sync"


def plist_path() -> Path:
    return Path("~/Library/LaunchAgents").expanduser() / f"{LABEL}.plist"


def build_plist(cfg: Config, python: str | None = None) -> dict:
    python = python or sys.executable
    intervals = []
    for t in cfg.schedule.times:
        hour, minute = (int(x) for x in t.split(":"))
        intervals.append({"Hour": hour, "Minute": minute})
    return {
        "Label": LABEL,
        "ProgramArguments": [python, "-m", "ilias_sync", "run", "--scheduled"],
        "StartCalendarInterval": intervals,
        "StandardOutPath": str(paths.logs_dir() / "launchd.out.log"),
        "StandardErrorPath": str(paths.logs_dir() / "launchd.err.log"),
        "ProcessType": "Background",
        "LowPriorityIO": True,
        "Nice": 10,
    }


def install(cfg: Config) -> Path:
    paths.ensure_app_dirs()
    path = plist_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        uninstall()
    with open(path, "wb") as f:
        plistlib.dump(build_plist(cfg), f)
    subprocess.run(["launchctl", "load", "-w", str(path)], check=True)
    return path


def uninstall() -> bool:
    path = plist_path()
    if not path.exists():
        return False
    subprocess.run(["launchctl", "unload", "-w", str(path)], check=False)
    path.unlink()
    return True


def is_installed() -> bool:
    return plist_path().exists()
