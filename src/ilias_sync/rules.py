"""Generate PFERD transform rules that sort a course into Lectures/ and Exercises/.

Every course stores its material differently, so each file is classified by its own path
and name, in this order (first match wins):

1. ``extra_rules`` from config.toml (hand-written overrides for one course)
2. adoption pairs: an exact ILIAS path -> the file you already have
3. renames: files downloaded earlier keep their proper name (Lec_03_Topic.pdf)
4. skipped: your own submissions and feedback, ``skip_keywords`` from the config,
   folders of a previous term ("winter term 2025-2026", "WS 25/26"), web pages (.html)
5. Exercises/: old exams, and a folder or file named like exercise material
   (Übung, Blatt, Exercise, Tutorium, Lösung, Solution, ...)
6. Lectures/: a folder or file named like lecture material (Vorlesung, Folien, Slides, ...)
7. Lectures/: anything under a numbered topic folder ("01B. Machine Learning 101/")
8. Lectures/: any other PDF (better one extra file than a missed lecture)
9. everything else that looks like a file is skipped

Sorting keeps the whole ILIAS path below the bucket (``Lectures/<ILIAS path>``) so naming
can read numbers and topics from the folders; naming then flattens it.
Directories that matched nothing pass through unchanged, so the crawler still looks inside.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from pathlib import PurePath

from PFERD.transformer import Transformer

from .config import Course

LECTURES = "Lectures"
EXERCISES = "Exercises"

_FILE_SEG = r"[^/]*\.[A-Za-z0-9]{1,5}"
_FILE_RE = r"(?:.*/)?" + _FILE_SEG

EXAM_WORDS = r"\b(?:exams?|klausur(?:en)?|altklausur(?:en)?|pr(?:ü|ue)fung(?:en)?)\b"

SKIP_KEYWORDS = ["feedback", "submission", "abgabe", "einreichung", "upload your"]


def _quote(s: str) -> str:
    """A PFERD string literal (Python escape syntax inside double quotes)."""
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _alternation(keywords: list[str]) -> str:
    # Names may reach us composed (ü) or decomposed (u + combining diaeresis); match both.
    forms = {unicodedata.normalize(f, k.lower()) for k in keywords for f in ("NFC", "NFD")}
    return "|".join(re.escape(k) for k in sorted(forms, key=len, reverse=True))


def old_term_regex(today: date | None = None) -> str:
    """Matches a folder name that names a term before the current one.

    Winter term Y/Y+1 runs from October; summer term Y from April. In December 2026 the
    current term is WS 2026/27, so WS 25/26, "2025-2026" and SS 2026 are old.
    """
    today = today or date.today()
    if today.month >= 10:
        winter_start, summer_old_upto = today.year, today.year
    elif today.month >= 4:
        winter_start, summer_old_upto = today.year - 1, today.year - 1
    else:
        winter_start, summer_old_upto = today.year - 1, today.year - 1
    old_winters = range(winter_start - 10, winter_start)
    ranges = "|".join(rf"(?:20)?{y % 100:02d}\s*[-/–]\s*(?:20)?{(y + 1) % 100:02d}" for y in old_winters)
    ws_pairs = "|".join(f"{y % 100:02d}{(y + 1) % 100:02d}" for y in old_winters)
    summers = "|".join(rf"(?:20)?{y % 100:02d}" for y in range(summer_old_upto - 10, summer_old_upto + 1))
    winters = "|".join(rf"(?:20)?{y % 100:02d}" for y in old_winters)
    return (
        rf"(?:(?<!\d)(?:{ranges})(?!\d)"
        rf"|(?:ws|wise|winter\s*(?:term|semester)?)\s*[-_]?\s*(?:{ws_pairs}|{winters})(?!\d)"
        rf"|(?:ss|sose|summer\s*(?:term|semester)?|sommersemester)\s*[-_]?\s*(?:{summers})(?!\d))"
    )


@dataclass(frozen=True)
class AdoptionPair:
    ilias_path: str  # path as PFERD sees it, before transforms
    local_path: str  # where the file lives, relative to the course folder


@dataclass(frozen=True)
class Rename:
    sorted_path: str  # where the sorting rules put the file, e.g. Lectures/Vorlesung/x.pdf
    local_path: str  # its proper name, e.g. Lectures/Lec_03_Topic.pdf


def raw_path(sorted_path: str) -> str:
    """The ILIAS path a sorted path came from (sorting only puts a bucket in front)."""
    parts = PurePath(sorted_path).parts
    return str(PurePath(*parts[1:])) if len(parts) > 1 else sorted_path


def generate(
    course: Course,
    adoptions: list[AdoptionPair] = (),
    renames: list[Rename] = (),
    today: date | None = None,
) -> str:
    """Every rule is final (first match wins) and sees the raw ILIAS path.

    That matters because some courses have ILIAS folders that are themselves called
    "Lectures" or "Exercises".
    """
    lines: list[str] = []

    if course.extra_rules.strip():
        lines.extend(line for line in course.extra_rules.splitlines() if line.strip())

    # Files you already had: the ILIAS item maps straight onto your file.
    for pair in adoptions:
        lines.append(f"{_quote(pair.ilias_path)} -exact-> {_quote(pair.local_path)}")

    # Files downloaded in earlier runs keep the proper name they were given.
    for r in renames:
        lines.append(f"{_quote(raw_path(r.sorted_path))} -exact-> {_quote(r.local_path)}")

    # Skipped: your own submissions and feedback, previous terms, web pages.
    skip = _alternation(SKIP_KEYWORDS + list(course.skip_keywords))
    old = old_term_regex(today)
    lines.append(_quote(rf"(?i)(?:.*/)?[^/]*(?:{skip})[^/]*(?:/.*)?") + " -re-> !")
    # Only folders: a file like "Exam 24-25 Solutions.pdf" is still worth having.
    lines.append(_quote(rf"(?i)(?:.*/)?[^/]*{old}[^/]*/.*") + " -re-> !")
    lines.append(_quote(r"(?i)(?:.*/)?[^/]*\.html?") + " -re-> !")

    exc = _alternation(course.exercise_keywords)
    lec = _alternation(course.lecture_keywords)
    to = {EXERCISES: _quote(EXERCISES + "/{g0}"), LECTURES: _quote(LECTURES + "/{g0}")}

    # Folders first (a "Übungen" folder makes everything in it exercise material, even
    # "Übungen/Folien_3.pdf" or "Lecture Content/Exercise (slides)/x.pdf"). Exercises before
    # lectures ("Übungsfolien" is exercise material).
    file_below = r"(?:[^/]*/)*" + _FILE_SEG
    # Old exams (and their solutions) go with the exercises.
    lines.append(_quote(rf"(?i)(?:.*/)?[^/]*{EXAM_WORDS}[^/]*/{file_below}") + f" -re-> {to[EXERCISES]}")
    lines.append(_quote(rf"(?i)(?:.*/)?[^/]*{EXAM_WORDS}[^/]*\.[A-Za-z0-9]{{1,5}}") + f" -re-> {to[EXERCISES]}")
    for bucket, words in ((EXERCISES, exc), (LECTURES, lec)):
        lines.append(_quote(rf"(?i)(?:.*/)?[^/]*(?:{words})[^/]*/{file_below}") + f" -re-> {to[bucket]}")
    for bucket, words in ((EXERCISES, exc), (LECTURES, lec)):
        lines.append(_quote(rf"(?i)(?:.*/)?[^/]*(?:{words})[^/]*\.[A-Za-z0-9]{{1,5}}") + f" -re-> {to[bucket]}")
    # Numbered topic folders ("01B. Machine Learning 101/") are lectures.
    lines.append(_quote(rf"(?:.*/)?\d{{1,2}}[A-Za-z]?[.\s_\-][^/]*/{file_below}") + f" -re-> {to[LECTURES]}")
    # Any other PDF: better one extra file than a missed lecture.
    lines.append(_quote(r"(?i)(?:.*/)?[^/]*\.pdf") + f" -re-> {to[LECTURES]}")

    # Any other file is skipped. Folders pass through so the crawler looks inside them.
    lines.append(_quote(_FILE_RE) + " -re-> !")
    return "\n".join(lines)


def preview(rules: str, ilias_paths: list[str]) -> dict[str, str | None]:
    """Where each ILIAS path would end up (None = skipped). Used by adopt and the tests."""
    tf = Transformer(rules)
    out: dict[str, str | None] = {}
    for p in ilias_paths:
        result = tf.transform(PurePath(p))
        out[p] = None if result is None else str(result)
    return out
