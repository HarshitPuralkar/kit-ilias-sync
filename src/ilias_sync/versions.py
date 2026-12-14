"""Keep the old copy of a file when a lecturer re-uploads it.

Before a run, every tracked file is cloned into a snapshot folder. On macOS (APFS) that is
`cp -c`, a copy-on-write clone: instant, and it takes no space until one side changes.
After the run, clones of files PFERD reports as changed move to `.versions/` beside the
file; the rest of the snapshot is deleted.
"""

import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path, PurePath


def _clone(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform == "darwin":
        result = subprocess.run(["cp", "-c", "-p", str(src), str(dst)], capture_output=True)
        if result.returncode == 0:
            return
    shutil.copy2(src, dst)  # other filesystems, or clone not supported


class Snapshot:
    def __init__(self, course_folder: Path, snapshot_dir: Path):
        self.course_folder = course_folder
        self.dir = snapshot_dir

    def take(self, tracked: list[str]) -> int:
        shutil.rmtree(self.dir, ignore_errors=True)
        count = 0
        for rel in tracked:
            src = self.course_folder / rel
            if src.is_file():
                _clone(src, self.dir / rel)
                count += 1
        return count

    def keep_versions(self, changed: list[PurePath], when: datetime | None = None) -> list[Path]:
        """Move the pre-run copy of each changed file to .versions/. Returns the new paths."""
        stamp = (when or datetime.now()).strftime("%Y-%m-%d_%H%M")
        kept: list[Path] = []
        for rel in changed:
            old = self.dir / rel
            if not old.is_file():
                continue  # new file, or not tracked before: nothing to keep
            target_dir = self.course_folder / PurePath(rel).parent / ".versions"
            target_dir.mkdir(parents=True, exist_ok=True)
            p = PurePath(rel)
            target = target_dir / f"{p.stem}.{stamp}{p.suffix}"
            n = 1
            while target.exists():
                n += 1
                target = target_dir / f"{p.stem}.{stamp}-{n}{p.suffix}"
            shutil.move(str(old), str(target))
            kept.append(target)
        return kept

    def discard(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)
