import json
from datetime import date, datetime, timedelta

import pytest
from google.oauth2.credentials import Credentials

from obsidian.core.models import CalendarEvent, CalendarInfo
from obsidian.core.timeutil import UTC, now_utc
from obsidian.integrations.base import AuthError, CalendarError, NetworkError
from obsidian.integrations.google_calendar import (
    CLIENT_KEY, TOKEN_KEY, GoogleCalendarProvider, _event_from_api, parse_client_config,
)
from obsidian.integrations.icloud_caldav import event_from_vevent
from obsidian.integrations.secure_store import SecureStore
from obsidian.services.calendar_sync import CalendarSyncService
from obsidian.storage.repositories import CalendarRepository

CLIENT = {"installed": {"client_id": "123-abc.apps.googleusercontent.com", "client_secret": "s3cret",
                        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                        "token_uri": "https://oauth2.googleapis.com/token"}}
CAL = CalendarInfo("google", "primary@example.com", "Work", "#123456")


# ---- client config -----------------------------------------------------------
def test_parse_client_config_valid():
    cfg = parse_client_config(json.dumps(CLIENT))
    assert cfg["installed"]["client_id"].endswith(".apps.googleusercontent.com")


@pytest.mark.parametrize("raw", [
    "not json", "[]", json.dumps({"web": CLIENT["installed"]}),
    json.dumps({"installed": {"client_id": "x"}}),
    json.dumps({"installed": {"client_id": "bad", "client_secret": "s"}}),
])
def test_parse_client_config_invalid(raw):
    with pytest.raises(CalendarError):
        parse_client_config(raw)


def test_import_client_config_stores_in_keyring_only(tmp_path, memory_keyring):
    f = tmp_path / "client_secret.json"
    f.write_text(json.dumps(CLIENT))
    store = SecureStore("t")
    g = GoogleCalendarProvider(store)
    assert not g.has_client_config()
    g.import_client_config(f)
    assert g.has_client_config() and not g.is_connected()
    assert any("s3cret" in v for v in memory_keyring.data.values())
    g.remove_client_config()
    assert not g.has_client_config()
    assert memory_keyring.data == {}


# ---- event parsing -----------------------------------------------------------
def test_timed_event_parsing():
    ev = _event_from_api({"id": "e1", "summary": "Standup", "htmlLink": "https://x",
                          "start": {"dateTime": "2026-03-02T09:00:00-08:00"},
                          "end": {"dateTime": "2026-03-02T09:15:00-08:00"}}, CAL)
    assert ev.start == datetime(2026, 3, 2, 17, 0, tzinfo=UTC)
    assert ev.end - ev.start == timedelta(minutes=15)
    assert not ev.all_day and ev.title == "Standup" and ev.color == "#123456"


def test_all_day_and_skips():
    ev = _event_from_api({"id": "e2", "start": {"date": "2026-03-02"}, "end": {"date": "2026-03-03"}}, CAL)
    assert ev.all_day and ev.title == "(No title)"
    assert ev.start.astimezone().date() == date(2026, 3, 2)
    assert _event_from_api({"id": "e3", "status": "cancelled"}, CAL) is None
    declined = {"id": "e4", "start": {"dateTime": "2026-03-02T09:00:00Z"}, "end": {"dateTime": "2026-03-02T10:00:00Z"},
                "attendees": [{"self": True, "responseStatus": "declined"}]}
    assert _event_from_api(declined, CAL) is None


def test_icloud_vevent_parsing():
    from icalendar import Calendar
    ics = (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//t//t//EN\r\n"
        "BEGIN:VEVENT\r\nUID:abc\r\nDTSTART:20260302T090000Z\r\nDTEND:20260302T100000Z\r\n"
        "SUMMARY:Dentist\r\nLOCATION:Main St\r\nEND:VEVENT\r\n"
        "BEGIN:VEVENT\r\nUID:allday\r\nDTSTART;VALUE=DATE:20260305\r\nSUMMARY:Holiday\r\nEND:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    comps = list(Calendar.from_ical(ics).walk("VEVENT"))
    cal = CalendarInfo("icloud", "u", "Home")
    timed = event_from_vevent(comps[0], cal)
    assert timed.title == "Dentist" and timed.location == "Main St"
    assert timed.start == datetime(2026, 3, 2, 9, tzinfo=UTC) and not timed.all_day
    allday = event_from_vevent(comps[1], cal)
    assert allday.all_day and allday.end - allday.start == timedelta(days=1)


# ---- Google HTTP handling ------------------------------------------------------
class FakeResponse:
    def __init__(self, status, payload):
        self.status_code = status
        self._payload = payload
        self.ok = 200 <= status < 300

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, dict(params or {})))
        for key, value in self.routes.items():
            if url.endswith(key):
                result = value(params) if callable(value) else value
                return result
        return FakeResponse(404, {})


def connected_google(routes):
    store = SecureStore("t")
    store.set_json(CLIENT_KEY, parse_client_config(json.dumps(CLIENT)))
    store.set_json(TOKEN_KEY, {"token": "tok", "refresh_token": "ref", "expiry": None, "account": "me@x.com"})
    session = FakeSession(routes)
    g = GoogleCalendarProvider(store, session_factory=lambda creds: session)
    return g, session


