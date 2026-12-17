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
    # v2: tasks can be linked to a calendar event ("agenda as tasks")
    """
    ALTER TABLE tasks ADD COLUMN event_key TEXT;
    CREATE UNIQUE INDEX idx_tasks_event_key ON tasks(event_key) WHERE event_key IS NOT NULL;
    """,
    # v3: focus labels ("what was I focusing on?") with colours
    """
    CREATE TABLE focus_labels (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        name       TEXT    NOT NULL,
        color      TEXT    NOT NULL,
        created_at TEXT    NOT NULL
    );
    CREATE UNIQUE INDEX idx_focus_labels_name ON focus_labels(name COLLATE NOCASE);
    ALTER TABLE focus_sessions ADD COLUMN label_id INTEGER REFERENCES focus_labels(id) ON DELETE SET NULL;
    """,
    # v4: free-form notes
    """
    CREATE TABLE notes (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        title      TEXT    NOT NULL DEFAULT '',
        body       TEXT    NOT NULL DEFAULT '',
        pinned     INTEGER NOT NULL DEFAULT 0,
        created_at TEXT    NOT NULL,
        updated_at TEXT    NOT NULL
    );
    CREATE INDEX idx_notes_order ON notes(pinned, updated_at);
    """,
    # v5: notes get text colours (JSON [[start, length, "#RRGGBB"], ...]) and a 0-5 star rating
    """
    ALTER TABLE notes ADD COLUMN colors TEXT NOT NULL DEFAULT '[]';
    ALTER TABLE notes ADD COLUMN stars INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE notes ADD COLUMN star_color TEXT NOT NULL DEFAULT '';
    """,
    # v6: how was the day, 0-10 (no row: not rated)
    """
    CREATE TABLE day_ratings (
        day   TEXT    PRIMARY KEY,
        score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 10)
    );
    """,
]


SQLITE_HEADER = b"SQLite format 3\x00"


class DatabaseKeyError(RuntimeError):
    """The encrypted database can't be opened with the available key."""


def is_plaintext(path: Path | str) -> bool:
    """True if ``path`` is an unencrypted SQLite file (encrypted files start with random bytes)."""
    try:
        with open(path, "rb") as f:
            return f.read(16) == SQLITE_HEADER
    except OSError:
        return False


def _driver(key: bytes | None):
    if key is None:
        return sqlite3
    from sqlcipher3 import dbapi2  # SQLCipher: AES-256 page encryption, HMAC-SHA512 integrity
    return dbapi2


def _apply_key(conn, key: bytes) -> None:
    try:
        conn.execute("PRAGMA cipher_log_level = NONE")  # keep SQLCipher's own logging off stderr
    except Exception:  # older builds don't have it
        pass
    # A raw 256-bit key (x'..') skips the passphrase KDF: the key is already random.
    conn.execute(f"PRAGMA key = \"x'{key.hex()}'\"")
    try:
        conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
    except Exception:
        raise DatabaseKeyError("The database could not be unlocked with the stored key.") from None


def encrypt_existing(path: Path | str, key: bytes) -> None:
    """Convert a plaintext database to SQLCipher in place.

    Order matters for safety: export to a temp file, verify every table's row count with the key,
    and only then swap files and delete the plaintext original.
    """
    path = Path(path)
    tmp = path.with_name(path.name + ".encrypting")
    backup = path.with_name(path.name + ".plaintext-backup")
    for leftover in (tmp,):
        if leftover.exists():
            leftover.unlink()
    plain = sqlite3.connect(str(path))
    try:
        plain.execute("PRAGMA wal_checkpoint(TRUNCATE)")  # fold the WAL into the main file first
        plain.execute("PRAGMA journal_mode = DELETE")
        tables = [r[0] for r in plain.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
        counts = {t: plain.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in tables}
        version = plain.execute("PRAGMA user_version").fetchone()[0]
    finally:
        plain.close()

    dbapi2 = _driver(key)
    conn = dbapi2.connect(str(path))
    try:
        try:
            conn.execute("PRAGMA cipher_log_level = NONE")
        except Exception:
            pass
        conn.execute(f"ATTACH DATABASE ? AS encrypted KEY \"x'{key.hex()}'\"", (str(tmp),))
        conn.execute("SELECT sqlcipher_export('encrypted')")
        conn.execute(f"PRAGMA encrypted.user_version = {int(version)}")
        conn.execute("DETACH DATABASE encrypted")
    finally:
        conn.close()

    check = dbapi2.connect(str(tmp))
    try:
        _apply_key(check, key)
        for t, n in counts.items():
            got = check.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0]
            if got != n:
                raise RuntimeError(f"Encryption check failed for table {t}: {got} != {n}")
        if check.execute("PRAGMA user_version").fetchone()[0] != version:
            raise RuntimeError("Encryption check failed: schema version mismatch")
    finally:
        check.close()

    path.replace(backup)
    tmp.replace(path)
    for f in (backup, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")):
        try:
            f.unlink()
        except FileNotFoundError:
            pass
    log.info("Database encrypted (%d tables verified)", len(counts))


class Database:
    """Thread-safe wrapper around a single SQLite connection.

    The calendar sync runs on a worker thread, so every access goes through a lock.
    With ``key`` the file is encrypted with SQLCipher; a plaintext file is converted on first open.
    """

    def __init__(self, path: Path | str, key: bytes | None = None) -> None:
        self.path = str(path)
        self.encrypted = key is not None
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
            if key is not None and is_plaintext(self.path):
                encrypt_existing(self.path, key)
        self._lock = threading.RLock()
        driver = _driver(key)
        self._conn = driver.connect(self.path, check_same_thread=False, isolation_level=None)
        if key is not None:
            try:
                _apply_key(self._conn, key)
            except DatabaseKeyError:
                self._conn.close()
                raise
        elif self.path != ":memory:" and Path(self.path).exists() and Path(self.path).stat().st_size \
                and not is_plaintext(self.path):
            self._conn.close()
            raise DatabaseKeyError("This database is encrypted and no key was provided.")
        self._conn.row_factory = driver.Row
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
