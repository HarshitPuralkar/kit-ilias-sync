"""Give every downloaded file a name that says which lecture or sheet it is, and its topic.

Styles (matching the files already in Study Material):

    Lectures/Lec_03_Shortest_Path_Algorithms.pdf
    Lectures/Lec_01B_Machine_Learning_101.pdf
    Lectures/Lec_04_Dynamics_Annotated.pdf
    Exercises/Exercise_Sheet_03_Max_Flow.pdf
    Exercises/Exercise_Sheet_03_Solutions.pdf
    Exercises/Exercise_03_Mathematical_Foundations.pdf   (tutorial slides)
    Exercises/Exercise_03_Handout.pdf

The sorting rules hand us the whole ILIAS path below the bucket, e.g.
``Lectures/01B. Machine Learning 101/mlsec-ml101.pdf``, so the number and the topic can
come from the file name or from the folder it sits in:

- number: a numbered folder ("01B. Machine Learning 101", "Exercise #2: Policy Gradients")
  wins over the file name, else the first lecture/sheet number in the file name. Years
  and semesters (2026, WS2627, ws26, 24-25) never count.
- topic: from that numbered folder if there is one, else from the file name with numbers,
  boilerplate words and the course name removed; for lectures with no topic at all, from
  the PDF's title or first line.
- tags kept at the end: Annotated, Condensed, Part_1 ...
"""

import logging
import re
import unicodedata
from pathlib import Path, PurePath

log = logging.getLogger(__name__)

MAX_TOPIC_WORDS = 7

_SOLUTION = re.compile(r"(?i)l(?:ö|oe|ö)sung|solution|musterl")
_HANDOUT = re.compile(r"(?i)handout")
_SLIDES = re.compile(r"(?i)slides|folien|tutori|präsentation|presentation")
_EXAM = re.compile(r"(?i)\bexams?\b|klausur|prüfung|pruefung")

# Words that describe the kind of file, not its topic.
_BOILERPLATE = re.compile(
    r"(?i)\b(?:vorlesung(?:en)?|vl|folien|slides?|lecture|lec|kapitel|chapter|chap|skript|"
    r"übungs?(?:blatt|blätter|aufgaben?)?|uebungs?(?:blatt)?|übungen|tutorium|tutorial|"
    r"exercises?|ex|sheets?|blatt|aufgaben?|assignment|problem\s*set|"
    r"musterl(?:ö|oe)sung(?:en)?|l(?:ö|oe)sung(?:en)?|solutions?|handout|nr|no|copy|kopie|final|"
    r"ws|ss|wise|sose|winter|summer|term|semester)\b"
)
_TAGS = [
    (re.compile(r"(?i)annotated|annotiert|handwritten|mitschrieb"), "Annotated"),
    (re.compile(r"(?i)condensed|compact|kompakt"), "Condensed"),
]
_PART = re.compile(r"(?i)(?:part|teil)\s*[-_]?\s*(\d+)")

# Years and semesters: 2026, 2025-2026, 24-25, 26/27, WS2627, ws26, SoSe 26.
_TERM = re.compile(
    r"(?i)(?<![A-Za-z])(?:ws|ss|wise|sose|wintersemester|sommersemester)\s*[-_]?\s*\d{2,4}"
    r"(?:\s*[-/]\s*\d{2,4})?"
    r"|(?:19|20)\d{2}(?:\s*[-/–]\s*(?:19|20)?\d{2})?"
    r"|\b\d{2}\s*[-/]\s*\d{2}\b"
)
# A lecture/sheet number: 1-2 digits, optionally one letter (01B, 1a), not part of a longer number.
_NUMBER = re.compile(r"(?<!\d)(\d{1,2})([A-Za-z])?(?![\dA-Za-z])")
# A folder named after one numbered unit: "01B. Machine Learning 101", "Exercise #2: Policy
# Gradients", "Blatt 3", "Lecture 05 - Kernels".
_NUMBERED_FOLDER = re.compile(
    r"(?i)^\s*(?:(?:exercise|übung|uebung|blatt|sheet|lecture|vorlesung|chapter|kapitel|"
    r"tutorium|tutorial|woche|week|session)\s*#?\s*)?(\d{1,2}[A-Za-z]?)(?:\s*[.:)\-–_]\s*|\s+|$)(.*)$"
)


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def _seps(s: str) -> str:
    return re.sub(r"[_\-–—.,:;+&/\\#]+", " ", s)