def test_google_lists_calendars_and_paginated_events():
    def events(params):
        if params.get("pageToken") == "p2":
            return FakeResponse(200, {"items": [
                {"id": "b", "summary": "B", "start": {"dateTime": "2026-03-03T09:00:00Z"},
                 "end": {"dateTime": "2026-03-03T10:00:00Z"}}]})
        return FakeResponse(200, {"nextPageToken": "p2", "items": [
            {"id": "a", "summary": "A", "start": {"dateTime": "2026-03-02T09:00:00Z"},
             "end": {"dateTime": "2026-03-02T10:00:00Z"}}]})

    g, session = connected_google({
        "/users/me/calendarList": FakeResponse(200, {"items": [
            {"id": "me@x.com", "summary": "Me", "primary": True, "selected": True, "backgroundColor": "#abc"},
            {"id": "holidays", "summary": "Holidays", "selected": False},
        ]}),
        "/events": events,
    })
    assert g.is_connected() and g.account_label() == "me@x.com"
    cals = g.list_calendars()
    assert [(c.name, c.enabled) for c in cals] == [("Me", True), ("Holidays", False)]
    evs = g.list_events(cals[0], now_utc(), now_utc() + timedelta(days=1))
    assert [e.event_id for e in evs] == ["a", "b"]
    assert session.calls[-1][1]["singleEvents"] == "true"


@pytest.mark.parametrize("status,payload,exc", [
    (401, {}, AuthError),
    (403, {"error": {"errors": [{"reason": "rateLimitExceeded"}]}}, NetworkError),
    (403, {"error": {"errors": [{"reason": "forbidden"}]}}, AuthError),
    (500, {}, NetworkError),
    (429, {}, NetworkError),
])
def test_google_http_errors(status, payload, exc):
    g, _ = connected_google({"/users/me/calendarList": FakeResponse(status, payload)})
    with pytest.raises(exc):
        g.list_calendars()


def test_google_network_failure_is_network_error():
    import requests

    class Boom:
        def get(self, *a, **k):
            raise requests.ConnectionError("offline")

    g, _ = connected_google({})
    g._session_factory = lambda creds: Boom()
    with pytest.raises(NetworkError):
        g.list_calendars()


def test_google_not_connected():
    g = GoogleCalendarProvider(SecureStore("t"))
    assert not g.is_connected()
    with pytest.raises(AuthError):
        g.list_calendars()


# ---- sync service --------------------------------------------------------------
class FakeProvider:
    source = "google"
    display_name = "Fake"

    def __init__(self):
        self.connected = True
        self.fail: Exception | None = None
        self.start = now_utc() + timedelta(hours=2)

    def is_connected(self):
        return self.connected

    def account_label(self):
        return "me"

    def list_calendars(self):
        if self.fail:
            raise self.fail
        return [CalendarInfo("google", "c1", "Work", "#111"), CalendarInfo("google", "c2", "Personal", "#222")]

    def list_events(self, cal, start, end):
        return [CalendarEvent("google", cal.calendar_id, f"{cal.calendar_id}-1", f"Meeting {cal.name}",
                              self.start, self.start + timedelta(hours=1))]


def test_sync_caches_events_and_survives_failures(ctx):
    provider = FakeProvider()
    sync = CalendarSyncService(CalendarRepository(ctx.db), [provider])
    report = sync.sync()
    assert report.ok and report.results["google"].events == 2
    assert len(sync.upcoming()) == 2
    nxt = sync.next_event()
    assert nxt is not None and nxt.title.startswith("Meeting")

    # Disable one calendar: hidden immediately and not re-fetched.
    sync.set_calendar_enabled("google", "c2", False)
    assert [e.calendar_id for e in sync.upcoming()] == ["c1"]
    sync.sync()
    assert [c.enabled for c in sync.calendars() if c.calendar_id == "c2"] == [False]

    # Offline: cache is kept, status reported, retry requested.
    provider.fail = NetworkError("offline")
    report = sync.sync()
    assert report.results["google"].status == "offline" and report.needs_retry
    assert len(sync.upcoming()) == 1
    assert sync.state("google")["last_error"] == "offline"

    # Auth failure: no retry loop, user must reconnect.
    provider.fail = AuthError("expired")
    report = sync.sync()
    assert report.results["google"].status == "auth" and not report.needs_retry

    provider.fail = None
    assert sync.sync().ok and sync.state("google")["last_error"] is None

    provider.connected = False
    assert sync.sync().results["google"].status == "disconnected"
    sync.remove_source("google")
    assert sync.upcoming() == [] and sync.calendars() == []


def test_sync_replaces_moved_and_deleted_events(ctx):
    provider = FakeProvider()
    sync = CalendarSyncService(CalendarRepository(ctx.db), [provider])
    sync.sync()
    provider.list_events = lambda cal, s, e: []  # events were deleted remotely
    sync.sync()
    assert sync.upcoming() == []


def test_unexpected_provider_exception_is_contained(ctx):
    provider = FakeProvider()
    provider.fail = ZeroDivisionError()
    sync = CalendarSyncService(CalendarRepository(ctx.db), [provider])
    assert sync.sync().results["google"].status == "error"
