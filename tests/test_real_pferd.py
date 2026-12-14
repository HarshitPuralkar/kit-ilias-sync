"""Runs the real PFERD engine with its `local` crawler standing in for ILIAS.

Same transforms, same output directory logic and same report as a KIT run; only the
source is a folder instead of the website.
"""

from pathlib import Path

import os
import time

from ilias_sync import sync
from ilias_sync.config import parse
from ilias_sync.state import State


def make_ilias(root: Path, files: dict[str, bytes]) -> None:
    for rel, data in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)


def use_local_source(monkeypatch, fake_ilias: Path) -> None:
    original = sync._spec

    def spec(cfg, course, state):
        s = original(cfg, course, state)
        s.type, s.target = "local", str(fake_ilias)
        return s

    monkeypatch.setattr(sync, "_spec", spec)


def test_sorting_renaming_and_rerun(tmp_path, monkeypatch):
    fake = tmp_path / "ilias"
    make_ilias(
        fake,
        {
            "Vorlesung/Vorlesung 03 - Shortest Paths.pdf": b"lec3",
            "Übungen/Blatt 1/Lösung.pdf": b"sol1",
            "Übungen/Blatt 2/Lösung.pdf": b"sol2",
            "Literatur/paper.pdf": b"paper",
            "Organisatorisches.txt": b"org",
            "Übungen/Blatt 1/feedback.md": b"your mark",
            "Übungen/Blatt 1/Submission/mine.pdf": b"mine",
            "Vorlesung (WS 2025-2026)/Vorlesung 03.pdf": b"last year",
        },
    )
    cfg = parse({"root": str(tmp_path / "SM"), "username": "u", "notify": False,
                 "course": [{"name": "Algorithms II", "id": 1}]})
    state = State(tmp_path / "s.sqlite")
    use_local_source(monkeypatch, fake)

    s1 = sync.run_sync(cfg, state)
    course = tmp_path / "SM" / "Algorithms II"
    files = sorted(str(p.relative_to(course)) for p in course.rglob("*") if p.is_file() and not p.name.startswith("."))
    assert files == [
        "Exercises/Exercise_Sheet_01_Solutions.pdf",
        "Exercises/Exercise_Sheet_02_Solutions.pdf",
        "Lectures/Lec_03_Shortest_Paths.pdf",
        "Lectures/Paper.pdf",
    ]
    assert s1.added == 4

    # Second run: nothing new, nothing downloaded again despite the renames.
    s2 = sync.run_sync(cfg, state)
    assert (s2.added, s2.changed) == (0, 0)

    # A new upload shows up on the third run.
    make_ilias(fake, {"Übungen/Blatt 3/Lösung.pdf": b"sol3"})
    s3 = sync.run_sync(cfg, state)
    assert [str(p) for p in s3.outcomes[0].added] == ["Exercises/Exercise_Sheet_03_Solutions.pdf"]

    # The lecturer re-uploads lecture 3: the new version replaces it, the old one is kept.
    newer = fake / "Vorlesung/Vorlesung 03 - Shortest Paths.pdf"
    newer.write_bytes(b"lec3 v2")
    future = time.time() + 3600
    os.utime(newer, (future, future))
    s4 = sync.run_sync(cfg, state)
    assert [str(p) for p in s4.outcomes[0].changed] == ["Lectures/Lec_03_Shortest_Paths.pdf"]
    assert (course / "Lectures/Lec_03_Shortest_Paths.pdf").read_bytes() == b"lec3 v2"
    (old,) = (course / "Lectures/.versions").iterdir()
    assert old.read_bytes() == b"lec3"

    # Rebuild: downloaded files go (adopted ones would stay), the next run fetches them again.
    from ilias_sync import rebuild

    plan = rebuild.plan(cfg, state, cfg.courses[0])
    assert "Lectures/Lec_03_Shortest_Paths.pdf" in plan.delete
    rebuild.apply(cfg, state, plan)
    assert not (course / "Lectures/Lec_03_Shortest_Paths.pdf").exists()
    assert (course / "Lectures/.versions").exists()  # history is kept
    s5 = sync.run_sync(cfg, state)
    assert s5.added == 5
    assert (course / "Lectures/Lec_03_Shortest_Paths.pdf").read_bytes() == b"lec3 v2"
