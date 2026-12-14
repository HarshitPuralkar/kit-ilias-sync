"""Loading and validating ~/.ilias-sync/config.toml."""

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import paths

# Folder or file name keywords that mark lecture material. Matched case-insensitively
# against each segment of the ILIAS path. Umlauts are spelled out both ways because
# lecturers use both.
DEFAULT_LECTURE_KEYWORDS = [
    "vorlesung",
    "folien",
    "skript",
    "lecture",
    "slides",
    "handout",
]

DEFAULT_EXERCISE_KEYWORDS = [
    "übung",
    "uebung",
    "ubung",
    "blatt",
    "tutorium",
    "tutorial",
    "lösung",
    "loesung",
    "solution",
    "exercise",
    "aufgabe",
    "sheet",
    "assignment",
]

TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


class ConfigError(Exception):
    pass


@dataclass
class Course:
    name: str  # local folder name under root
    title: str  # text to find in the ILIAS course title
    id: int | None  # ILIAS ref id (crs_<id>), filled in by `ilias-sync discover`
    lecture_keywords: list[str]
    exercise_keywords: list[str]
    extra_rules: str = ""  # raw PFERD transform rules, tried before the generated ones
    skip_keywords: list[str] = field(default_factory=list)  # names to never download

    def folder(self, root: Path) -> Path:
        return root / self.name

    @property
    def crawler_name(self) -> str:
        # PFERD section names are "crawl:<name>"; keep them ASCII and space-free.
        slug = re.sub(r"[^A-Za-z0-9]+", "-", self.name).strip("-").lower()
        return slug or f"course-{self.id}"


@dataclass
class Schedule:
    times: list[str] = field(default_factory=lambda: ["07:40", "13:20", "20:50"])
    jitter_minutes: int = 15


@dataclass
class Config:
    root: Path
    username: str
    courses: list[Course]
    schedule: Schedule
    notify: bool = True
    path: Path | None = None

    def course(self, name: str) -> Course:
        for c in self.courses:
            if c.name.lower() == name.lower() or c.crawler_name == name.lower():
                return c
        raise ConfigError(f"No course called {name!r} in the config")


def _str_list(raw: object, where: str) -> list[str]:
    if not isinstance(raw, list) or not all(isinstance(x, str) and x.strip() for x in raw):
        raise ConfigError(f"{where} must be a list of non-empty strings")
    return [x.strip() for x in raw]


def parse(data: dict, path: Path | None = None) -> Config:
    root = data.get("root")
    if not isinstance(root, str) or not root.strip():
        raise ConfigError("`root` (the folder that holds your course folders) is required")
    username = data.get("username")
    if not isinstance(username, str) or not username.strip():
        raise ConfigError("`username` (your KIT account, e.g. uabcd) is required")

    sched_raw = data.get("schedule", {})
    schedule = Schedule()
    if "times" in sched_raw:
        schedule.times = _str_list(sched_raw["times"], "schedule.times")
        for t in schedule.times:
            if not TIME_RE.match(t):
                raise ConfigError(f"schedule.times: {t!r} is not HH:MM")
    if "jitter_minutes" in sched_raw:
        j = sched_raw["jitter_minutes"]
        if not isinstance(j, int) or not 0 <= j <= 60:
            raise ConfigError("schedule.jitter_minutes must be a whole number from 0 to 60")
        schedule.jitter_minutes = j

    lecture_default = _str_list(data.get("lecture_keywords", DEFAULT_LECTURE_KEYWORDS), "lecture_keywords")
    exercise_default = _str_list(
        data.get("exercise_keywords", DEFAULT_EXERCISE_KEYWORDS), "exercise_keywords"
    )

    courses_raw = data.get("course", [])
    if not isinstance(courses_raw, list) or not courses_raw:
        raise ConfigError("Add at least one [[course]] table")

    courses: list[Course] = []
    seen: set[str] = set()
    for i, c in enumerate(courses_raw):
        where = f"course #{i + 1}"
        name = c.get("name")
        if not isinstance(name, str) or not name.strip() or "/" in name:
            raise ConfigError(f"{where}: `name` must be a folder name without '/'")
        if name.lower() in seen:
            raise ConfigError(f"{where}: two courses are called {name!r}")
        seen.add(name.lower())
        cid = c.get("id")
        if cid is not None and (not isinstance(cid, int) or cid <= 0):
            raise ConfigError(f"{where}: `id` must be a positive ILIAS ref id")
        extra = c.get("extra_rules", "")
        if not isinstance(extra, str):
            raise ConfigError(f"{where}: `extra_rules` must be a string")
        courses.append(
            Course(
                name=name.strip(),
                title=str(c.get("title", name)).strip(),
                id=cid,
                lecture_keywords=_str_list(c.get("lecture_keywords", lecture_default), f"{where}.lecture_keywords"),
                exercise_keywords=_str_list(
                    c.get("exercise_keywords", exercise_default), f"{where}.exercise_keywords"
                ),
                extra_rules=extra,
                skip_keywords=_str_list(c.get("skip_keywords", []), f"{where}.skip_keywords")
                if c.get("skip_keywords")
                else [],
            )
        )

    return Config(
        root=Path(root).expanduser(),
        username=username.strip(),
        courses=courses,
        schedule=schedule,
        notify=bool(data.get("notify", True)),
        path=path,
    )


def load(path: Path | None = None) -> Config:
    path = path or paths.config_path()
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except FileNotFoundError:
        raise ConfigError(f"No config at {path}. Copy config.example.toml there first.") from None
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path} is not valid TOML: {e}") from None
    return parse(data, path)


def set_course_id(path: Path, course_name: str, course_id: int) -> None:
    """Write `id = <course_id>` into the [[course]] table named course_name, keeping comments."""
    text = path.read_text(encoding="utf-8")
    # Split into chunks, each starting at a table header line.
    parts = re.split(r"(?m)^(?=\s*\[)", text)
    for idx, part in enumerate(parts):
        if not part.lstrip().startswith("[[course]]"):
            continue
        m = re.search(r'(?m)^\s*name\s*=\s*"(.*)"\s*$', part)
        if not m or m.group(1) != course_name:
            continue
        if re.search(r"(?m)^\s*id\s*=.*$", part):
            part = re.sub(r"(?m)^\s*id\s*=.*$", f"id = {course_id}", part, count=1)
        else:
            # Put it right after the name line.
            part = part[: m.end()] + f"\nid = {course_id}" + part[m.end() :]
        parts[idx] = part
        path.write_text("".join(parts), encoding="utf-8")
        return
    raise ConfigError(f"Could not find course {course_name!r} in {path}")
