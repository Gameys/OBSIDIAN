"""Google loopback sign-in flow: success, Google error redirect, cancel, stray requests, panel lifetime."""
import json
import threading
import time
import urllib.request
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse

import pytest

from obsidian.integrations.base import AuthError
from obsidian.integrations.google_calendar import (
    CLIENT_KEY, TOKEN_KEY, GoogleCalendarProvider, parse_client_config,
)
from obsidian.integrations.secure_store import SecureStore
from tests.test_calendar import CLIENT, FakeResponse, FakeSession


def provider(routes=None):
    store = SecureStore("t")
    store.set_json(CLIENT_KEY, parse_client_config(json.dumps(CLIENT)))
    session = FakeSession(routes or {})
    return GoogleCalendarProvider(store, session_factory=lambda creds: session), store


def run_connect(g, **kwargs):
    box = {}
    urls = []

    def target():
        try:
            box["result"] = g.connect(on_url=urls.append, open_browser=False, timeout_seconds=10, **kwargs)
        except Exception as exc:  # noqa: BLE001
            box["error"] = exc
    t = threading.Thread(target=target)
    t.start()
    deadline = time.time() + 5
    while not urls and time.time() < deadline:
        time.sleep(0.01)
    assert urls, "sign-in URL was not produced"
    return t, box, urls[0]


def redirect(auth_url, query):
    q = parse_qs(urlparse(auth_url).query)
    base = q["redirect_uri"][0]
    state = q["state"][0]
    try:
        return urllib.request.urlopen(f"{base}?{query}&state={state}", timeout=5).read().decode()
    except HTTPError as e:
        return e.code


def test_signin_url_is_readonly_pkce_loopback():
    g, _ = provider()
    cancel = threading.Event()
    t, box, url = run_connect(g, cancel=cancel)
    q = parse_qs(urlparse(url).query)
    assert q["scope"] == ["https://www.googleapis.com/auth/calendar.readonly"]
    assert q["code_challenge_method"] == ["S256"] and q["access_type"] == ["offline"]
    assert q["redirect_uri"][0].startswith("http://127.0.0.1:")
    cancel.set()
    t.join(3)
    assert not t.is_alive() and "cancelled" in str(box["error"]).lower()


def test_google_error_redirect_is_reported_not_hung():
    g, _ = provider()
    t, box, url = run_connect(g)
    page = redirect(url, "error=access_denied")
    assert "did not complete" in page
    t.join(3)
    assert isinstance(box["error"], AuthError) and "Test users" in str(box["error"])
    assert not g.is_connected()


def test_stray_requests_are_ignored():
    g, _ = provider()
    cancel = threading.Event()
    t, box, url = run_connect(g, cancel=cancel)
    base = parse_qs(urlparse(url).query)["redirect_uri"][0]
    with pytest.raises(HTTPError):
        urllib.request.urlopen(base + "favicon.ico", timeout=5)
    time.sleep(0.6)
    assert t.is_alive()  # still waiting for the real callback
    cancel.set()
    t.join(3)


def test_successful_signin_stores_token(monkeypatch):
    from google_auth_oauthlib.flow import Flow

    def fake_fetch_token(self, **kwargs):
        assert kwargs["authorization_response"].startswith("https://127.0.0.1:")
        assert "code=abc" in kwargs["authorization_response"]
        self.oauth2session.token = {"access_token": "acc", "refresh_token": "ref", "token_type": "Bearer",
                                    "expires_in": 3600, "expires_at": time.time() + 3600}
        return self.oauth2session.token
    monkeypatch.setattr(Flow, "fetch_token", fake_fetch_token)
    g, store = provider({"/calendars/primary": FakeResponse(200, {"id": "me@gmail.com"})})
    t, box, url = run_connect(g)
    page = redirect(url, "code=abc")
    assert "Connected to Google Calendar" in page
    t.join(5)
    assert box.get("result") == "me@gmail.com", box
    token = store.get_json(TOKEN_KEY)
    assert token["refresh_token"] == "ref" and token["account"] == "me@gmail.com"
    assert g.is_connected()


def test_deleted_panel_no_longer_receives_sync_updates(qapp_fixture, ctx):
    import sys

    from PySide6.QtCore import QCoreApplication, QEvent

    from obsidian.ui.accounts import GooglePanel
    from obsidian.ui.controllers import SyncController

    errors = []
    old_hook = sys.excepthook
    sys.excepthook = lambda *a: errors.append(a)
    try:
        sync = SyncController(ctx)
        panel = GooglePanel(ctx, sync)
        panel.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        sync.status_changed.emit("ok", "Synced")  # previously raised "C++ object already deleted"
        qapp_fixture.processEvents()
    finally:
        sys.excepthook = old_hook
    assert errors == []


@pytest.fixture
def qapp_fixture():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])
