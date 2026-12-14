import unicodedata
from datetime import date

import pytest

from ilias_sync import rules

DEC_2026 = date(2026, 12, 14)

SORTED = {
    # generic German layouts
    "Vorlesung": "Vorlesung",  # folders pass through so the crawler looks inside
    "Vorlesung/Lecture 3.pdf": "Lectures/Vorlesung/Lecture 3.pdf",
    "Übungen/Blatt 1/aufgabe.pdf": "Exercises/Übungen/Blatt 1/aufgabe.pdf",
    "Übungen/Lösungen/L1.pdf": "Exercises/Übungen/Lösungen/L1.pdf",
    "Uebungsfolien/x.pdf": "Exercises/Uebungsfolien/x.pdf",  # exercise words win over "folien"
    "Materialien/Vorlesungsfolien/01.pdf": "Lectures/Materialien/Vorlesungsfolien/01.pdf",
    "Literatur/paper.pdf": "Lectures/Literatur/paper.pdf",  # any other PDF: a lecture
    "Info.txt": None,
    "Description.html": None,
    # Algorithms II
    "Exercises/Slides/uebung_03.pdf": "Exercises/Exercises/Slides/uebung_03.pdf",
    "Lecture/Slides/07_randomized.pdf": "Lectures/Lecture/Slides/07_randomized.pdf",
    # AI & IT-Security: numbered topic folders with an Exercise subfolder
    "01B. Machine Learning 101/mlsec-ml101.pdf": "Lectures/01B. Machine Learning 101/mlsec-ml101.pdf",
    "07. Adversarial Examples/07. Adversarial Examples.pdf": "Lectures/07. Adversarial Examples/07. Adversarial Examples.pdf",
    "02. Features/Exercise/AISEC-ex02.pdf": "Exercises/02. Features/Exercise/AISEC-ex02.pdf",
    "02. Features/Exercise/bow.py": "Exercises/02. Features/Exercise/bow.py",
    # Autonomous Robot Perception: everything flat
    "01_IRP_Introduction_Basics.pdf": "Lectures/01_IRP_Introduction_Basics.pdf",
    "kernels_gps.pdf": "Lectures/kernels_gps.pdf",
    "Solution1.pdf": "Exercises/Solution1.pdf",
    # Reinforcement Learning: submissions and feedback are yours, not course material
    "Exercises/Exercise #1: Tabular RL/ex_01_tabular_rl.ipynb": "Exercises/Exercises/Exercise #1: Tabular RL/ex_01_tabular_rl.ipynb",
    "Exercises/Exercise #1: Tabular RL/Submission": None,
    "Exercises/Exercise #1: Tabular RL/feedback.md": None,
    "Tutorium Slides/ws26_RL_Exercise1.pdf": "Exercises/Tutorium Slides/ws26_RL_Exercise1.pdf",
    # Robotics I: last term's slides are skipped, annotated ones kept
    "Lecture Content/Lecture (slides, winter term 2025-2026)/Ch-01.pdf": None,
    "Lecture Content/Lecture (slides, annotated)/Ch-01_annotated.pdf": "Lectures/Lecture Content/Lecture (slides, annotated)/Ch-01_annotated.pdf",
    "Lecture Content/Exercise (slides)/Ex-01 - Math.pdf": "Exercises/Lecture Content/Exercise (slides)/Ex-01 - Math.pdf",
    "Lecture Content/Exercise (exercise sheets)/Robotics-I-Exercise-01-WS2627.pdf": "Exercises/Lecture Content/Exercise (exercise sheets)/Robotics-I-Exercise-01-WS2627.pdf",
    "Voluntary: Upload Your Extension": None,
    # IT Security: old exams go with the exercises, even with a year in the name
    "Old Exam Questions/Excerpt Main Exam 24-25.pdf": "Exercises/Old Exam Questions/Excerpt Main Exam 24-25.pdf",
}


@pytest.mark.parametrize("ilias,expected", SORTED.items())
def test_sorting(course, ilias, expected):
    assert rules.preview(rules.generate(course, today=DEC_2026), [ilias])[ilias] == expected


@pytest.mark.parametrize(
    "name,old",
    [("WS 25/26", True), ("winter term 2025-2026", True), ("WS2526", True), ("SS 2026", True),
     ("WS 26/27", False), ("winter term 2026-2027", False), ("WS2627", False)],
)
def test_old_terms(name, old):
    import re

    assert bool(re.search("(?i)" + rules.old_term_regex(DEC_2026), name)) == old


def test_decomposed_umlauts(course):
    path = unicodedata.normalize("NFD", "Übungen/x.pdf")
    assert rules.preview(rules.generate(course), [path])[path] == "Exercises/" + path


def test_skip_keywords_from_config(course):
    course.skip_keywords = ["Probeklausur"]
    out = rules.preview(rules.generate(course), ["Übungen/Probeklausur.pdf"])
    assert out["Übungen/Probeklausur.pdf"] is None


def test_adoption_and_rename_rules_win(course):
    r = rules.generate(
        course,
        [rules.AdoptionPair("Vorlesung/Lecture 3.pdf", "Lectures/Lec_03_Shortest_Paths.pdf")],
        [rules.Rename("Exercises/Übungen/Blatt 1/aufgabe.pdf", "Exercises/Exercise_Sheet_01.pdf")],
    )
    out = rules.preview(r, ["Vorlesung/Lecture 3.pdf", "Übungen/Blatt 1/aufgabe.pdf", "Übungen/Blatt 2/aufgabe.pdf"])
    assert out["Vorlesung/Lecture 3.pdf"] == "Lectures/Lec_03_Shortest_Paths.pdf"
    assert out["Übungen/Blatt 1/aufgabe.pdf"] == "Exercises/Exercise_Sheet_01.pdf"
    assert out["Übungen/Blatt 2/aufgabe.pdf"] == "Exercises/Übungen/Blatt 2/aufgabe.pdf"


def test_ilias_folders_called_like_buckets(course):
    # IT Security has an ILIAS folder that is itself called "Exercises"; its
    # submissions must still be skipped.
    out = rules.preview(rules.generate(course), ["Exercises/Sheet 1/Submission/mine.pdf"])
    assert out["Exercises/Sheet 1/Submission/mine.pdf"] is None


def test_quotes_and_backslashes_in_names(course):
    odd = 'Vorlesung/say "hi" \\ there.pdf'
    r = rules.generate(course, [rules.AdoptionPair(odd, "Lectures/Lec_01.pdf")])
    assert rules.preview(r, [odd])[odd] == "Lectures/Lec_01.pdf"


def test_extra_rules_come_first(course):
    course.extra_rules = "Organisatorisches --> !"
    r = rules.generate(course)
    assert rules.preview(r, ["Organisatorisches/Vorlesung 1.pdf"])["Organisatorisches/Vorlesung 1.pdf"] is None
