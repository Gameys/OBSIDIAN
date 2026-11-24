"""Common interface for calendar providers."""
from __future__ import annotations

from datetime import datetime
from typing import Protocol

from obsidian.core.models import CalendarEvent, CalendarInfo


class CalendarError(RuntimeError):
    """Base class. ``str(exc)`` is a user-presentable message without secrets."""


class AuthError(CalendarError):
    """Credentials are missing, revoked or expired: the user must reconnect."""


class NetworkError(CalendarError):
    """Transient failure (offline, timeout, 5xx, rate limit): retry later."""


class CalendarProvider(Protocol):
    source: str
    display_name: str

    def is_connected(self) -> bool: ...

    def account_label(self) -> str: ...

    def list_calendars(self) -> list[CalendarInfo]: ...

    def list_events(self, calendar: CalendarInfo, start: datetime, end: datetime) -> list[CalendarEvent]: ...
