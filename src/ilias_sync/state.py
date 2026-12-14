"""SQLite state: run history, tracked files and adoption pairs."""

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .rules import AdoptionPair, Rename

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id          INTEGER PRIMARY KEY,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    status      TEXT NOT NULL DEFAULT 'running',  -- running | ok | failed
    added       INTEGER NOT NULL DEFAULT 0,
    changed     INTEGER NOT NULL DEFAULT 0,
    message     TEXT
);

-- Every file ilias-sync wrote or adopted. Only these are ever versioned or touched.
CREATE TABLE IF NOT EXISTS files (
    course       TEXT NOT NULL,
    local_path   TEXT NOT NULL,          -- relative to the course folder
    source       TEXT NOT NULL,          -- downloaded | adopted
    first_seen   TEXT NOT NULL,
    last_changed TEXT NOT NULL,
    PRIMARY KEY (course, local_path)
);

-- Files you already had, paired with the ILIAS item they came from.
CREATE TABLE IF NOT EXISTS adoptions (
    course     TEXT NOT NULL,
    ilias_path TEXT NOT NULL,            -- PFERD path before transforms
    local_path TEXT NOT NULL,            -- relative to the course folder
    sha256     TEXT NOT NULL,
    adopted_at TEXT NOT NULL,
    PRIMARY KEY (course, ilias_path)
);

-- Downloaded files renamed to their proper name (Lec_03_Topic.pdf ...).
CREATE TABLE IF NOT EXISTS renames (
    course      TEXT NOT NULL,
    sorted_path TEXT NOT NULL,           -- where the sorting rules put it
    local_path  TEXT NOT NULL,           -- its proper name
    renamed_at  TEXT NOT NULL,
    PRIMARY KEY (course, sorted_path)
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Run:
    id: int
    started_at: str
    finished_at: str | None
    status: str
    added: int
    changed: int
    message: str | None


class State:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    @contextmanager
    def tx(self):
        with self.db:
            yield self.db

    # runs
    def start_run(self) -> int:
        with self.tx() as db:
            return db.execute("INSERT INTO runs (started_at) VALUES (?)", (now(),)).lastrowid

    def finish_run(self, run_id: int, status: str, added: int, changed: int, message: str | None) -> None:
        with self.tx() as db:
            db.execute(
                "UPDATE runs SET finished_at=?, status=?, added=?, changed=?, message=? WHERE id=?",
                (now(), status, added, changed, message, run_id),
            )

    def recent_runs(self, limit: int = 10) -> list[Run]:
        rows = self.db.execute(
            "SELECT id, started_at, finished_at, status, added, changed, message "
            "FROM runs ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [Run(*r) for r in rows]

    # files
    def record_file(self, course: str, local_path: str, source: str) -> None:
        ts = now()
        with self.tx() as db:
            db.execute(
                "INSERT INTO files (course, local_path, source, first_seen, last_changed) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(course, local_path) DO UPDATE SET last_changed=excluded.last_changed",
                (course, local_path, source, ts, ts),
            )

    def tracked_files(self, course: str) -> list[str]:
        rows = self.db.execute(
            "SELECT local_path FROM files WHERE course=? ORDER BY local_path", (course,)
        ).fetchall()
        return [r[0] for r in rows]

    def file_count(self, course: str) -> int:
        return self.db.execute("SELECT COUNT(*) FROM files WHERE course=?", (course,)).fetchone()[0]

    # adoptions
    def add_adoption(self, course: str, pair: AdoptionPair, sha256: str) -> None:
        with self.tx() as db:
            db.execute(
                "INSERT OR REPLACE INTO adoptions (course, ilias_path, local_path, sha256, adopted_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (course, pair.ilias_path, pair.local_path, sha256, now()),
            )
        self.record_file(course, pair.local_path, "adopted")

    def adoptions(self, course: str) -> list[AdoptionPair]:
        rows = self.db.execute(
            "SELECT ilias_path, local_path FROM adoptions WHERE course=? ORDER BY ilias_path", (course,)
        ).fetchall()
        return [AdoptionPair(*r) for r in rows]

    # renames
    def add_rename(self, course: str, rename: Rename) -> None:
        with self.tx() as db:
            db.execute(
                "INSERT OR REPLACE INTO renames (course, sorted_path, local_path, renamed_at) VALUES (?, ?, ?, ?)",
                (course, rename.sorted_path, rename.local_path, now()),
            )
            db.execute(
                "DELETE FROM files WHERE course=? AND local_path=?", (course, rename.sorted_path)
            )
        self.record_file(course, rename.local_path, "downloaded")

    def renames(self, course: str) -> list[Rename]:
        rows = self.db.execute(
            "SELECT sorted_path, local_path FROM renames WHERE course=? ORDER BY sorted_path", (course,)
        ).fetchall()
        return [Rename(*r) for r in rows]

    # rebuild
    def downloaded_files(self, course: str) -> list[str]:
        rows = self.db.execute(
            "SELECT local_path FROM files WHERE course=? AND source='downloaded' ORDER BY local_path", (course,)
        ).fetchall()
        return [r[0] for r in rows]

    def forget_downloads(self, course: str) -> None:
        """Forget every file the tool downloaded for `course` (adopted files are kept)."""
        with self.tx() as db:
            db.execute("DELETE FROM files WHERE course=? AND source='downloaded'", (course,))
            db.execute("DELETE FROM renames WHERE course=?", (course,))
