"""SQLite database: connection management and schema migrations."""
from __future__ import annotations

import logging
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

log = logging.getLogger(__name__)

# Each entry upgrades the schema by one version. Never edit a shipped migration; append.
MIGRATIONS: list[str] = [
    # v1
    """
    CREATE TABLE settings (
        key   TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    CREATE TABLE tasks (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        title        TEXT    NOT NULL,
        notes        TEXT    NOT NULL DEFAULT '',
        priority     INTEGER NOT NULL DEFAULT 1 CHECK (priority BETWEEN 0 AND 3),
        due_date     TEXT,
        completed    INTEGER NOT NULL DEFAULT 0,
        completed_at TEXT,
        created_at   TEXT    NOT NULL,
        updated_at   TEXT    NOT NULL
    );
    CREATE INDEX idx_tasks_completed ON tasks(completed, completed_at);
    CREATE TABLE goals (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        day          TEXT    NOT NULL,
        title        TEXT    NOT NULL,
        is_primary   INTEGER NOT NULL DEFAULT 0,
        completed    INTEGER NOT NULL DEFAULT 0,
        completed_at TEXT,
        created_at   TEXT    NOT NULL
    );
    CREATE INDEX idx_goals_day ON goals(day);
    CREATE TABLE focus_sessions (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        kind            TEXT    NOT NULL,
        started_at      TEXT    NOT NULL,
        ended_at        TEXT    NOT NULL,
        planned_seconds INTEGER NOT NULL,
        actual_seconds  INTEGER NOT NULL,
        completed       INTEGER NOT NULL,
        local_day       TEXT    NOT NULL
    );
    CREATE INDEX idx_focus_day ON focus_sessions(local_day);
    CREATE TABLE calendars (
        source      TEXT NOT NULL,
        calendar_id TEXT NOT NULL,
        name        TEXT NOT NULL,
        color       TEXT NOT NULL DEFAULT '#7C9CBF',
        enabled     INTEGER NOT NULL DEFAULT 1,
        account     TEXT NOT NULL DEFAULT '',
        PRIMARY KEY (source, calendar_id)
    );
    CREATE TABLE events (
        source      TEXT NOT NULL,
        calendar_id TEXT NOT NULL,
        event_id    TEXT NOT NULL,
        title       TEXT NOT NULL,
        location    TEXT NOT NULL DEFAULT '',
        link        TEXT NOT NULL DEFAULT '',
        start_utc   TEXT NOT NULL,
        end_utc     TEXT NOT NULL,
        all_day     INTEGER NOT NULL DEFAULT 0,
        synced_at   TEXT NOT NULL,
        PRIMARY KEY (source, calendar_id, event_id)
    );
    CREATE INDEX idx_events_start ON events(start_utc);
    CREATE TABLE sync_state (
        source       TEXT PRIMARY KEY,
        last_attempt TEXT,
        last_success TEXT,
        last_error   TEXT
    );
    """,
]


class Database:
    """Thread-safe wrapper around a single SQLite connection.

    The calendar sync runs on a worker thread, so every access goes through a lock.
    """

    def __init__(self, path: Path | str) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        if self.path != ":memory:":
            self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("PRAGMA synchronous = NORMAL")
        self.created = False
        self._migrate()

    @property
    def schema_version(self) -> int:
        return int(self._conn.execute("PRAGMA user_version").fetchone()[0])

    def _migrate(self) -> None:
        with self._lock:
            current = self.schema_version
            if current == 0:
                self.created = True
            for version in range(current, len(MIGRATIONS)):
                log.info("Applying database migration v%d", version + 1)
                self._conn.execute("BEGIN")
                try:
                    for statement in MIGRATIONS[version].split(";"):
                        if statement.strip():
                            self._conn.execute(statement)
                    self._conn.execute(f"PRAGMA user_version = {version + 1}")
                    self._conn.execute("COMMIT")
                except Exception:
                    self._conn.execute("ROLLBACK")
                    raise

    def execute(self, sql: str, params: tuple | dict = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, params)

    def query(self, sql: str, params: tuple | dict = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def query_one(self, sql: str, params: tuple | dict = ()) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(sql, params).fetchone()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                yield self._conn
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def close(self) -> None:
        with self._lock:
            self._conn.close()
