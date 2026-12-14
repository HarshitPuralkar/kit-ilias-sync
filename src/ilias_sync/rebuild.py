"""Remove the files ilias-sync downloaded so the next run fetches them again.

Used once after the sorting or naming rules change. Only files the tool downloaded itself
are touched: adopted files, your own notes and the .versions history stay.
"""

import os
from dataclasses import dataclass
from pathlib import Path

from .config import Config, Course
from .state import State


@dataclass
class RebuildPlan:
    course: Course
    delete: list[str]  # relative to the course folder, present on disk
    missing: list[str]  # tracked but already gone


def plan(cfg: Config, state: State, course: Course) -> RebuildPlan:
    folder = course.folder(cfg.root)
    delete, missing = [], []
    for rel in state.downloaded_files(course.name):
        (delete if (folder / rel).is_file() else missing).append(rel)
    return RebuildPlan(course, delete, missing)


def format_plan(p: RebuildPlan) -> str:
    lines = [f"{p.course.name}: {len(p.delete)} downloaded files will be deleted"]
    lines += [f"  - {rel}" for rel in p.delete]
    if p.missing:
        lines.append(f"  ({len(p.missing)} more are already gone and will just be forgotten)")
    return "\n".join(lines)


def apply(cfg: Config, state: State, p: RebuildPlan) -> None:
    folder = p.course.folder(cfg.root)
    for rel in p.delete:
        (folder / rel).unlink(missing_ok=True)
    state.forget_downloads(p.course.name)
    _remove_empty_dirs(folder)


def _remove_empty_dirs(folder: Path) -> None:
    for dirpath, _dirs, _files in sorted(os.walk(folder), key=lambda t: -t[0].count(os.sep)):
        path = Path(dirpath)
        if path == folder or path.name == ".versions":
            continue
        try:
            path.rmdir()  # only succeeds when empty
        except OSError:
            pass
