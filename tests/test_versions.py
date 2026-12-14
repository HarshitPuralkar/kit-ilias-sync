from datetime import datetime
from pathlib import PurePath

from ilias_sync.versions import Snapshot


def test_old_copy_kept_only_for_changed_files(tmp_path):
    course = tmp_path / "Course"
    (course / "Lectures").mkdir(parents=True)
    (course / "Lectures/Lec_01.pdf").write_bytes(b"v1 annotated")
    (course / "Lectures/Lec_02.pdf").write_bytes(b"same")

    snap = Snapshot(course, tmp_path / "snap")
    assert snap.take(["Lectures/Lec_01.pdf", "Lectures/Lec_02.pdf", "Lectures/gone.pdf"]) == 2

    (course / "Lectures/Lec_01.pdf").write_bytes(b"v2 from ILIAS")  # what PFERD does
    kept = snap.keep_versions([PurePath("Lectures/Lec_01.pdf"), PurePath("Lectures/new.pdf")],
                              when=datetime(2026, 12, 15, 7, 40))
    snap.discard()

    assert [p.name for p in kept] == ["Lec_01.2026-12-15_0740.pdf"]
    assert kept[0].read_bytes() == b"v1 annotated"
    assert kept[0].parent == course / "Lectures/.versions"
    assert not (tmp_path / "snap").exists()
