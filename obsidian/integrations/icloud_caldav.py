"""Optional iCloud calendar integration over CalDAV.

iCloud requires an app-specific password (appleid.apple.com → Sign-In and Security →
App-Specific Passwords). The Apple ID and password are stored only in Windows Credential Manager.
"""
from __future__ import annotations

import hashlib
import logging
from datetime import date, datetime, timedelta
from typing import Any

from obsidian.core.models import CalendarEvent, CalendarInfo
from obsidian.core.timeutil import UTC, local_midnight
from obsidian.core.validation import ValidationError, clean_email, clean_text
from obsidian.integrations.base import AuthError, CalendarError, NetworkError
from obsidian.integrations.secure_store import SecureStore

log = logging.getLogger(__name__)

ICLOUD_URL = "https://caldav.icloud.com"
CRED_KEY = "icloud.credentials"
_PALETTE = ["#8FA6C8", "#B7BDC9", "#7FB0A8", "#C3A57A", "#A894C4", "#C48D8D"]


def _to_datetime(value: Any) -> tuple[datetime, bool]:
    """Return (aware datetime, is_all_day) for an iCalendar DTSTART/DTEND value."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.astimezone()  # floating time = local time
        return value, False
    if isinstance(value, date):
        return local_midnight(value), True
    raise ValueError("unsupported date value")


def event_from_vevent(component, calendar: CalendarInfo) -> CalendarEvent | None:
    """Convert an icalendar VEVENT component into a CalendarEvent."""
    if str(component.get("STATUS", "")).upper() == "CANCELLED":
        return None
    dtstart = component.get("DTSTART")
    if dtstart is None:
        return None
    try:
        start, all_day = _to_datetime(dtstart.dt)
        dtend = component.get("DTEND")
        if dtend is not None:
            end, _ = _to_datetime(dtend.dt)
        elif component.get("DURATION") is not None:
            end = start + component.get("DURATION").dt
        else:
            end = start + (timedelta(days=1) if all_day else timedelta(0))
    except (ValueError, TypeError, AttributeError):
        return None
    if end < start:
        end = start
    uid = str(component.get("UID", ""))
    recurrence = component.get("RECURRENCE-ID")
    key = uid + "|" + (recurrence.dt.isoformat() if recurrence is not None else start.isoformat())
    return CalendarEvent(
        source="icloud",
        calendar_id=calendar.calendar_id,
        event_id=hashlib.sha1(key.encode()).hexdigest(),
        title=str(component.get("SUMMARY", "") or "(No title)").strip()[:300],
        start=start.astimezone(UTC),
        end=end.astimezone(UTC),
        all_day=all_day,
        location=str(component.get("LOCATION", "") or "")[:300],
        calendar_name=calendar.name,
        color=calendar.color,
    )


class ICloudCalDAVProvider:
    source = "icloud"
    display_name = "iCloud Calendar"

    def __init__(self, store: SecureStore, client_factory=None) -> None:
        self.store = store
        self._client_factory = client_factory
        self._calendars: dict[str, Any] = {}

    def is_connected(self) -> bool:
        return self.store.get_json(CRED_KEY) is not None

    def account_label(self) -> str:
        creds = self.store.get_json(CRED_KEY) or {}
        return creds.get("username", "")

    def _client(self, username: str, password: str):
        if self._client_factory:
            return self._client_factory(username, password)
        import caldav
        return caldav.DAVClient(url=ICLOUD_URL, username=username, password=password, timeout=25)

    def _principal(self, username: str, password: str):
        import caldav.lib.error as dav_error
        try:
            return self._client(username, password).principal()
        except dav_error.AuthorizationError:
            raise AuthError("iCloud rejected the Apple ID or app-specific password.") from None
        except dav_error.DAVError as exc:
            raise NetworkError(f"iCloud CalDAV error: {type(exc).__name__}") from None
        except OSError:
            raise NetworkError("Can't reach iCloud. Showing cached events.") from None
        except Exception as exc:  # niquests/requests connection errors vary by version
            name = type(exc).__name__
            if "Connection" in name or "Timeout" in name or "SSL" in name:
                raise NetworkError("Can't reach iCloud. Showing cached events.") from None
            if "Auth" in name or "Unauthorized" in str(exc):
                raise AuthError("iCloud rejected the Apple ID or app-specific password.") from None
            raise CalendarError(f"iCloud error: {name}") from None

    def connect(self, username: str, app_password: str) -> str:
        """Validate credentials against iCloud, then store them securely (blocking)."""
        try:
            user = clean_email(username)
            pw = clean_text(app_password, field="App-specific password", max_len=64).replace(" ", "")
        except ValidationError as exc:
            raise AuthError(str(exc)) from None
        principal = self._principal(user, pw)
        try:
            principal.calendars()
        except Exception:
            raise AuthError("Connected to iCloud but could not list calendars.") from None
        self.store.set_json(CRED_KEY, {"username": user, "password": pw})
        return user

    def disconnect(self) -> None:
        self.store.delete(CRED_KEY)
        self._calendars.clear()

    def _principal_from_store(self):
        creds = self.store.get_json(CRED_KEY)
        if not creds:
            raise AuthError("iCloud is not connected.")
        return self._principal(creds["username"], creds["password"])

    def list_calendars(self) -> list[CalendarInfo]:
        principal = self._principal_from_store()
        try:
            remote = principal.calendars()
        except Exception as exc:
            raise NetworkError(f"Could not list iCloud calendars ({type(exc).__name__}).") from None
        result = []
        self._calendars.clear()
        for i, cal in enumerate(remote):
            cal_id = str(cal.url)
            try:
                name = cal.get_display_name() or "iCloud"
            except Exception:
                name = getattr(cal, "name", None) or "iCloud"
            self._calendars[cal_id] = cal
            result.append(CalendarInfo(self.source, cal_id, str(name)[:200], _PALETTE[i % len(_PALETTE)],
                                       True, self.account_label()))
        return result

    def list_events(self, calendar: CalendarInfo, start: datetime, end: datetime) -> list[CalendarEvent]:
        cal = self._calendars.get(calendar.calendar_id)
        if cal is None:
            self.list_calendars()
            cal = self._calendars.get(calendar.calendar_id)
            if cal is None:
                raise CalendarError("iCloud calendar no longer exists.")
        try:
            objects = cal.search(start=start.astimezone(UTC), end=end.astimezone(UTC), event=True,
                                 expand=True)
        except Exception as exc:
            raise NetworkError(f"Could not load iCloud events ({type(exc).__name__}).") from None
        events: list[CalendarEvent] = []
        for obj in objects:
            try:
                components = list(obj.icalendar_instance.walk("VEVENT"))
            except Exception:
                continue
            for comp in components:
                ev = event_from_vevent(comp, calendar)
                if ev is not None and ev.end > start.astimezone(UTC) and ev.start < end.astimezone(UTC):
                    events.append(ev)
        return events
