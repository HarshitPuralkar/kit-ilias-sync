"""The whole run with PFERD replaced by a fake that writes files like PFERD would."""

from pathlib import PurePath

from ilias_sync import pferd_bridge, sync
from ilias_sync.config import parse
from ilias_sync.state import State


def make_cfg(tmp_path):
    return parse(
        {
            "root": str(tmp_path / "Study Material"),
            "username": "u",
            "notify": False,
            "course": [{"name": "Algorithms II", "id": 11}, {"name": "Robotics I"}],
        }
    )


def fake_pferd(files_by_run):
    """Each call writes the next run's files and reports them as added/changed."""
    calls = iter(files_by_run)
    seen_transforms = []

    def run(cfg, specs, verbose=False):
        files = next(calls)
        crawls = {}
        for spec in specs:
            seen_transforms.append(spec.transform)
            res = pferd_bridge.CrawlResult()
            for rel, (data, kind) in files.items():
                p = spec.output_dir / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
                (res.added if kind == "added" else res.changed).append(PurePath(rel))
            crawls[spec.name] = res
        return pferd_bridge.RunResult(crawls, failed=False), {}

    return run, seen_transforms


def test_two_runs(tmp_path, monkeypatch):
    cfg = make_cfg(tmp_path)
    state = State(tmp_path / "s.sqlite")
    run, transforms = fake_pferd(
        [
            {
                "Lectures/Vorlesung 03 - Shortest Paths.pdf": (b"v1", "added"),
                "Exercises/Blatt 3/Lösung.pdf": (b"s3", "added"),
            },
            {"Lectures/Lec_03_Shortest_Paths.pdf": (b"v2", "changed")},
        ]
    )
    monkeypatch.setattr(pferd_bridge, "run", run)

    s1 = sync.run_sync(cfg, state)
    course = tmp_path / "Study Material" / "Algorithms II"
    assert s1.skipped == ["Robotics I"]
    assert sorted(map(str, s1.outcomes[0].added)) == [
        "Exercises/Exercise_Sheet_03_Solutions.pdf",
        "Lectures/Lec_03_Shortest_Paths.pdf",
    ]
    assert (course / "Lectures/Lec_03_Shortest_Paths.pdf").read_bytes() == b"v1"
    assert not (course / "Exercises/Blatt 3").exists()  # emptied folder removed
    assert s1.headline() == "2 new in Algorithms II"
    assert s1.report_path and s1.report_path.exists()

    s2 = sync.run_sync(cfg, state)
    # The second run's rules map the old ILIAS name onto the renamed file ...
    assert '"Exercises/Blatt 3/Lösung.pdf" -exact-> "Exercises/Exercise_Sheet_03_Solutions.pdf"' in transforms[1]
    # ... and an updated file keeps its old copy.
    assert s2.headline() == "1 updated in Algorithms II"
    versions = list((course / "Lectures/.versions").iterdir())
    assert len(versions) == 1 and versions[0].read_bytes() == b"v1"
    assert [r.status for r in state.recent_runs()] == ["ok", "ok"]


def test_failure_is_recorded(tmp_path, monkeypatch):
    cfg = make_cfg(tmp_path)
    state = State(tmp_path / "s.sqlite")

    def boom(*a, **k):
        raise RuntimeError("KIT IdP changed")

    monkeypatch.setattr(pferd_bridge, "run", boom)
    try:
        sync.run_sync(cfg, state)
    except RuntimeError:
        pass
    r = state.recent_runs(1)[0]
    assert r.status == "failed" and "KIT IdP changed" in r.message
