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
    assert naming.find_number("Vorlesung 4 WS 2026/27") == "04"
    assert naming.find_number("Exam 24-25") is None


def test_topic_from_pdf_when_name_has_none(tmp_path, monkeypatch):
    pdf = tmp_path / "Lecture 7.pdf"
    pdf.write_bytes(b"%PDF")
    monkeypatch.setattr(naming, "pdf_topic", lambda p: "Network Flows: Push-Relabel")
    assert str(naming.nice_name(P("Lectures/Lecture 7.pdf"), "x", pdf)) == "Lectures/Lec_07_Network_Flows_Push_Relabel.pdf"


def test_unique():
    assert str(naming.unique(P("Lectures/Lec_01.pdf"), {"Lectures/Lec_01.pdf"})) == "Lectures/Lec_01_2.pdf"


REAL = {
    ("AI & IT-Security", "Lectures/01B. Machine Learning 101/mlsec-ml101.pdf"): "Lectures/Lec_01B_Machine_Learning_101.pdf",
    ("AI & IT-Security", "Lectures/02. From Security Data to Features/02. From Security Data to Features (Condensed).pdf"): "Lectures/Lec_02_From_Security_Data_to_Features_Condensed.pdf",
    ("AI & IT-Security", "Exercises/07. Adversarial Examples/Exercise/AISEC-ex07.pdf"): "Exercises/Exercise_Sheet_07_Adversarial_Examples.pdf",
    ("AI & IT-Security", "Exercises/05. Explainable AI/Exercise/LIME_Paper.pdf"): "Exercises/Exercise_Sheet_05_LIME_Paper.pdf",
    ("AI & IT-Security", "Exercises/00. Python 101/Exercise/ex00_testdata.py"): "Exercises/Exercise_Sheet_00_ex00_testdata.py",
    ("Autonomous Robot Perception", "Exercises/Exercises1.pdf"): "Exercises/Exercise_Sheet_01.pdf",
    ("Autonomous Robot Perception", "Exercises/Solution2.pdf"): "Exercises/Exercise_Sheet_02_Solutions.pdf",
    ("Reinforcement Learning", "Exercises/Exercises/Exercise #2: Policy Gradients/ex_02_policy_gradients.ipynb"): "Exercises/Exercise_Sheet_02_Policy_Gradients.ipynb",
    ("Reinforcement Learning", "Exercises/Tutorium Slides/ws26_RL_Exercise3.pdf"): "Exercises/Exercise_03.pdf",
    ("Reinforcement Learning", "Lectures/Lecture Slides/05 - Policy Gradient.pdf"): "Lectures/Lec_05_Policy_Gradient.pdf",
    ("Robotics I", "Lectures/Lecture Content/Lecture (slides, annotated)/Robotics-I-Chapter-04-Dynamics_annotated.pdf"): "Lectures/Lec_04_Dynamics_Annotated.pdf",
    ("Robotics I", "Exercises/Lecture Content/Exercise (solutions)/Robotics-I-Exercise-01-WS2627_Solutions.pdf"): "Exercises/Exercise_Sheet_01_Solutions.pdf",
    ("Robotics I", "Exercises/Lecture Content/Exercise (slides)/Robotics-I-Exercise-01 - Mathematical-Foundations_annotated.pdf"): "Exercises/Exercise_01_Mathematical_Foundations_Annotated.pdf",
    ("IT Security", "Lectures/Lectures/Lecture 06: Hash-Based Signatures.pdf"): "Lectures/Lec_06_Hash_Based_Signatures.pdf",
    ("IT Security", "Exercises/Exercises/Exercise 4 Solutions.pdf"): "Exercises/Exercise_Sheet_04_Solutions.pdf",
    ("IT Security", "Exercises/Old Exam Questions Prof. Dr. Müller-Quade/Excerpt Main Exam 24-25 Solutions.pdf"): "Exercises/Excerpt_Main_Exam_24-25_Solutions.pdf",
    ("Geometric Deep Learning", "Exercises/Exercise Sheets/Geometric_Deep_Learning_2026_Exercise_Sheet_3.pdf"): "Exercises/Exercise_Sheet_03.pdf",
    ("Geometric Deep Learning", "Lectures/Lecture Slides/Geometric Deep Learning - 3 Fundamentals of Deep Learning II - Copy.pdf"): "Lectures/Lec_03_Fundamentals_of_Deep_Learning_II.pdf",
    ("Algorithms II", "Exercises/Exercises/Sample Solutions/loesung_03.pdf"): "Exercises/Exercise_Sheet_03_Solutions.pdf",
}


@pytest.mark.parametrize("course_name,sorted_path", REAL.keys())
def test_real_ilias_names(course_name, sorted_path):
    assert str(naming.nice_name(P(sorted_path), course_name, None)) == REAL[(course_name, sorted_path)]