def _strip_course(s: str, course_name: str) -> str:
    """Remove the course name ("Robotics I", "Robotics-I", "Geometric_Deep_Learning")."""
    words = [re.escape(w) for w in _seps(course_name).split()]
    if not words:
        return s
    return re.sub(r"(?i)(?<![A-Za-z])" + r"[\s_\-]+".join(words) + r"(?![A-Za-z])", " ", s)


def _is_course_abbrev(word: str, course_name: str) -> bool:
    """'AlgoII', 'Robo1', 'RL' (Reinforcement Learning); never 'Algorithm'."""
    words = [w for w in re.split(r"[\s&\-_]+", course_name) if w]
    initials = "".join(w[0] for w in words if w[0].isalpha()).upper()
    if len(initials) >= 2 and word.upper() == initials:
        return True
    first = words[0] if words else ""
    if len(first) < 4 or not re.fullmatch(r"[A-Za-z]+(?:I{1,3}|IV|\d)", word):
        return False
    return word.lower().startswith(first[:4].lower())


def _prepare(text: str, course_name: str) -> str:
    """Course name, abbreviations, years and part numbers out; separators to spaces."""
    s = _strip_course(_nfc(text), course_name)
    s = _TERM.sub(" ", s)
    s = _PART.sub(" ", s)
    s = _seps(s)
    return " ".join(w for w in s.split() if not _is_course_abbrev(w, course_name))


def find_number(text: str, course_name: str = "") -> str | None:
    """'Robotics-I-Chapter-01a-Math' -> '01A'; 'ws26_RL_Exercise1' -> '01'; None if none."""
    s = _prepare(text, course_name)
    s = re.sub(r"\d{3,}", " ", s)  # 101 in "ml101" is not a lecture number
    s = re.sub(r"(?<=[A-Za-z])(?=\d)", " ", s)  # Exercise1 -> Exercise 1
    if m := _NUMBER.search(s):
        return f"{int(m.group(1)):02d}" + (m.group(2) or "").upper()
    return None


def clean_topic(name: str, course_name: str = "") -> str:
    """'Vorlesung 03 - Shortest Paths (WS 2026)' -> 'Shortest_Paths'."""
    s = re.sub(r"\(.*?\)|\[.*?\]", " ", _nfc(name))
    for rx, _ in _TAGS:
        s = rx.sub(" ", s)
    s = _prepare(s, course_name)
    s = re.sub(r"(?<=[A-Za-z])(?=\d{1,2}(?:\b|[A-Za-z]\b))", " ", s)  # ex02 -> ex 02
    s = _BOILERPLATE.sub(" ", s)
    words = [w for w in s.split() if not re.fullmatch(r"\d{1,2}[A-Za-z]?", w)]
    words = [w for w in words if len(w) > 1 or (w.isalpha() and w.isupper())]
    words = words[:MAX_TOPIC_WORDS]
    return "_".join(_cap(w, i) for i, w in enumerate(words))


_SMALL = {"and", "or", "of", "the", "in", "on", "for", "to", "a", "an", "as", "und", "oder", "der", "die", "das", "im", "mit", "von"}


def _cap(word: str, index: int) -> str:
    if index > 0 and word.lower() in _SMALL:
        return word.lower()
    return word[:1].upper() + word[1:]


