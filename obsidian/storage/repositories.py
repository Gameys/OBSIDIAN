"""Data-access objects. They translate between SQL rows and domain models; no business rules."""
from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any, Iterable

from obsidian.core.models import CalendarEvent, CalendarInfo, FocusLabel, FocusSession, Goal, Note, Task
from obsidian.core.timeutil import from_utc_str, now_utc, to_utc_str
from obsidian.storage.db import Database


def _dt(value: str | None) -> datetime | None:
    return from_utc_str(value) if value else None


def _d(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


class SettingsRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def get(self, key: str, default: Any = None) -> Any:
        row = self.db.query_one("SELECT value FROM settings WHERE key = ?", (key,))
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except json.JSONDecodeError:
            return default

    def set(self, key: str, value: Any) -> None:
        self.db.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )

    def delete(self, key: str) -> None:
        self.db.execute("DELETE FROM settings WHERE key = ?", (key,))

    def all(self) -> dict[str, Any]:
        return {r["key"]: json.loads(r["value"]) for r in self.db.query("SELECT key, value FROM settings")}


class TaskRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _row(r) -> Task:
        return Task(
            id=r["id"],
            title=r["title"],
            notes=r["notes"],
            priority=r["priority"],
            due_date=_d(r["due_date"]),
            completed=bool(r["completed"]),
            completed_at=_dt(r["completed_at"]),
            created_at=_dt(r["created_at"]),
            event_key=r["event_key"] if "event_key" in r.keys() else None,
        )

    # ---- calendar-linked tasks ------------------------------------------------
    def event_tasks(self) -> dict[str, Task]:
        rows = self.db.query("SELECT * FROM tasks WHERE event_key IS NOT NULL")
        return {r["event_key"]: self._row(r) for r in rows}

    def add_event_task(self, event_key: str, title: str, notes: str, due: date) -> None:
        ts = to_utc_str(now_utc())
        self.db.execute(
            "INSERT OR IGNORE INTO tasks(title, notes, priority, due_date, created_at, updated_at, event_key)"
            " VALUES(?,?,1,?,?,?,?)",
            (title, notes, due.isoformat(), ts, ts, event_key),
        )

    def update_event_task(self, task_id: int, title: str, notes: str, due: date) -> None:
        self.db.execute("UPDATE tasks SET title=?, notes=?, due_date=?, updated_at=? WHERE id=?",
                        (title, notes, due.isoformat(), to_utc_str(now_utc()), task_id))

    def add(self, title: str, notes: str, priority: int, due: date | None) -> Task:
        ts = to_utc_str(now_utc())
        cur = self.db.execute(
            "INSERT INTO tasks(title, notes, priority, due_date, created_at, updated_at) VALUES(?,?,?,?,?,?)",
            (title, notes, priority, due.isoformat() if due else None, ts, ts),
        )
        return self.get(cur.lastrowid)  # type: ignore[arg-type,return-value]

    def get(self, task_id: int) -> Task | None:
        r = self.db.query_one("SELECT * FROM tasks WHERE id = ?", (task_id,))
        return self._row(r) if r else None

    def update(self, task_id: int, title: str, notes: str, priority: int, due: date | None) -> None:
        self.db.execute(
            "UPDATE tasks SET title=?, notes=?, priority=?, due_date=?, updated_at=? WHERE id=?",
            (title, notes, priority, due.isoformat() if due else None, to_utc_str(now_utc()), task_id),
        )

    def set_completed(self, task_id: int, completed: bool, when: datetime | None = None) -> None:
        stamp = to_utc_str(when or now_utc()) if completed else None
        self.db.execute(
            "UPDATE tasks SET completed=?, completed_at=?, updated_at=? WHERE id=?",
            (int(completed), stamp, to_utc_str(now_utc()), task_id),
        )

    def delete(self, task_id: int) -> None:
        self.db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))

    def list(self, include_completed: bool = True) -> list[Task]:
        sql = "SELECT * FROM tasks"
        if not include_completed:
            sql += " WHERE completed = 0"
        # Open first, then priority (high first), then nearest deadline (no deadline last).
        sql += (" ORDER BY completed ASC, priority DESC, due_date IS NULL, due_date ASC,"
                " completed_at DESC, id DESC")
        return [self._row(r) for r in self.db.query(sql)]

    def completed_between(self, start_utc: str, end_utc: str) -> list[Task]:
        rows = self.db.query(
            "SELECT * FROM tasks WHERE completed = 1 AND completed_at >= ? AND completed_at < ?",
            (start_utc, end_utc),
        )
        return [self._row(r) for r in rows]


class GoalRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _row(r) -> Goal:
        return Goal(
            id=r["id"],
            day=date.fromisoformat(r["day"]),
            title=r["title"],
            is_primary=bool(r["is_primary"]),
            completed=bool(r["completed"]),
            completed_at=_dt(r["completed_at"]),
        )

    def add(self, day: date, title: str, is_primary: bool) -> Goal:
        with self.db.transaction() as conn:
            if is_primary:
                conn.execute("UPDATE goals SET is_primary = 0 WHERE day = ?", (day.isoformat(),))
            cur = conn.execute(
                "INSERT INTO goals(day, title, is_primary, created_at) VALUES(?,?,?,?)",
                (day.isoformat(), title, int(is_primary), to_utc_str(now_utc())),
            )
            goal_id = cur.lastrowid
        return self.get(goal_id)  # type: ignore[arg-type,return-value]

    def get(self, goal_id: int) -> Goal | None:
        r = self.db.query_one("SELECT * FROM goals WHERE id = ?", (goal_id,))
        return self._row(r) if r else None

    def rename(self, goal_id: int, title: str) -> None:
        self.db.execute("UPDATE goals SET title = ? WHERE id = ?", (title, goal_id))

    def set_completed(self, goal_id: int, completed: bool) -> None:
        self.db.execute(
            "UPDATE goals SET completed = ?, completed_at = ? WHERE id = ?",
            (int(completed), to_utc_str(now_utc()) if completed else None, goal_id),
        )

    def set_primary(self, goal_id: int) -> None:
        goal = self.get(goal_id)
        if goal is None:
            return
        with self.db.transaction() as conn:
            conn.execute("UPDATE goals SET is_primary = 0 WHERE day = ?", (goal.day.isoformat(),))
            conn.execute("UPDATE goals SET is_primary = 1 WHERE id = ?", (goal_id,))

    def delete(self, goal_id: int) -> None:
        self.db.execute("DELETE FROM goals WHERE id = ?", (goal_id,))

    def for_day(self, day: date) -> list[Goal]:
        rows = self.db.query(
            "SELECT * FROM goals WHERE day = ? ORDER BY is_primary DESC, id ASC", (day.isoformat(),)
        )
        return [self._row(r) for r in rows]

    def between(self, start: date, end: date) -> list[Goal]:
        rows = self.db.query(
            "SELECT * FROM goals WHERE day >= ? AND day <= ? ORDER BY day DESC, is_primary DESC, id",
            (start.isoformat(), end.isoformat()),
        )
        return [self._row(r) for r in rows]

    def days_with_goals(self, limit: int = 60) -> list[date]:
        rows = self.db.query("SELECT DISTINCT day FROM goals ORDER BY day DESC LIMIT ?", (limit,))
        return [date.fromisoformat(r["day"]) for r in rows]


class FocusRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _row(r) -> FocusSession:
        return FocusSession(
            id=r["id"],
            kind=r["kind"],
            started_at=from_utc_str(r["started_at"]),
            ended_at=from_utc_str(r["ended_at"]),
            planned_seconds=r["planned_seconds"],
            actual_seconds=r["actual_seconds"],
            completed=bool(r["completed"]),
            local_day=date.fromisoformat(r["local_day"]),
            label_id=r["label_id"] if "label_id" in r.keys() else None,
        )

    def add(self, kind: str, started: datetime, ended: datetime, planned: int, actual: int,
            completed: bool, local_day: date, label_id: int | None = None) -> FocusSession:
        cur = self.db.execute(
            "INSERT INTO focus_sessions(kind, started_at, ended_at, planned_seconds, actual_seconds,"
            " completed, local_day, label_id) VALUES(?,?,?,?,?,?,?,?)",
            (kind, to_utc_str(started), to_utc_str(ended), planned, actual, int(completed),
             local_day.isoformat(), label_id),
        )
        r = self.db.query_one("SELECT * FROM focus_sessions WHERE id = ?", (cur.lastrowid,))
        return self._row(r)

    def between(self, start: date, end: date, kind: str | None = "focus") -> list[FocusSession]:
        sql = "SELECT * FROM focus_sessions WHERE local_day >= ? AND local_day <= ?"
        params: list = [start.isoformat(), end.isoformat()]
        if kind:
            sql += " AND kind = ?"
            params.append(kind)
        return [self._row(r) for r in self.db.query(sql + " ORDER BY started_at", tuple(params))]

    def all_focus(self) -> list[FocusSession]:
        return [self._row(r) for r in self.db.query(
            "SELECT * FROM focus_sessions WHERE kind = 'focus' ORDER BY started_at")]

    def minutes_by_label(self, start: date, end: date) -> dict[int | None, float]:
        """Focused minutes per label (None = unlabelled) between two local days, inclusive."""
        rows = self.db.query(
            "SELECT label_id, SUM(actual_seconds) AS secs FROM focus_sessions"
            " WHERE kind = 'focus' AND local_day >= ? AND local_day <= ? GROUP BY label_id",
            (start.isoformat(), end.isoformat()))
        return {r["label_id"]: r["secs"] / 60 for r in rows}


class LabelRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _row(r) -> FocusLabel:
        return FocusLabel(id=r["id"], name=r["name"], color=r["color"])

    def all(self) -> list[FocusLabel]:
        return [self._row(r) for r in self.db.query("SELECT * FROM focus_labels ORDER BY name COLLATE NOCASE")]

    def get(self, label_id: int) -> FocusLabel | None:
        r = self.db.query_one("SELECT * FROM focus_labels WHERE id = ?", (label_id,))
        return self._row(r) if r else None

    def find(self, name: str) -> FocusLabel | None:
        r = self.db.query_one("SELECT * FROM focus_labels WHERE name = ? COLLATE NOCASE", (name,))
        return self._row(r) if r else None

    def add(self, name: str, color: str) -> FocusLabel:
        cur = self.db.execute("INSERT INTO focus_labels(name, color, created_at) VALUES(?,?,?)",
                              (name, color, to_utc_str(now_utc())))
        return self.get(cur.lastrowid)  # type: ignore[arg-type,return-value]

    def update(self, label_id: int, name: str, color: str) -> None:
        self.db.execute("UPDATE focus_labels SET name = ?, color = ? WHERE id = ?", (name, color, label_id))

    def delete(self, label_id: int) -> None:
        with self.db.transaction() as conn:  # sessions keep their time, just lose the label
            conn.execute("UPDATE focus_sessions SET label_id = NULL WHERE label_id = ?", (label_id,))
            conn.execute("DELETE FROM focus_labels WHERE id = ?", (label_id,))


def _colors(value: str) -> list[tuple[int, int, str]]:
    try:
        return [(int(start), int(length), str(color)) for start, length, color in json.loads(value)]
    except (TypeError, ValueError):
        return []  # damaged colours must never make the note itself unreadable


class NoteRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _row(r) -> Note:
        return Note(id=r["id"], title=r["title"], body=r["body"], pinned=bool(r["pinned"]),
                    created_at=from_utc_str(r["created_at"]), updated_at=from_utc_str(r["updated_at"]),
                    colors=_colors(r["colors"]), stars=r["stars"], star_color=r["star_color"])

    def all(self) -> list[Note]:
        """Pinned first, then the most recently edited."""
        return [self._row(r) for r in
                self.db.query("SELECT * FROM notes ORDER BY pinned DESC, updated_at DESC, id DESC")]

    def get(self, note_id: int) -> Note | None:
        r = self.db.query_one("SELECT * FROM notes WHERE id = ?", (note_id,))
        return self._row(r) if r else None

    def add(self, title: str, body: str) -> Note:
        now = to_utc_str(now_utc())
        cur = self.db.execute("INSERT INTO notes(title, body, created_at, updated_at) VALUES(?,?,?,?)",
                              (title, body, now, now))
        return self.get(cur.lastrowid)  # type: ignore[arg-type,return-value]

    def update(self, note_id: int, title: str, body: str, colors: list[tuple[int, int, str]]) -> None:
        self.db.execute("UPDATE notes SET title = ?, body = ?, colors = ?, updated_at = ? WHERE id = ?",
                        (title, body, json.dumps(colors), to_utc_str(now_utc()), note_id))

    def set_stars(self, note_id: int, stars: int, color: str) -> None:
        self.db.execute("UPDATE notes SET stars = ?, star_color = ? WHERE id = ?", (stars, color, note_id))

    def set_pinned(self, note_id: int, pinned: bool) -> None:
        self.db.execute("UPDATE notes SET pinned = ? WHERE id = ?", (int(pinned), note_id))

    def delete(self, note_id: int) -> None:
        self.db.execute("DELETE FROM notes WHERE id = ?", (note_id,))


class DayRatingRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def get(self, day: date) -> int | None:
        r = self.db.query_one("SELECT score FROM day_ratings WHERE day = ?", (day.isoformat(),))
        return r["score"] if r else None

    def set(self, day: date, score: int | None) -> None:
        if score is None:
            self.db.execute("DELETE FROM day_ratings WHERE day = ?", (day.isoformat(),))
        else:
            self.db.execute("INSERT OR REPLACE INTO day_ratings(day, score) VALUES(?,?)", (day.isoformat(), score))

    def between(self, start: date, end: date) -> dict[date, int]:
        rows = self.db.query("SELECT day, score FROM day_ratings WHERE day BETWEEN ? AND ? ORDER BY day",
                             (start.isoformat(), end.isoformat()))
        return {date.fromisoformat(r["day"]): r["score"] for r in rows}


class CalendarRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ---- calendars -------------------------------------------------------
    def upsert_calendars(self, source: str, calendars: Iterable[CalendarInfo]) -> None:
        """Store the provider's calendar list. Keeps the user's enabled choice; drops removed ones."""
        calendars = list(calendars)
        with self.db.transaction() as conn:
            ids = [c.calendar_id for c in calendars]
            for c in calendars:
                conn.execute(
                    "INSERT INTO calendars(source, calendar_id, name, color, enabled, account)"
                    " VALUES(?,?,?,?,?,?) ON CONFLICT(source, calendar_id) DO UPDATE SET"
                    " name=excluded.name, color=excluded.color, account=excluded.account",
                    (source, c.calendar_id, c.name, c.color, int(c.enabled), c.account),
                )
            if ids:
                marks = ",".join("?" * len(ids))
                conn.execute(f"DELETE FROM calendars WHERE source = ? AND calendar_id NOT IN ({marks})",
                             (source, *ids))
                conn.execute(f"DELETE FROM events WHERE source = ? AND calendar_id NOT IN ({marks})",
                             (source, *ids))
            else:
                conn.execute("DELETE FROM calendars WHERE source = ?", (source,))
                conn.execute("DELETE FROM events WHERE source = ?", (source,))

    def calendars(self, source: str | None = None) -> list[CalendarInfo]:
        sql = "SELECT * FROM calendars"
        params: tuple = ()
        if source:
            sql += " WHERE source = ?"
            params = (source,)
        rows = self.db.query(sql + " ORDER BY source, name COLLATE NOCASE", params)
        return [CalendarInfo(r["source"], r["calendar_id"], r["name"], r["color"], bool(r["enabled"]),
                             r["account"]) for r in rows]

    def set_enabled(self, source: str, calendar_id: str, enabled: bool) -> None:
        self.db.execute("UPDATE calendars SET enabled = ? WHERE source = ? AND calendar_id = ?",
                        (int(enabled), source, calendar_id))

    def remove_source(self, source: str) -> None:
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM calendars WHERE source = ?", (source,))
            conn.execute("DELETE FROM events WHERE source = ?", (source,))
            conn.execute("DELETE FROM sync_state WHERE source = ?", (source,))

    # ---- events ----------------------------------------------------------
    def replace_events(self, source: str, calendar_id: str, window_start: str, window_end: str,
                       events: Iterable[CalendarEvent]) -> None:
        """Atomically replace cached events of one calendar that overlap the sync window."""
        stamp = to_utc_str(now_utc())
        with self.db.transaction() as conn:
            conn.execute(
                "DELETE FROM events WHERE source = ? AND calendar_id = ? AND end_utc > ? AND start_utc < ?",
                (source, calendar_id, window_start, window_end),
            )
            for e in events:
                conn.execute(
                    "INSERT OR REPLACE INTO events(source, calendar_id, event_id, title, location, link,"
                    " start_utc, end_utc, all_day, synced_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (source, calendar_id, e.event_id, e.title, e.location, e.link,
                     to_utc_str(e.start), to_utc_str(e.end), int(e.all_day), stamp),
                )

    def prune_before(self, cutoff_utc: str) -> None:
        self.db.execute("DELETE FROM events WHERE end_utc < ?", (cutoff_utc,))

    def events_between(self, start_utc: str, end_utc: str, enabled_only: bool = True) -> list[CalendarEvent]:
        sql = (
            "SELECT e.*, c.name AS cal_name, c.color AS cal_color FROM events e "
            "JOIN calendars c ON c.source = e.source AND c.calendar_id = e.calendar_id "
            "WHERE e.end_utc > ? AND e.start_utc < ?"
        )
        if enabled_only:
            sql += " AND c.enabled = 1"
        sql += " ORDER BY e.all_day DESC, e.start_utc ASC, e.title"
        rows = self.db.query(sql, (start_utc, end_utc))
        return [
            CalendarEvent(
                source=r["source"], calendar_id=r["calendar_id"], event_id=r["event_id"],
                title=r["title"], start=from_utc_str(r["start_utc"]), end=from_utc_str(r["end_utc"]),
                all_day=bool(r["all_day"]), location=r["location"], link=r["link"],
                calendar_name=r["cal_name"], color=r["cal_color"],
            )
            for r in rows
        ]

    # ---- sync state ------------------------------------------------------
    def record_sync(self, source: str, *, success: bool, error: str | None = None) -> None:
        stamp = to_utc_str(now_utc())
        if success:
            self.db.execute(
                "INSERT INTO sync_state(source, last_attempt, last_success, last_error) VALUES(?,?,?,NULL)"
                " ON CONFLICT(source) DO UPDATE SET last_attempt=excluded.last_attempt,"
                " last_success=excluded.last_success, last_error=NULL",
                (source, stamp, stamp),
            )
        else:
            self.db.execute(
                "INSERT INTO sync_state(source, last_attempt, last_error) VALUES(?,?,?)"
                " ON CONFLICT(source) DO UPDATE SET last_attempt=excluded.last_attempt,"
                " last_error=excluded.last_error",
                (source, stamp, error),
            )

    def sync_state(self, source: str) -> dict[str, Any]:
        r = self.db.query_one("SELECT * FROM sync_state WHERE source = ?", (source,))
        if not r:
            return {"last_attempt": None, "last_success": None, "last_error": None}
        return {
            "last_attempt": _dt(r["last_attempt"]),
            "last_success": _dt(r["last_success"]),
            "last_error": r["last_error"],
        }
