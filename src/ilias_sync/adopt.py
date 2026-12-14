"""Pair files you already downloaded with their ILIAS items, so they are never downloaded again.

How it works, per course:

1. Download the course once, unsorted, into a staging folder (~/.ilias-sync/staging).
2. Hash every staged file and every file already in the course folder (SHA-256).
3. Byte-identical files are pairs. Your file keeps its name. If it is not yet inside the
   bucket (Lectures/ or Exercises/) the sorting rules would put it in, it moves there
   (top level of the bucket, like every renamed download).
4. After you confirm, each pair becomes an exact PFERD rule, ILIAS path -> your file,
   so PFERD sees the file as already present. The staging folder is deleted.

Local files with no ILIAS twin (your notes, renamed edits) are left exactly where they are.
"""

import hashlib
import shutil
from dataclasses import dataclass
from pathlib import Path, PurePath

from . import naming, paths, pferd_bridge, rules
from .config import Config, Course
from .state import State

SKIP_DIRS = {".versions", ".git"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def index_folder(folder: Path) -> dict[str, list[str]]:
    """sha256 -> relative paths of the visible files under folder."""
    out: dict[str, list[str]] = {}
    if not folder.exists():
        return out
    for p in sorted(folder.rglob("*")):
        rel = p.relative_to(folder)
        if not p.is_file() or any(part.startswith(".") or part in SKIP_DIRS for part in rel.parts):
            continue
        out.setdefault(sha256(p), []).append(str(rel))
    return out


@dataclass
class Move:
    ilias_path: str
    current: str  # relative to the course folder
    target: str  # relative to the course folder (== current when it stays)
    sha256: str
    by_name: bool = False  # paired by name only: ILIAS has different bytes

    @property
    def moves(self) -> bool:
        return self.current != self.target


@dataclass
class NewItem:
    ilias_path: str  # raw path on ILIAS
    lands_at: str  # sorted and renamed, relative to the course folder


@dataclass
class AdoptPlan:
    course: Course
    pairs: list[Move]
    local_only: list[str]  # your files with no ILIAS twin, left alone
    ilias_only: list[NewItem]  # ILIAS items you don't have yet, downloaded by the next run


def plan(
    course: Course,
    staged: dict[str, list[str]],
    local: dict[str, list[str]],
    staging_dir: Path | None = None,
) -> AdoptPlan:
    sort_rules = rules.generate(course)
    raw_paths = sorted(p for ps in staged.values() for p in ps)
    sorted_to = rules.preview(sort_rules, raw_paths)

    # 1. Byte-identical files.
    pairs: list[Move] = []
    matched_local: set[str] = set()
    unmatched: list[tuple[str, str]] = []  # (raw ilias path, sorted path)
    for digest, ilias_paths in staged.items():
        locals_ = [p for p in local.get(digest, []) if p not in matched_local]
        for ilias_path in ilias_paths:
            sorted_path = sorted_to.get(ilias_path)
            if not locals_:
                if sorted_path is not None:
                    unmatched.append((ilias_path, sorted_path))
                continue
            current = locals_.pop(0)
            matched_local.add(current)
            pairs.append(Move(ilias_path, current, _target(current, sorted_path), digest))

    # 2. Where each remaining ILIAS item would land after sorting and renaming. When that
    #    is exactly one of your files (e.g. your Exercise_Sheet_03.pdf for blatt_03.pdf),
    #    it is the same document in another version: pair them by name, so it is not
    #    downloaded a second time as Exercise_Sheet_03_2.pdf. If ILIAS's copy is newer, the
    #    next run updates the file and keeps yours in .versions/.
    hash_of = {p: d for d, ps in local.items() for p in ps}
    taken = {m.target for m in pairs} | set(hash_of)
    new_items: list[NewItem] = []
    for ilias_path, sorted_path in sorted(unmatched):
        source = staging_dir / ilias_path if staging_dir else None
        lands = str(naming.nice_name(PurePath(sorted_path), course.name, source))
        if lands in hash_of and lands not in matched_local:
            matched_local.add(lands)
            pairs.append(Move(ilias_path, lands, lands, hash_of[lands], by_name=True))
            continue
        lands = str(naming.unique(PurePath(lands), taken))
        taken.add(lands)
        new_items.append(NewItem(ilias_path, lands))

    # Two pairs must never land on the same file name.
    fixed = {m.target for m in pairs if not m.moves}
    for m in pairs:
        if m.moves:
            while m.target in fixed:
                t = PurePath(m.target)
                m.target = str(t.with_name(f"{t.stem} (2){t.suffix}"))
            fixed.add(m.target)

    local_only = sorted(p for p in hash_of if p not in matched_local)
    return AdoptPlan(course, sorted(pairs, key=lambda m: m.target), local_only, new_items)


def _target(current: str, sorted_path: str | None) -> str:
    """Where your file should live: keep it if it is already in the right bucket."""
    if sorted_path is None:
        return current  # the rules would skip this item; leave your copy alone
    bucket = PurePath(sorted_path).parts[0]
    cur = PurePath(current)
    if cur.parts[0] == bucket:
        return current
    return str(PurePath(bucket) / cur.name)


def stage_course(cfg: Config, course: Course, *, verbose: bool = False) -> Path:
    staging = paths.staging_dir() / course.crawler_name
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    spec = pferd_bridge.CrawlSpec(
        name=f"stage-{course.crawler_name}", target=str(course.id), output_dir=staging, transform=""
    )
    result, _ = pferd_bridge.run(cfg, [spec], verbose=verbose)
    if result.failed:
        errors = result.crawls[spec.name].errors
        raise RuntimeError(f"Could not download {course.name} for matching: {'; '.join(errors) or 'see log'}")
    return staging


def apply(cfg: Config, state: State, p: AdoptPlan) -> None:
    folder = p.course.folder(cfg.root)
    for m in p.pairs:
        if m.moves:
            dst = folder / m.target
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(folder / m.current), str(dst))
        state.add_adoption(p.course.name, rules.AdoptionPair(m.ilias_path, m.target), m.sha256)


def format_plan(p: AdoptPlan) -> str:
    out = [f"{p.course.name}: {len(p.pairs)} of your files match ILIAS items."]
    for m in p.pairs:
        if m.by_name:
            out.append(f"  keep  {m.current}   (same name as ILIAS {m.ilias_path}, different version)")
        elif m.moves:
            out.append(f"  move  {m.current}  ->  {m.target}")
        else:
            out.append(f"  keep  {m.current}")
    if p.ilias_only:
        out.append(f"  {len(p.ilias_only)} ILIAS items you don't have yet (downloaded on the next run as):")
        width = max(len(n.lands_at) for n in p.ilias_only)
        out.extend(f"    + {n.lands_at:<{width}}  <- {n.ilias_path}" for n in p.ilias_only)
    if p.local_only:
        out.append(f"  {len(p.local_only)} of your files have no ILIAS twin and stay where they are:")
        out.extend(f"    = {x}" for x in p.local_only)
    if any(m.by_name for m in p.pairs):
        out.append(
            "  Files kept by name: if ILIAS's version is newer, the next run updates them and keeps"
            " yours in .versions/."
        )
    return "\n".join(out)
