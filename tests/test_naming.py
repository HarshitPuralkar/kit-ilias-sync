from pathlib import PurePath as P

import pytest

from ilias_sync import naming

CASES = [
    ("Lectures/Vorlesung 03 - Shortest Paths (WS 2026).pdf", "Algorithms II", "Lectures/Lec_03_Shortest_Paths.pdf"),
    (
        "Lectures/AlgoII_VL_05_Maximum Flows and Matchings.pdf",
        "Algorithms II",
        "Lectures/Lec_05_Maximum_Flows_and_Matchings.pdf",
    ),
    ("Lectures/Lec_01_Algorithm_Engineering.pdf", "Algorithms II", "Lectures/Lec_01_Algorithm_Engineering.pdf"),
    ("Lectures/Robo1_Kapitel_3_Kinematik.pdf", "Robotics I", "Lectures/Lec_03_Kinematik.pdf"),
    ("Lectures/RL_Lecture_10_Policy_Gradients.pdf", "Reinforcement Learning", "Lectures/Lec_10_Policy_Gradients.pdf"),
    ("Lectures/Kapitel 2 - Dynamic Programming 2026.pdf", "x", "Lectures/Lec_02_Dynamic_Programming.pdf"),
    ("Exercises/Blatt 3/aufgabe.pdf", "x", "Exercises/Exercise_Sheet_03.pdf"),
    ("Exercises/Blatt 3/Lösung.pdf", "x", "Exercises/Exercise_Sheet_03_Solutions.pdf"),
    ("Exercises/Musterlösung Blatt 4.pdf", "x", "Exercises/Exercise_Sheet_04_Solutions.pdf"),
    ("Exercises/Übungsblatt 04 - Max Flow.pdf", "x", "Exercises/Exercise_Sheet_04_Max_Flow.pdf"),
    ("Exercises/Übung 2 Handout.pdf", "x", "Exercises/Exercise_02_Handout.pdf"),
    ("Exercises/Tutorium 05 Folien.pdf", "x", "Exercises/Exercise_05.pdf"),
    ("Lectures/Organisatorisches.pdf", "x", "Lectures/Organisatorisches.pdf"),
]


@pytest.mark.parametrize("src,course,expected", CASES)
def test_nice_name(src, course, expected):
    assert str(naming.nice_name(P(src), course)) == expected


def test_years_are_not_numbers():
    assert naming.find_number("Vorlesung WS 2026/27 Teil 4") == 4


def test_topic_from_pdf_when_name_has_none(tmp_path, monkeypatch):
    pdf = tmp_path / "Lecture 7.pdf"
    pdf.write_bytes(b"%PDF")
    monkeypatch.setattr(naming, "pdf_topic", lambda p: "Network Flows: Push-Relabel")
    assert str(naming.nice_name(P("Lectures/Lecture 7.pdf"), "x", pdf)) == "Lectures/Lec_07_Network_Flows_Push_Relabel.pdf"


def test_unique():
    assert str(naming.unique(P("Lectures/Lec_01.pdf"), {"Lectures/Lec_01.pdf"})) == "Lectures/Lec_01_2.pdf"
