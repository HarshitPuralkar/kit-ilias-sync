"""Give every downloaded file a name that says which lecture or sheet it is, and its topic.

Styles (matching the files already in Study Material):

    Lectures/Lec_03_Shortest_Path_Algorithms.pdf
    Exercises/Exercise_Sheet_03_Max_Flow.pdf
    Exercises/Exercise_Sheet_03_Solutions.pdf
    Exercises/Exercise_03_Handout.pdf            (tutorial slides / handouts)

The number comes from the ILIAS name or its folder ("Blatt 3/..."). The topic comes from the
ILIAS name once numbers and boilerplate words are removed; if nothing is left (e.g. the
file is just "Vorlesung 3.pdf"), it comes from the PDF itself: its Title metadata, else the
first line of text on the first page. Files with no number keep their cleaned ILIAS name.
"""

import logging
import re
import unicodedata
from pathlib import Path, PurePath

log = logging.getLogger(__name__)

MAX_TOPIC_WORDS = 6

_SOLUTION = re.compile(r"(?i)l(?:ö|oe|ö)sung|solution|musterl")
_SHEET = re.compile(r"(?i)blatt|sheet|aufgabe|assignment|problem")
_HANDOUT = re.compile(r"(?i)handout")

# Words that describe the kind of file, not its topic.
_BOILERPLATE = re.compile(
    r"(?i)\b(?:vorlesung(?:en)?|vl|folien|slides?|lecture|lec|kapitel|chapter|skript|"
    r"übungs?(?:blatt|blätter|aufgaben?)?|uebungs?(?:blatt)?|übungen|tutorium|tutorial|"
    r"exercise(?:\s*sheet)?|sheet|blatt|aufgaben?|assignment|problem\s*set|"
    r"musterl(?:ö|oe)sung(?:en)?|l(?:ö|oe)sung(?:en)?|solutions?|handout|teil|part|nr|no|"
    r"ws|ss|wise|sose|\d{4}(?:/\d{2,4})?)\b"
)

_NUMBER = re.compile(r"(?<![\d.A-Za-z])(\d{1,2})(?![\d])")


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def find_number(*texts: str) -> int | None:
    """First 1-2 digit number in the texts (years and long ids are skipped)."""
    for text in texts:
        cleaned = re.sub(r"(?:19|20)\d{2}(?:/\d{2,4})?", " ", text)  # years like 2026/27
        if m := _NUMBER.search(cleaned):
            return int(m.group(1))
    return None


def clean_topic(name: str, course_name: str = "") -> str:
    """'Vorlesung 03 - Shortest Paths (WS 2026)' -> 'Shortest_Paths'."""
    s = _nfc(name)
    if course_name:
        s = re.sub(rf"(?<!\w){re.escape(_nfc(course_name))}(?!\w)", " ", s, flags=re.IGNORECASE)
    s = re.sub(r"\(.*?\)|\[.*?\]", " ", s)
    s = re.sub(r"[_\-–—.,:;+&/\\]+", " ", s)  # before boilerplate: "_" counts as a word char
    s = _BOILERPLATE.sub(" ", s)
    words = [w for w in s.split() if not _is_course_abbrev(w, course_name)]
    words = " ".join(re.sub(r"\d+", " ", w) for w in words).split()
    words = [w for w in words if len(w) > 1 or (w.isalpha() and w.isupper())]
    words = words[:MAX_TOPIC_WORDS]
    return "_".join(_cap(w, i) for i, w in enumerate(words))


_SMALL = {"and", "or", "of", "the", "in", "on", "for", "to", "a", "an", "und", "oder", "der", "die", "das", "im", "mit", "von"}


def _cap(word: str, index: int) -> str:
    if index > 0 and word.lower() in _SMALL:
        return word.lower()
    return word[:1].upper() + word[1:]


