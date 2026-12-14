from ilias_sync import adopt
from ilias_sync.state import State


def write(root, rel, data):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)


def test_plan_and_apply(tmp_path, course):
    staging, mine = tmp_path / "staging", tmp_path / "Algorithms II"
    # What ILIAS has (raw paths)
    write(staging, "Vorlesung/Vorlesung 3.pdf", b"lec3")
    write(staging, "Vorlesung/Vorlesung 7.pdf", b"lec7")
    write(staging, "Übungen/Blatt 1/Lösung.pdf", b"sol1")
    write(staging, "Literatur/paper.pdf", b"paper")
    # What Harshit already has, renamed by hand
    write(mine, "Lec_03_Shortest_Path_Algorithms.pdf", b"lec3")
    write(mine, "Exercises/Exercise_Sheet_01_Solutions.pdf", b"sol1")
    write(mine, "my notes.txt", b"notes")
    write(mine, ".versions/old.pdf", b"lec7")  # hidden folders are never matched

    plan = adopt.plan(course, adopt.index_folder(staging), adopt.index_folder(mine))
    by_ilias = {m.ilias_path: m for m in plan.pairs}
    assert by_ilias["Vorlesung/Vorlesung 3.pdf"].target == "Lectures/Lec_03_Shortest_Path_Algorithms.pdf"
    assert not by_ilias["Übungen/Blatt 1/Lösung.pdf"].moves  # already in Exercises/
    assert plan.ilias_only == ["Vorlesung/Vorlesung 7.pdf"]  # paper.pdf would be skipped anyway
    assert plan.local_only == ["my notes.txt"]

    course.name = "Algorithms II"
    cfg = type("Cfg", (), {"root": tmp_path})()
    state = State(tmp_path / "s.sqlite")
    adopt.apply(cfg, state, plan)
    assert (mine / "Lectures/Lec_03_Shortest_Path_Algorithms.pdf").read_bytes() == b"lec3"
    assert not (mine / "Lec_03_Shortest_Path_Algorithms.pdf").exists()
    assert {p.ilias_path for p in state.adoptions("Algorithms II")} == set(by_ilias)
    assert "Lectures/Lec_03_Shortest_Path_Algorithms.pdf" in state.tracked_files("Algorithms II")
    assert "move" in adopt.format_plan(plan)
