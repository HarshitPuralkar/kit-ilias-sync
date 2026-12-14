"""One sync run: snapshot, crawl through PFERD, keep old versions, record, report."""

import logging
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePath

from . import naming, notify, paths, pferd_bridge, rules
from .config import Config, Course
from .state import State
from .versions import Snapshot

log = logging.getLogger(__name__)


@dataclass
class CourseOutcome:
    course: str
    added: list[PurePath] = field(default_factory=list)
    changed: list[PurePath] = field(default_factory=list)
    versions_kept: list[Path] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


@dataclass
class Summary:
    outcomes: list[CourseOutcome]
    skipped: list[str]  # courses without an ILIAS id yet
    failed: bool
    report_path: Path | None = None

    @property
    def added(self) -> int:
        return sum(len(o.added) for o in self.outcomes)

    @property
    def changed(self) -> int:
        return sum(len(o.changed) for o in self.outcomes)

    def headline(self) -> str:
        parts = []
        for o in self.outcomes:
            bits = []
            if o.added:
                bits.append(f"{len(o.added)} new")
            if o.changed:
                bits.append(f"{len(o.changed)} updated")
            if bits:
                parts.append(f"{' and '.join(bits)} in {o.course}")
        return "; ".join(parts) if parts else "Nothing new"


def write_report(summary: Summary, when: datetime, root: Path) -> Path:
    paths.reports_dir().mkdir(parents=True, exist_ok=True)
    path = paths.reports_dir() / f"{when.strftime('%Y-%m-%dT%H-%M')}.md"
    lines = [f"# ilias-sync, {when.strftime('%a %d %b %Y, %H:%M')}", "", summary.headline() + ".", ""]
    for o in summary.outcomes:
        if not (o.added or o.changed or o.errors):
            continue
        lines.append(f"## {o.course}")
        for p in o.added:
            lines.append(f"- new: [{p}]({(root / o.course / p).as_uri()})")
        for p in o.changed:
            lines.append(f"- updated: [{p}]({(root / o.course / p).as_uri()}) (old copy kept in .versions/)")
        for e in o.errors:
            lines.append(f"- error: {e}")
        lines.append("")
    if summary.skipped:
        lines.append("Skipped (no ILIAS id yet, run `ilias-sync discover`): " + ", ".join(summary.skipped))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def give_proper_names(course: Course, root: Path, added: list[PurePath], state: State) -> list[PurePath]:
    """Rename newly downloaded files to Lec_NN_Topic.pdf etc. Returns their final paths."""
    folder = course.folder(root)
    taken = set(state.tracked_files(course.name))
    final: list[PurePath] = []
    for sorted_path in added:
        target = naming.nice_name(sorted_path, course.name, folder / sorted_path)
        if target == sorted_path:
            state.record_file(course.name, str(sorted_path), "downloaded")
            final.append(sorted_path)
            continue
        target = naming.unique(target, taken | {str(p) for p in final})
        while (folder / target).exists():
            target = naming.unique(target, taken | {str(target)})
        (folder / target).parent.mkdir(parents=True, exist_ok=True)
        os.rename(folder / sorted_path, folder / target)
        _remove_empty_parents(folder / sorted_path, stop=folder)
        state.add_rename(course.name, rules.Rename(str(sorted_path), str(target)))
        taken.add(str(target))
        final.append(target)
    return final


def _remove_empty_parents(path: Path, stop: Path) -> None:
    parent = path.parent
    while parent != stop and stop in parent.parents:
        try:
            parent.rmdir()  # only succeeds when empty
        except OSError:
            return
        parent = parent.parent


def _spec(cfg: Config, course: Course, state: State) -> pferd_bridge.CrawlSpec:
    folder = course.folder(cfg.root)
    folder.mkdir(parents=True, exist_ok=True)
    return pferd_bridge.CrawlSpec(
        name=course.crawler_name,
        target=str(course.id),
        output_dir=folder,
        transform=rules.generate(course, state.adoptions(course.name), state.renames(course.name)),
    )


def run_sync(cfg: Config, state: State, *, only: list[str] | None = None, verbose: bool = False) -> Summary:
    started = datetime.now()
    run_id = state.start_run()
    courses = [c for c in cfg.courses if not only or c.name in only or c.crawler_name in only]
    ready = [c for c in courses if c.id]
    skipped = [c.name for c in courses if not c.id]

    snapshots: dict[str, Snapshot] = {}
    try:
        for c in ready:
            snap = Snapshot(c.folder(cfg.root), paths.snapshots_dir() / c.crawler_name)
            snap.take(state.tracked_files(c.name))
            snapshots[c.name] = snap

        specs = [_spec(cfg, c, state) for c in ready]
        result, _ = pferd_bridge.run(cfg, specs, verbose=verbose) if specs else (
            pferd_bridge.RunResult({}, False),
            {},
        )

        outcomes: list[CourseOutcome] = []
        for c in ready:
            r = result.crawls.get(c.crawler_name, pferd_bridge.CrawlResult(errors=["no result"]))
            o = CourseOutcome(c.name, changed=r.changed, errors=r.errors)
            o.versions_kept = snapshots[c.name].keep_versions(r.changed, when=started)
            for p in r.changed:
                state.record_file(c.name, str(p), "downloaded")
            o.added = give_proper_names(c, cfg.root, r.added, state)
            outcomes.append(o)

        summary = Summary(outcomes, skipped, failed=result.failed)
        if summary.added or summary.changed or summary.failed:
            summary.report_path = write_report(summary, started, cfg.root)
        state.finish_run(
            run_id,
            "failed" if summary.failed else "ok",
            summary.added,
            summary.changed,
            summary.headline(),
        )
    except Exception as e:
        state.finish_run(run_id, "failed", 0, 0, f"{type(e).__name__}: {e}")
        if cfg.notify:
            notify.notify("ilias-sync failed", str(e)[:200], subtitle="See ~/.ilias-sync/logs")
        raise
    finally:
        for snap in snapshots.values():
            snap.discard()

    if cfg.notify:
        if summary.failed:
            errs = [e for o in summary.outcomes for e in o.errors]
            notify.notify(
                "ilias-sync: some courses failed",
                (errs[0] if errs else "See the log")[:200],
                subtitle=summary.headline() if (summary.added or summary.changed) else None,
            )
        elif summary.added or summary.changed:
            notify.notify("ilias-sync", summary.headline())
    return summary
