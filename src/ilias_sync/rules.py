"""Generate PFERD transform rules that sort a course into Lectures/ and Exercises/.

PFERD feeds every crawled path (relative to the course root, e.g.
``Vorlesung/Folien/01_Intro.pdf``) through the rules top to bottom; the first rule that
matches decides. Our order is:

1. ``extra_rules`` from config.toml (hand-written overrides)
2. adoption pairs: an exact ILIAS path -> the file you already have
3. folder rules: a path segment that names lecture / exercise material moves the whole
   subtree into Lectures/ or Exercises/ (keeping the sub-structure below that folder, and
   the folder itself when it is numbered, like "Blatt 3")
4. file-name rules for material that sits loose in the course root
5. renames: a sorted path -> its proper name (Lec_03_Topic.pdf), see naming.py
6. sorted paths are kept; everything else that looks like a file is ignored

Directories that matched nothing pass through unchanged, so the crawler still descends
into e.g. ``Materialien/`` to find ``Materialien/Übungsblätter/``. PFERD only creates a
directory when it writes a file into it, so these never show up as empty folders.
"""

import re
import unicodedata
from dataclasses import dataclass
from pathlib import PurePath

from PFERD.transformer import Transformer

from .config import Course

LECTURES = "Lectures"
EXERCISES = "Exercises"

# A file is anything whose last segment has a short extension.
_FILE_SEG = r"[^/]*\.[A-Za-z0-9]{1,5}"
_FILE_RE = r"(?:.*/)?" + _FILE_SEG


def _quote(s: str) -> str:
    """A PFERD string literal (Python escape syntax inside double quotes)."""
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _alternation(keywords: list[str]) -> str:
    # Names may reach us composed (ü) or decomposed (u + combining diaeresis); match both.
    forms = {unicodedata.normalize(f, k.lower()) for k in keywords for f in ("NFC", "NFD")}
    return "|".join(re.escape(k) for k in sorted(forms, key=len, reverse=True))


@dataclass(frozen=True)
class AdoptionPair:
    ilias_path: str  # path as PFERD sees it, before transforms
    local_path: str  # where the file lives, relative to the course folder


@dataclass(frozen=True)
class Rename:
    sorted_path: str  # where the sorting rules put the file, e.g. Exercises/Blatt 3/a.pdf
    local_path: str  # its proper name, e.g. Exercises/Exercise_Sheet_03.pdf


# A path the sorting rules already placed; later sorting rules must leave it alone.
_SORTED = rf"(?:{LECTURES}|{EXERCISES})(?:/.*)?"
_UNSORTED = rf"(?!{LECTURES}(?:/|$)|{EXERCISES}(?:/|$))"


def generate(course: Course, adoptions: list[AdoptionPair] = (), renames: list[Rename] = ()) -> str:
    lines: list[str] = []

    if course.extra_rules.strip():
        lines.extend(line for line in course.extra_rules.splitlines() if line.strip())

    # Files you already had: the ILIAS item maps straight onto your file. Final.
    for pair in adoptions:
        lines.append(f"{_quote(pair.ilias_path)} -exact-> {_quote(pair.local_path)}")

    lec = _alternation(course.lecture_keywords)
    exc = _alternation(course.exercise_keywords)

    # Sorting. These use ">>" so the sorted path carries on to the rename rules below; the
    # _UNSORTED guard stops a second sorting rule from firing on an already sorted path.
    # Exercises first: "Übungsfolien" is exercise material even though it contains "folien".
    for target, words in ((EXERCISES, exc), (LECTURES, lec)):
        kw = rf"[^/]*(?:{words})[^/]*"
        # Everything under a matching folder goes to target/, keeping the structure below the
        # FIRST matching folder (the `??` tries the shortest prefix first). A numbered folder
        # such as "Blatt 3" is kept so the file's number survives until it is renamed.
        lines.append(
            _quote(rf"(?i){_UNSORTED}(?:.*?/)??(?P<folder>(?=[^/]*\d){kw})/(?P<rest>.+)")
            + f" -re->> {_quote(target + '/{folder}/{rest}')}"
        )
        lines.append(
            _quote(rf"(?i){_UNSORTED}(?:.*?/)??{kw}/(?P<rest>.+)") + f" -re->> {_quote(target + '/{rest}')}"
        )
        # The matching folder itself (a last segment that does not look like a file).
        lines.append(_quote(rf"(?i){_UNSORTED}(?:.*/)?(?!{_FILE_SEG}$){kw}") + f" -re->> {target}")

    # Loose files in folders that matched nothing, sorted by their own name.
    for target, words in ((EXERCISES, exc), (LECTURES, lec)):
        lines.append(
            _quote(rf"(?i){_UNSORTED}(?:.*/)?(?P<name>[^/]*(?:{words})[^/]*\.[A-Za-z0-9]{{1,5}})")
            + f" -re->> {_quote(target + '/{name}')}"
        )

    # Proper names (Lec_03_Topic.pdf ...) for files downloaded in earlier runs. Final.
    for r in renames:
        lines.append(f"{_quote(r.sorted_path)} -exact-> {_quote(r.local_path)}")

    # Sorted paths are kept as they are; any other file is skipped. Unsorted folders pass
    # through so the crawler can look inside them.
    lines.append(_quote(_SORTED) + " -re->")
    lines.append(_quote(_FILE_RE) + " -re-> !")
    return "\n".join(lines)


def preview(rules: str, ilias_paths: list[str]) -> dict[str, str | None]:
    """Where each ILIAS path would end up (None = skipped). Used by setup and the tests."""
    tf = Transformer(rules)
    out: dict[str, str | None] = {}
    for p in ilias_paths:
        result = tf.transform(PurePath(p))
        out[p] = None if result is None else str(result)
    return out