def _is_course_abbrev(word: str, course_name: str) -> bool:
    """'AlgoII' or 'Robo1' for 'Algorithms II' / 'Robotics I'; not 'Algorithm'."""
    words = [w for w in re.split(r"[\s&\-]+", course_name) if w]
    initials = "".join(w[0] for w in words if w[0].isalpha()).upper()
    if len(initials) >= 2 and word.upper() == initials:
        return True  # "RL" for Reinforcement Learning, "GDL" for Geometric Deep Learning
    first = words[0] if words else ""
    if len(first) < 4 or not re.fullmatch(r"[A-Za-z]+(?:I{1,3}|IV|\d)", word):
        return False
    return word.lower().startswith(first[:4].lower())


_NOT_A_TOPIC = re.compile(
    r"(?i)karlsruhe|\bkit\b|institut|fakult|faculty|department|lehrstuhl|universit|prof\.|dr\.|"
    r"www\.|https?:|@|winter|summer|semester|\b(?:ws|ss)\s*\d"
)


def pdf_topic(path: Path) -> str:
    """Topic from the PDF: Title metadata, else the first meaningful line of page 1."""
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        title = (reader.metadata.title if reader.metadata else None) or ""
        if title and not re.search(r"(?i)microsoft|untitled|\.(?:pptx?|docx?|tex)$", title):
            return title.strip()
        text = reader.pages[0].extract_text() or "" if reader.pages else ""
        for line in text.splitlines():
            line = line.strip()
            if _NOT_A_TOPIC.search(line):
                continue  # university / institute / lecturer header lines
            if len(re.sub(r"[^A-Za-zÄÖÜäöüß]", "", line)) >= 4:
                return line
    except Exception as e:  # unreadable or encrypted PDFs simply keep their ILIAS name
        log.debug("no PDF topic for %s: %s", path, e)
    return ""


def kind_of(path: PurePath) -> str:
    """lecture | solution | sheet | handout | exercise, from the bucket and the names."""
    bucket = path.parts[0] if path.parts else ""
    text = _nfc(str(path))
    if bucket == "Lectures":
        return "lecture"
    if _SOLUTION.search(text):
        return "solution"
    if _HANDOUT.search(path.name):
        return "handout"
    if _SHEET.search(text):
        return "sheet"
    return "exercise"


def nice_name(sorted_path: PurePath, course_name: str = "", local_file: Path | None = None) -> PurePath:
    """Where a file sorted to `sorted_path` (e.g. Exercises/Blatt 3/loesung.pdf) should live."""
    bucket = sorted_path.parts[0]
    stem, suffix = sorted_path.stem, sorted_path.suffix.lower()
    parents = [p for p in sorted_path.parts[1:-1]]
    number = find_number(stem, *reversed(parents))
    kind = kind_of(sorted_path)

    topic = clean_topic(stem, course_name)
    if not topic and kind == "lecture" and local_file is not None and suffix == ".pdf":
        topic = clean_topic(pdf_topic(local_file), course_name)

    if number is None:
        # Nothing to number it by: keep the ILIAS name, tidied, flat in its bucket.
        base = clean_topic(stem) or re.sub(r"\s+", "_", stem.strip())
        return PurePath(bucket, f"{base}{suffix}")

    nn = f"{number:02d}"
    if kind == "lecture":
        parts = ["Lec", nn, topic]
    elif kind == "solution":
        parts = ["Exercise_Sheet", nn, "Solutions"]
    elif kind == "sheet":
        parts = ["Exercise_Sheet", nn, topic]
    elif kind == "handout":
        parts = ["Exercise", nn, "Handout"]
    else:
        parts = ["Exercise", nn, topic]
    name = "_".join(p for p in parts if p)
    return PurePath(bucket, f"{name}{suffix}")


def unique(target: PurePath, taken: set[str]) -> PurePath:
    candidate, n = target, 1
    while str(candidate) in taken:
        n += 1
        candidate = target.with_name(f"{target.stem}_{n}{target.suffix}")
    return candidate
