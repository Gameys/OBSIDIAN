"""Calendar synchronisation: pulls events from every connected provider into the SQLite cache.

The cache is what the UI always reads from, so the app works offline and starts instantly.
``sync()`` is blocking and thread-safe; the UI runs it on a worker thread.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from obsidian.core.models import CalendarEvent, CalendarInfo
from obsidian.core.timeutil import local_day_bounds_utc, local_midnight, now_utc, to_utc_str
from obsidian.integrations.base import AuthError, CalendarError, CalendarProvider, NetworkError
from obsidian.storage.repositories import CalendarRepository

log = logging.getLogger(__name__)

PAST_DAYS = 1
FUTURE_DAYS = 30
SYNC_INTERVAL_SECONDS = 5 * 60
RETRY_DELAYS_SECONDS = [30, 60, 120, 300]


@dataclass
class ProviderResult:
    status: str  # ok | auth | offline | error | disconnected
    message: str = ""
    events: int = 0


@dataclass
class SyncReport:
    results: dict[str, ProviderResult] = field(default_factory=dict)

    @property
    def any_connected(self) -> bool:
        return any(r.status != "disconnected" for r in self.results.values())

    @property
    def ok(self) -> bool:
        return all(r.status in ("ok", "disconnected") for r in self.results.values())

    @property
    def needs_retry(self) -> bool:
        return any(r.status in ("offline", "error") for r in self.results.values())


class CalendarSyncService:
    def __init__(self, repo: CalendarRepository, providers: list[CalendarProvider]) -> None:
        self.repo = repo
        self.providers = {p.source: p for p in providers}
        self._lock = threading.Lock()

    def provider(self, source: str) -> CalendarProvider:
        return self.providers[source]

    def sync(self, now: datetime | None = None) -> SyncReport:
        with self._lock:  # never run two syncs at once
            now = now or now_utc()
            start = local_midnight(now.astimezone().date() - timedelta(days=PAST_DAYS))
            end = local_midnight(now.astimezone().date() + timedelta(days=FUTURE_DAYS))
            report = SyncReport()
            for source, provider in self.providers.items():
                if not provider.is_connected():
                    report.results[source] = ProviderResult("disconnected")
                    continue
                report.results[source] = self._sync_provider(provider, start, end)
            self.repo.prune_before(to_utc_str(now - timedelta(days=7)))
            return report

    def _sync_provider(self, provider: CalendarProvider, start: datetime, end: datetime) -> ProviderResult:
        source = provider.source
        try:
            calendars = provider.list_calendars()
            self.repo.upsert_calendars(source, calendars)
            stored = {c.calendar_id: c for c in self.repo.calendars(source)}
            count = 0
            for cal in calendars:
                info = stored.get(cal.calendar_id, cal)
                if not info.enabled:
                    continue
                events = provider.list_events(info, start, end)
                self.repo.replace_events(source, info.calendar_id, to_utc_str(start), to_utc_str(end), events)
                count += len(events)
            self.repo.record_sync(source, success=True)
            log.info("Synced %s: %d calendars, %d events", source, len(calendars), count)
            return ProviderResult("ok", "", count)
        except AuthError as exc:
            self.repo.record_sync(source, success=False, error=str(exc))
            log.warning("%s auth error: %s", source, exc)
            return ProviderResult("auth", str(exc))
        except NetworkError as exc:
            self.repo.record_sync(source, success=False, error=str(exc))
            log.info("%s offline: %s", source, exc)
            return ProviderResult("offline", str(exc))
        except CalendarError as exc:
            self.repo.record_sync(source, success=False, error=str(exc))
            log.warning("%s error: %s", source, exc)
            return ProviderResult("error", str(exc))
        except Exception as exc:  # never let an unexpected provider bug kill the sync thread
            log.exception("Unexpected sync failure for %s", source)
            msg = f"Unexpected error ({type(exc).__name__})."
            self.repo.record_sync(source, success=False, error=msg)
            return ProviderResult("error", msg)

    # ---- queries (cache) ----------------------------------------------------
    def calendars(self) -> list[CalendarInfo]:
        return self.repo.calendars()

    def set_calendar_enabled(self, source: str, calendar_id: str, enabled: bool) -> None:
        self.repo.set_enabled(source, calendar_id, enabled)

    def events_on(self, day: date) -> list[CalendarEvent]:
        return self.repo.events_between(*local_day_bounds_utc(day))

    def upcoming(self, now: datetime | None = None, days: int = 14, limit: int = 50) -> list[CalendarEvent]:
        now = now or now_utc()
        events = self.repo.events_between(to_utc_str(now), to_utc_str(now + timedelta(days=days)))
        events.sort(key=lambda e: (e.start, not e.all_day))
        return events[:limit]

    def next_event(self, now: datetime | None = None) -> CalendarEvent | None:
        """The next timed event that hasn't started yet."""
        now = now or now_utc()
        future = [e for e in self.repo.events_between(to_utc_str(now), to_utc_str(now + timedelta(days=FUTURE_DAYS)))
                  if not e.all_day and e.start > now]
        return min(future, key=lambda e: e.start) if future else None

    def current_events(self, now: datetime | None = None) -> list[CalendarEvent]:
        now = now or now_utc()
        stamp = to_utc_str(now)
        return [e for e in self.repo.events_between(stamp, to_utc_str(now + timedelta(seconds=1)))
                if not e.all_day and e.start <= now < e.end]

    def remove_source(self, source: str) -> None:
        self.repo.remove_source(source)

    def state(self, source: str) -> dict:
        return self.repo.sync_state(source)