def numbered_folder(folders: list[str], course_name: str = "") -> tuple[str, str] | None:
    """The innermost folder that names one numbered unit: (number, topic)."""
    for folder in reversed(folders):
        cleaned = _TERM.sub(" ", _strip_course(_nfc(folder), course_name)).strip()
        if m := _NUMBERED_FOLDER.match(cleaned):
            digits = re.match(r"\d+", m.group(1)).group()
            number = f"{int(digits):02d}" + m.group(1)[len(digits):].upper()
            return number, clean_topic(m.group(2), course_name)
    return None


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
        text = (reader.pages[0].extract_text() or "") if reader.pages else ""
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
    """lecture | exam | solution | handout | slides | sheet."""
    bucket = path.parts[0] if path.parts else ""
    text = _nfc(str(PurePath(*path.parts[1:]))) if len(path.parts) > 1 else ""
    if _EXAM.search(text):
        return "exam"
    if bucket == "Lectures":
        return "lecture"
    if _SOLUTION.search(text):
        return "solution"
    if _HANDOUT.search(path.name):
        return "handout"
    if _SLIDES.search(text):
        return "slides"
    return "sheet"


def _tags(stem: str) -> list[str]:
    tags = [tag for rx, tag in _TAGS if rx.search(stem)]
    if m := _PART.search(stem):
        tags.append(f"Part_{int(m.group(1))}")
    return tags


def _plain(stem: str) -> str:
    """A file name made safe and tidy, without changing its words."""
    s = re.sub(r"[\s:]+", "_", _nfc(stem).strip())
    s = re.sub(r"[^\w\-.]+", "", s)
    return re.sub(r"_+", "_", s).strip("_") or "file"


_SHEET_WORD = re.compile(
    r"(?i)(?:^|[\s_\-])ex|exercise|sheet|blatt|übung|uebung|aufgabe|assignment|tutori|"
    r"l(?:ö|oe)sung|solution|handout|slides|folien"
)


def _is_attachment(stem: str, suffix: str, course_name: str) -> bool:
    """Code, data and extra reading that come with a sheet, not the sheet itself."""
    if suffix == ".ipynb":
        return False  # a notebook is the sheet
    if suffix != ".pdf":
        return True
    return not (_SHEET_WORD.search(_nfc(stem)) or find_number(stem, course_name))


def nice_name(sorted_path: PurePath, course_name: str = "", local_file: Path | None = None) -> PurePath:
    """Where a file sorted to `sorted_path` (bucket + ILIAS path) should live, flat in its bucket."""
    bucket = sorted_path.parts[0]
    stem, suffix = sorted_path.stem, sorted_path.suffix.lower()
    folders = list(sorted_path.parts[1:-1])
    kind = kind_of(sorted_path)

    if kind == "exam":
        return PurePath(bucket, f"{_plain(_strip_course(stem, course_name).strip(' -_'))}{suffix}")

    unit = numbered_folder(folders, course_name)
    number = (unit[0] if unit else None) or find_number(stem, course_name)
    topic = (unit[1] if unit else "") or clean_topic(stem, course_name)
    if not topic and kind == "lecture" and local_file is not None and suffix == ".pdf":
        topic = clean_topic(pdf_topic(local_file), course_name)
    tags = _tags(stem)

    if number is None:
        # Nothing to number it by: keep the ILIAS name, tidied, flat in its bucket.
        base = "_".join([clean_topic(stem, course_name) or _plain(stem)] + tags)
        return PurePath(bucket, f"{base}{suffix}")

    if bucket == "Exercises" and _is_attachment(stem, suffix, course_name):
        # Material that belongs to a sheet (code, data, images, papers): keep its own name.
        return PurePath(bucket, f"Exercise_Sheet_{number}_{_plain(stem)}{suffix}")

    if kind == "lecture":
        parts = ["Lec", number, topic, *tags]
    elif kind == "solution":
        parts = ["Exercise_Sheet", number, "Solutions", *[t for t in tags if t != "Annotated"]]
    elif kind == "sheet":
        parts = ["Exercise_Sheet", number, topic, *tags]
    elif kind == "handout":
        parts = ["Exercise", number, "Handout"]
    else:  # tutorial slides
        parts = ["Exercise", number, topic, *tags]
    name = "_".join(p for p in parts if p)
    return PurePath(bucket, f"{name}{suffix}")


def unique(target: PurePath, taken: set[str]) -> PurePath:
    candidate, n = target, 1
    while str(candidate) in taken:
        n += 1
        candidate = target.with_name(f"{target.stem}_{n}{target.suffix}")
    return candidate
