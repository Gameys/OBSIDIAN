"""Composition root: builds storage, integrations and services once and wires them together."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from obsidian import config
from obsidian.integrations.google_calendar import GoogleCalendarProvider
from obsidian.integrations.icloud_caldav import ICloudCalDAVProvider
from obsidian.integrations.secure_store import SecureStore
from obsidian.integrations.windows import StartupManager
from obsidian.services.analytics import AnalyticsService
from obsidian.services.calendar_sync import CalendarSyncService
from obsidian.services.focus import PomodoroEngine
from obsidian.services.goals import GoalService
from obsidian.services.settings import SettingsService
from obsidian.services.tasks import TaskService
from obsidian.storage.db import Database
from obsidian.storage.repositories import (
    CalendarRepository, FocusRepository, GoalRepository, SettingsRepository, TaskRepository,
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

    def close(self) -> None:
        self.db.close()


def build_context(db_path: Path | str | None = None, store: SecureStore | None = None,
                  startup: StartupManager | None = None) -> AppContext:
    db = Database(db_path or config.db_path())
    store = store or SecureStore()
    settings = SettingsService(SettingsRepository(db))
    task_repo = TaskRepository(db)
    focus_repo = FocusRepository(db)
    goals = GoalService(GoalRepository(db))
    google = GoogleCalendarProvider(store)
    icloud = ICloudCalDAVProvider(store)
    return AppContext(
        db=db,
        settings=settings,
        tasks=TaskService(task_repo),
        goals=goals,
        focus=PomodoroEngine(focus_repo, settings),
        analytics=AnalyticsService(focus_repo, task_repo, goals, settings),
        calendar=CalendarSyncService(CalendarRepository(db), [google, icloud]),
        google=google,
        icloud=icloud,
        startup=startup or StartupManager(),
        first_run=not settings.get("onboarded"),
    )
