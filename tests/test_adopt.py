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
    # What the student already has, renamed by hand
    write(mine, "Lec_03_Shortest_Path_Algorithms.pdf", b"lec3")
    write(mine, "Exercises/Exercise_Sheet_01_Solutions.pdf", b"sol1")
    write(mine, "my notes.txt", b"notes")
    write(mine, ".versions/old.pdf", b"lec7")  # hidden folders are never matched

    plan = adopt.plan(course, adopt.index_folder(staging), adopt.index_folder(mine))
    by_ilias = {m.ilias_path: m for m in plan.pairs}
    assert by_ilias["Vorlesung/Vorlesung 3.pdf"].target == "Lectures/Lec_03_Shortest_Path_Algorithms.pdf"
    assert not by_ilias["Übungen/Blatt 1/Lösung.pdf"].moves  # already in Exercises/
    assert [(n.ilias_path, n.lands_at) for n in plan.ilias_only] == [
        ("Literatur/paper.pdf", "Lectures/Paper.pdf"),  # any PDF counts as lecture material
        ("Vorlesung/Vorlesung 7.pdf", "Lectures/Lec_07.pdf"),
    ]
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


def test_new_items_show_final_names_and_pair_by_name(tmp_path, course):
    """The real Algorithms II layout from the first adopt run."""
    staging, mine = tmp_path / "staging", tmp_path / "Algorithms II"
    write(staging, "Lecture/Slides/01_algorithm_engineering.pdf", b"l1")
    write(staging, "Lecture/Slides/07_randomized_algorithms.pdf", b"l7")
    write(staging, "Exercises/Exercise Sheets/blatt_03.pdf", b"sheet3 v2")
    write(staging, "Exercises/Exercise Sheets/blatt_04.pdf", b"sheet4")
    write(staging, "Exercises/Sample Solutions/loesung_03.pdf", b"sol3")
    write(staging, "Exercises/Slides/uebung_06.pdf", b"ex6")
    write(mine, "Lectures/Lec_01_Algorithm_Engineering.pdf", b"l1")
    write(mine, "Exercises/Exercise_Sheet_03.pdf", b"sheet3 v1")

    p = adopt.plan(course, adopt.index_folder(staging), adopt.index_folder(mine), staging)
    assert {n.ilias_path: n.lands_at for n in p.ilias_only} == {
        "Lecture/Slides/07_randomized_algorithms.pdf": "Lectures/Lec_07_Randomized_Algorithms.pdf",
        "Exercises/Exercise Sheets/blatt_04.pdf": "Exercises/Exercise_Sheet_04.pdf",
        "Exercises/Sample Solutions/loesung_03.pdf": "Exercises/Exercise_Sheet_03_Solutions.pdf",
        "Exercises/Slides/uebung_06.pdf": "Exercises/Exercise_06.pdf",
    }
    (by_name,) = [m for m in p.pairs if m.by_name]
    assert (by_name.ilias_path, by_name.target) == (
        "Exercises/Exercise Sheets/blatt_03.pdf",
        "Exercises/Exercise_Sheet_03.pdf",
    )
    assert p.local_only == []
    text = adopt.format_plan(p)
    assert "Lectures/Lec_07_Randomized_Algorithms.pdf" in text and "different version" in text
