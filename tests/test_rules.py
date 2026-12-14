import unicodedata

import pytest

from ilias_sync import rules

SORTED = {
    "Vorlesung": "Lectures",
    "Vorlesung/Lecture 3.pdf": "Lectures/Lecture 3.pdf",
    "Übungen": "Exercises",
    "Übungen/Blatt 1/aufgabe.pdf": "Exercises/Blatt 1/aufgabe.pdf",
    "Übungen/Blatt 2/aufgabe.pdf": "Exercises/Blatt 2/aufgabe.pdf",
    "Übungen/Lösungen/L1.pdf": "Exercises/Lösungen/L1.pdf",
    "Übungsblatt 2/a.pdf": "Exercises/Übungsblatt 2/a.pdf",
    "Uebungsfolien/x.pdf": "Exercises/x.pdf",  # exercise keywords win over "folien"
    "Materialien": "Materialien",  # unsorted folders pass so the crawler looks inside
    "Materialien/Vorlesungsfolien/01.pdf": "Lectures/01.pdf",
    "Exercise_Sheet_03.pdf": "Exercises/Exercise_Sheet_03.pdf",
    "Literatur/paper.pdf": None,
    "Info.txt": None,
}


@pytest.mark.parametrize("ilias,expected", SORTED.items())
def test_sorting(course, ilias, expected):
    assert rules.preview(rules.generate(course), [ilias])[ilias] == expected


def test_decomposed_umlauts(course):
    path = unicodedata.normalize("NFD", "Übungen/x.pdf")
    assert rules.preview(rules.generate(course), [path])[path] == "Exercises/x.pdf"


def test_adoption_and_rename_rules_win(course):
    r = rules.generate(
        course,
        [rules.AdoptionPair("Vorlesung/Lecture 3.pdf", "Lectures/Lec_03_Shortest_Paths.pdf")],
        [rules.Rename("Exercises/Blatt 1/aufgabe.pdf", "Exercises/Exercise_Sheet_01.pdf")],
    )
    out = rules.preview(r, ["Vorlesung/Lecture 3.pdf", "Übungen/Blatt 1/aufgabe.pdf", "Übungen/Blatt 2/aufgabe.pdf"])
    assert out["Vorlesung/Lecture 3.pdf"] == "Lectures/Lec_03_Shortest_Paths.pdf"
    assert out["Übungen/Blatt 1/aufgabe.pdf"] == "Exercises/Exercise_Sheet_01.pdf"
    assert out["Übungen/Blatt 2/aufgabe.pdf"] == "Exercises/Blatt 2/aufgabe.pdf"


def test_quotes_and_backslashes_in_names(course):
    odd = 'Vorlesung/say "hi" \\ there.pdf'
    r = rules.generate(course, [rules.AdoptionPair(odd, "Lectures/Lec_01.pdf")])
    assert rules.preview(r, [odd])[odd] == "Lectures/Lec_01.pdf"


def test_extra_rules_come_first(course):
    course.extra_rules = "Organisatorisches --> !"
    r = rules.generate(course)
    assert rules.preview(r, ["Organisatorisches/Vorlesung 1.pdf"])["Organisatorisches/Vorlesung 1.pdf"] is None
