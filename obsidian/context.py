"""Composition root: builds storage, integrations and services once and wires them together."""
from __future__ import annotations

import secrets
from dataclasses import dataclass
from pathlib import Path

from obsidian import config
from obsidian.integrations.google_calendar import GoogleCalendarProvider
from obsidian.integrations.icloud_caldav import ICloudCalDAVProvider
from obsidian.integrations.secure_store import SecureStore
from obsidian.integrations.windows import StartupManager
from obsidian.services.agenda_tasks import AgendaTaskLinker
from obsidian.services.analytics import AnalyticsService
from obsidian.services.calendar_sync import CalendarSyncService
from obsidian.services.day_rating import DayRatingService
from obsidian.services.focus import PomodoroEngine
from obsidian.services.goals import GoalService
from obsidian.services.labels import LabelService
from obsidian.services.notes import NoteService
from obsidian.services.settings import SettingsService
from obsidian.services.tasks import TaskService
from obsidian.storage.db import Database, DatabaseKeyError, is_plaintext
from obsidian.storage.repositories import (
    CalendarRepository, DayRatingRepository, FocusRepository, GoalRepository, LabelRepository, NoteRepository, SettingsRepository,
    TaskRepository,
)


@dataclass
class AppContext:
    db: Database
    settings: SettingsService
    tasks: TaskService
    goals: GoalService
    focus: PomodoroEngine
    analytics: AnalyticsService
    calendar: CalendarSyncService
    google: GoogleCalendarProvider
    icloud: ICloudCalDAVProvider
    startup: StartupManager
    first_run: bool
    agenda: AgendaTaskLinker | None = None
    labels: LabelService | None = None
    notes: NoteService | None = None
    ratings: DayRatingService | None = None

    def close(self) -> None:
        self.db.close()


DB_KEY = "db.key"


def database_key(store: SecureStore, path: Path | str) -> bytes:
    """The 256-bit database key from Windows Credential Manager, created on first use.

    The key is written and read back *before* any data is encrypted with it, so a failed save
    can never lock the user out of their data.
    """
    stored = store.get(DB_KEY)
    if stored:
        try:
            key = bytes.fromhex(stored)
            if len(key) == 32:
                return key
        except ValueError:
            pass
    p = Path(path)
    if p.exists() and p.stat().st_size and not is_plaintext(p):
        raise DatabaseKeyError(
            "The encryption key for your OBSIDIAN data is missing from Windows Credential Manager.")
    key = secrets.token_bytes(32)
    store.set(DB_KEY, key.hex())
    if store.get(DB_KEY) != key.hex():
        raise DatabaseKeyError("Could not save the database encryption key to Windows Credential Manager.")
    return key


def build_context(db_path: Path | str | None = None, store: SecureStore | None = None,
                  startup: StartupManager | None = None, encrypt: bool = True) -> AppContext:
    store = store or SecureStore()
    path = db_path or config.db_path()
    db = Database(path, database_key(store, path) if encrypt else None)
    settings = SettingsService(SettingsRepository(db))
    task_repo = TaskRepository(db)
    focus_repo = FocusRepository(db)
    goals = GoalService(GoalRepository(db))
    google = GoogleCalendarProvider(store)
    icloud = ICloudCalDAVProvider(store)
    tasks = TaskService(task_repo)
    calendar = CalendarSyncService(CalendarRepository(db), [google, icloud])
    labels = LabelService(LabelRepository(db), settings)
    return AppContext(
        db=db,
        settings=settings,
        tasks=tasks,
        goals=goals,
        focus=PomodoroEngine(focus_repo, settings, label=lambda: labels.current_id),
        analytics=AnalyticsService(focus_repo, task_repo, goals, settings),
        calendar=calendar,
        google=google,
        icloud=icloud,
        startup=startup or StartupManager(),
        first_run=not settings.get("onboarded"),
        agenda=AgendaTaskLinker(tasks, calendar, settings),
        labels=labels,
        notes=NoteService(NoteRepository(db)),
        ratings=DayRatingService(DayRatingRepository(db)),
    )
