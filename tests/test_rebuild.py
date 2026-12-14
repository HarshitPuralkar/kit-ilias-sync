from ilias_sync import rebuild
from ilias_sync.config import parse
from ilias_sync.rules import AdoptionPair, Rename
from ilias_sync.state import State


def test_only_downloaded_files_are_removed(tmp_path):
    cfg = parse({"root": str(tmp_path), "username": "u", "course": [{"name": "Algorithms II", "id": 1}]})
    course = cfg.courses[0]
    folder = tmp_path / "Algorithms II"
    for rel in ["Lectures/Lec_01_Mine.pdf", "Lectures/Old/Lec_02.pdf", "Lectures/notes.txt"]:
        (folder / rel).parent.mkdir(parents=True, exist_ok=True)
        (folder / rel).write_text(rel)
    state = State(tmp_path / "s.sqlite")
    state.add_adoption(course.name, AdoptionPair("Slides/01.pdf", "Lectures/Lec_01_Mine.pdf"), "x")
    state.add_rename(course.name, Rename("Lectures/Slides/02.pdf", "Lectures/Old/Lec_02.pdf"))
    state.record_file(course.name, "Lectures/gone.pdf", "downloaded")

    plan = rebuild.plan(cfg, state, course)
    assert plan.delete == ["Lectures/Old/Lec_02.pdf"]
    assert plan.missing == ["Lectures/gone.pdf"]
    assert "Lec_02.pdf" in rebuild.format_plan(plan)

    rebuild.apply(cfg, state, plan)
    assert (folder / "Lectures/Lec_01_Mine.pdf").exists()
    assert (folder / "Lectures/notes.txt").exists()
    assert not (folder / "Lectures/Old").exists()
    assert state.renames(course.name) == []
    assert state.tracked_files(course.name) == ["Lectures/Lec_01_Mine.pdf"]
    assert len(state.adoptions(course.name)) == 1
