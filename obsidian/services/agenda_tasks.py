"""Agenda as tasks: mirror calendar events into the task list so you can tick off what you actually did.

Rules
* Events from PAST_DAYS ago through FUTURE_DAYS ahead (enabled calendars only) get one task each.
* Renamed/moved events update their task — unless it was already ticked off (your record wins).
* A cancelled/deleted event removes its task only if it wasn't done; completed history is never lost.
* Turning the option off removes unfinished event tasks and keeps the completed ones.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from obsidian.core.models import CalendarEvent
from obsidian.core.timeutil import local_midnight, local_today, to_utc_str
from obsidian.services.calendar_sync import CalendarSyncService
from obsidian.services.settings import SettingsService
from obsidian.services.tasks import TaskService

log = logging.getLogger(__name__)

PAST_DAYS = 7
FUTURE_DAYS = 14


def event_key(e: CalendarEvent) -> str:
    return f"{e.source}|{e.calendar_id}|{e.event_id}"


def event_notes(e: CalendarEvent) -> str:
    if e.all_day:
        when = "All day"
    else:
        start, end = e.start.astimezone(), e.end.astimezone()
        when = f"{start:%H:%M}–{end:%H:%M}"
    parts = [when, e.calendar_name] + ([e.location] if e.location else [])
    return " · ".join(p for p in parts if p)


class AgendaTaskLinker:
    def __init__(self, tasks: TaskService, calendar: CalendarSyncService, settings: SettingsService) -> None:
        self.tasks = tasks
        self.calendar = calendar
        self.settings = settings

    @property
    def enabled(self) -> bool:
        return bool(self.settings.get("agenda_tasks"))

    def set_enabled(self, on: bool) -> dict[str, int]:
        self.settings.set("agenda_tasks", bool(on))
        return self.sync() if on else self.unlink()

    def window(self, today=None) -> tuple[datetime, datetime]:
        today = today or local_today()
        return (local_midnight(today - timedelta(days=PAST_DAYS)),
                local_midnight(today + timedelta(days=FUTURE_DAYS + 1)))

    def sync(self, today=None) -> dict[str, int]:
        """Bring event tasks in line with the calendar cache. Returns counts of what changed."""
        counts = {"added": 0, "updated": 0, "removed": 0}
        if not self.enabled:
            return counts
        start, end = self.window(today)
        repo = self.tasks.repo
        events = self.calendar.repo.events_between(to_utc_str(start), to_utc_str(end))
        wanted: dict[str, CalendarEvent] = {}
        for e in events:
            if e.start.astimezone() >= start:  # an event that began before the window isn't "due" in it
                wanted[event_key(e)] = e
        existing = repo.event_tasks()
        for key, e in wanted.items():
            title = (e.title or "(No title)")[:200]
            notes = event_notes(e)[:500]
            due = e.start.astimezone().date()
            task = existing.get(key)
            if task is None:
                repo.add_event_task(key, title, notes, due)
                counts["added"] += 1
            elif not task.completed and (task.title, task.notes, task.due_date) != (title, notes, due):
                repo.update_event_task(task.id, title, notes, due)
                counts["updated"] += 1
        first_day = start.date()
        for key, task in existing.items():
            in_window = task.due_date is not None and task.due_date >= first_day
            if key not in wanted and in_window and not task.completed:
                repo.delete(task.id)  # the event was cancelled, moved out of range, or its calendar hidden
                counts["removed"] += 1
        if any(counts.values()):
            log.info("Agenda tasks synced: %s", counts)
            self.tasks.changed.emit()
        return counts

    def unlink(self) -> dict[str, int]:
        removed = 0
        for task in self.tasks.repo.event_tasks().values():
            if not task.completed:
                self.tasks.repo.delete(task.id)
                removed += 1
        if removed:
            self.tasks.changed.emit()
        return {"added": 0, "updated": 0, "removed": removed}
