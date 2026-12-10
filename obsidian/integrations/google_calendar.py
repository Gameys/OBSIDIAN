"""Google Calendar integration (OAuth 2.0 installed-app flow, read-only scope, REST v3).

Notion Calendar reads from Google Calendar accounts, so syncing the same Google account gives
OBSIDIAN the same events without Notion Calendar running.

Secrets:
* The OAuth client configuration (client_secret JSON from Google Cloud Console) is imported by the
  user and stored in Windows Credential Manager — never bundled or committed.
* The user's refresh/access token is stored in Windows Credential Manager.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import webbrowser
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from typing import TYPE_CHECKING

from obsidian.core.models import CalendarEvent, CalendarInfo
from obsidian.core.timeutil import UTC, local_midnight, parse_rfc3339
from obsidian.integrations.base import AuthError, CalendarError, NetworkError
from obsidian.integrations.secure_store import SecureStore

if TYPE_CHECKING:
    from google.oauth2.credentials import Credentials

log = logging.getLogger(__name__)

# The Google auth / HTTP libraries take about a second to import, so they're loaded on first use
# (sign-in or sync, both in the background) instead of while OBSIDIAN is starting up.
requests = RefreshError = TransportError = AuthorizedSession = Request = Credentials = None  # type: ignore


def _google() -> None:
    global requests, RefreshError, TransportError, AuthorizedSession, Request, Credentials
    if Credentials is not None:
        return
    import requests as _requests
    from google.auth.exceptions import RefreshError as _refresh, TransportError as _transport
    from google.auth.transport.requests import AuthorizedSession as _session, Request as _request
    from google.oauth2.credentials import Credentials as _credentials
    requests, RefreshError, TransportError = _requests, _refresh, _transport
    AuthorizedSession, Request, Credentials = _session, _request, _credentials

SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]
API = "https://www.googleapis.com/calendar/v3"
CLIENT_KEY = "google.client"
TOKEN_KEY = "google.token"
TIMEOUT = 20  # seconds per HTTP request


def parse_client_config(raw: str | bytes) -> dict[str, Any]:
    """Validate a client_secret JSON downloaded from Google Cloud Console (Desktop app type)."""
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise CalendarError("That file is not valid JSON.") from None
    if not isinstance(data, dict):
        raise CalendarError("That file is not a Google OAuth client file.")
    if "web" in data and "installed" not in data:
        raise CalendarError(
            "This is a 'Web application' client. Create an OAuth client of type 'Desktop app' instead.")
    section = data.get("installed")
    if not isinstance(section, dict):
        raise CalendarError("That file is not a Google OAuth client file (missing 'installed').")
    for key in ("client_id", "client_secret"):
        if not isinstance(section.get(key), str) or not section[key].strip():
            raise CalendarError(f"The client file is missing '{key}'.")
    if not section["client_id"].endswith(".apps.googleusercontent.com"):
        raise CalendarError("The client ID does not look like a Google OAuth client ID.")
    # Keep only what is required, so the stored secret stays small.
    return {
        "installed": {
            "client_id": section["client_id"].strip(),
            "client_secret": section["client_secret"].strip(),
            "auth_uri": section.get("auth_uri", "https://accounts.google.com/o/oauth2/auth"),
            "token_uri": section.get("token_uri", "https://oauth2.googleapis.com/token"),
            "redirect_uris": ["http://localhost"],
        }
    }


_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>OBSIDIAN</title></head>
<body style="background:#090A0C;color:#F2F3F5;font-family:Segoe UI,Inter,sans-serif;display:flex;
align-items:center;justify-content:center;height:100vh;margin:0"><div style="text-align:center">
<div style="letter-spacing:6px;color:#858B98;font-size:13px">OBSIDIAN</div>
<h2 style="font-weight:600">{title}</h2><p style="color:#858B98">{text}</p></div></body></html>"""


class _LoopbackServer(HTTPServer):
    timeout = 0.5  # handle_request() returns twice a second so cancel/timeout stay responsive

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.callback_path: str | None = None


class _CallbackHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        params = parse_qs(urlparse(self.path).query)
        if "code" not in params and "error" not in params:
            self.send_response(404)
            self.end_headers()
            return
        ok = "code" in params
        page = _PAGE.format(
            title="Connected to Google Calendar" if ok else "Google sign-in did not complete",
            text="You can close this tab and return to OBSIDIAN." if ok
            else "Return to OBSIDIAN for details.")
        body = page.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        self.server.callback_path = self.path  # type: ignore[attr-defined]

    def log_message(self, *_args) -> None:  # keep the authorization code out of any log
        pass


def _describe_oauth_error(code: str) -> str:
    if code == "access_denied":
        return ("Google denied access (access_denied). Either you clicked Cancel, or your Google address "
                "is not listed under Test users on the OAuth consent screen.")
    if code in ("admin_policy_enforced", "org_internal"):
        return f"Your Google Workspace administrator blocks this app ({code})."
    return f"Google sign-in failed ({code[:60]})."


def _event_from_api(item: dict[str, Any], calendar: CalendarInfo) -> CalendarEvent | None:
    if item.get("status") == "cancelled":
        return None
    start_info, end_info = item.get("start") or {}, item.get("end") or {}
    try:
        if "dateTime" in start_info:
            start = parse_rfc3339(start_info["dateTime"])
            end = parse_rfc3339(end_info.get("dateTime", start_info["dateTime"]))
            all_day = False
        elif "date" in start_info:
            start_day = date.fromisoformat(start_info["date"])
            end_day = date.fromisoformat(end_info.get("date", start_info["date"]))
            if end_day <= start_day:
                end_day = start_day + timedelta(days=1)
            start, end, all_day = local_midnight(start_day), local_midnight(end_day), True
        else:
            return None
    except (ValueError, TypeError):
        log.warning("Skipping event with unparseable time")
        return None
    # Skip events the user declined.
    for attendee in item.get("attendees") or []:
        if attendee.get("self") and attendee.get("responseStatus") == "declined":
            return None
    return CalendarEvent(
        source="google",
        calendar_id=calendar.calendar_id,
        event_id=str(item.get("id", "")),
        title=(item.get("summary") or "(No title)").strip()[:300],
        start=start.astimezone(UTC),
        end=end.astimezone(UTC),
        all_day=all_day,
        location=(item.get("location") or "")[:300],
        link=item.get("htmlLink") or "",
        calendar_name=calendar.name,
        color=calendar.color,
    )


class GoogleCalendarProvider:
    source = "google"
    display_name = "Google Calendar"

    def __init__(self, store: SecureStore, session_factory: Callable[[Credentials], Any] | None = None):
        self.store = store
        self._session_factory = session_factory  # default: google's AuthorizedSession (loaded lazily)
        self._creds: Credentials | None = None

    # ---- client configuration -------------------------------------------
    def has_client_config(self) -> bool:
        return self.store.get_json(CLIENT_KEY) is not None

    def import_client_config(self, path: str | Path) -> None:
        p = Path(path)
        if not p.is_file():
            raise CalendarError("File not found.")
        if p.stat().st_size > 64 * 1024:
            raise CalendarError("That file is too large to be a Google OAuth client file.")
        self.store.set_json(CLIENT_KEY, parse_client_config(p.read_bytes()))

    def client_id_hint(self) -> str:
        cfg = self.store.get_json(CLIENT_KEY)
        if not cfg:
            return ""
        cid = cfg["installed"]["client_id"]
        return cid[:12] + "…" if len(cid) > 12 else cid

    def remove_client_config(self) -> None:
        self.disconnect()
        self.store.delete(CLIENT_KEY)

    # ---- tokens ---------------------------------------------------------
    def _load_credentials(self) -> Credentials | None:
        if self._creds is not None:
            return self._creds
        token = self.store.get_json(TOKEN_KEY)
        client = self.store.get_json(CLIENT_KEY)
        if not token or not client:
            return None
        info = client["installed"]
        expiry = None
        if token.get("expiry"):
            try:
                expiry = datetime.fromisoformat(token["expiry"]).replace(tzinfo=None)
            except ValueError:
                expiry = None
        _google()
        self._creds = Credentials(
            token=token.get("token"),
            refresh_token=token.get("refresh_token"),
            token_uri=info["token_uri"],
            client_id=info["client_id"],
            client_secret=info["client_secret"],
            scopes=SCOPES,
            expiry=expiry,
        )
        return self._creds

    def _save_credentials(self, creds: Credentials, account: str | None = None) -> None:
        previous = self.store.get_json(TOKEN_KEY) or {}
        self.store.set_json(TOKEN_KEY, {
            "token": creds.token,
            "refresh_token": creds.refresh_token or previous.get("refresh_token"),
            "expiry": creds.expiry.isoformat() if creds.expiry else None,
            "account": account if account is not None else previous.get("account", ""),
        })
        self._creds = creds

    def is_connected(self) -> bool:
        token = self.store.get_json(TOKEN_KEY)
        return bool(token and token.get("refresh_token"))

    def account_label(self) -> str:
        token = self.store.get_json(TOKEN_KEY) or {}
        return token.get("account", "") or "Google account"

    def connect(self, timeout_seconds: int = 180, cancel: threading.Event | None = None,
                on_url: Callable[[str], None] | None = None, open_browser: bool = True) -> str:
        """Run the browser consent flow (blocking — call from a worker thread). Returns the account.

        Uses a loopback redirect (RFC 8252) with PKCE. ``cancel`` aborts within half a second;
        ``on_url`` receives the sign-in URL so the UI can offer to copy it.
        """
        from google_auth_oauthlib.flow import Flow

        client = self.store.get_json(CLIENT_KEY)
        if not client:
            raise AuthError("Import your Google OAuth client file first.")
        flow = Flow.from_client_config(client, SCOPES)
        try:
            server = _LoopbackServer(("127.0.0.1", 0), _CallbackHandler)
        except OSError:
            raise AuthError("Could not open a local port for Google sign-in.") from None
        port = server.server_address[1]
        flow.redirect_uri = f"http://127.0.0.1:{port}/"
        auth_url, _state = flow.authorization_url(access_type="offline", prompt="consent")
        if on_url:
            on_url(auth_url)
        if open_browser:
            webbrowser.open(auth_url, new=1)
        deadline = time.monotonic() + timeout_seconds
        try:
            while server.callback_path is None:
                if cancel is not None and cancel.is_set():
                    raise AuthError("Sign-in cancelled.")
                if time.monotonic() > deadline:
                    raise AuthError(
                        "Google sign-in did not complete. If Google showed an error page such as "
                        "“Access blocked” or “Error 403: access_denied”, add your Google address under "
                        "Test users on the OAuth consent screen (Google Auth Platform → Audience), then try again.")
                server.handle_request()
        finally:
            server.server_close()
        params = parse_qs(urlparse(server.callback_path).query)
        if "error" in params:
            raise AuthError(_describe_oauth_error(params["error"][0]))
        try:
            # oauthlib insists on https; the loopback redirect itself is plain http by design.
            flow.fetch_token(authorization_response=f"https://127.0.0.1:{port}{server.callback_path}")
        except Exception as exc:
            log.warning("Google token exchange failed: %s", type(exc).__name__)
            raise AuthError("Google sign-in failed while exchanging the code. Please try again.") from None
        creds = flow.credentials
        if not creds or not creds.refresh_token:
            raise AuthError("Google did not return a refresh token. Remove OBSIDIAN's access at "
                            "myaccount.google.com/permissions and try again.")
        self._creds = creds
        account = ""
        try:
            primary = self._get("/calendars/primary")
            account = primary.get("id", "")
        except CalendarError:
            pass
        self._save_credentials(creds, account)
        return account

    def disconnect(self) -> None:
        token = self.store.get_json(TOKEN_KEY) or {}
        self.store.delete(TOKEN_KEY)
        self._creds = None
        revoke = token.get("refresh_token") or token.get("token")
        if revoke:
            _google()
            try:  # best effort; local removal already happened
                requests.post("https://oauth2.googleapis.com/revoke", params={"token": revoke},
                              timeout=10)
            except requests.RequestException:
                pass

    # ---- HTTP -----------------------------------------------------------
    def _session(self):
        _google()
        creds = self._load_credentials()
        if creds is None:
            raise AuthError("Google Calendar is not connected.")
        if not creds.valid:
            try:
                creds.refresh(Request())
            except RefreshError:
                self._creds = None
                raise AuthError("Google access expired or was revoked. Please reconnect.") from None
            except TransportError:
                raise NetworkError("Can't reach Google. Showing cached events.") from None
            self._save_credentials(creds)
        return (self._session_factory or AuthorizedSession)(creds)

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        _google()
        session = self._session()
        try:
            resp = session.get(API + path, params=params, timeout=TIMEOUT)
        except RefreshError:
            self._creds = None
            raise AuthError("Google access expired or was revoked. Please reconnect.") from None
        except (requests.RequestException, TransportError):
            raise NetworkError("Can't reach Google. Showing cached events.") from None
        if resp.status_code == 401:
            self._creds = None
            raise AuthError("Google access expired or was revoked. Please reconnect.")
        if resp.status_code == 403:
            reason = ""
            try:
                reason = resp.json()["error"]["errors"][0].get("reason", "")
            except (ValueError, KeyError, IndexError, TypeError):
                pass
            if reason in ("rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded"):
                raise NetworkError("Google rate limit reached; will retry shortly.")
            if reason == "accessNotConfigured":
                raise CalendarError("The Google Calendar API is not enabled for your Cloud project.")
            raise AuthError("Google denied access to the calendar. Please reconnect.")
        if resp.status_code == 429 or resp.status_code >= 500:
            raise NetworkError(f"Google Calendar is temporarily unavailable ({resp.status_code}).")
        if resp.status_code == 404:
            raise CalendarError("Calendar not found.")
        if not resp.ok:
            raise CalendarError(f"Google Calendar request failed ({resp.status_code}).")
        try:
            return resp.json()
        except ValueError:
            raise NetworkError("Unexpected response from Google.") from None

    # ---- calendar API ---------------------------------------------------
    def list_calendars(self) -> list[CalendarInfo]:
        result: list[CalendarInfo] = []
        page_token = None
        account = self.account_label()
        while True:
            params: dict[str, Any] = {"maxResults": 250, "minAccessRole": "freeBusyReader"}
            if page_token:
                params["pageToken"] = page_token
            data = self._get("/users/me/calendarList", params)
            for item in data.get("items", []):
                if item.get("deleted"):
                    continue
                result.append(CalendarInfo(
                    source=self.source,
                    calendar_id=item["id"],
                    name=(item.get("summaryOverride") or item.get("summary") or item["id"])[:200],
                    color=item.get("backgroundColor") or "#7C9CBF",
                    # Default to what the user sees in Google/Notion Calendar.
                    enabled=bool(item.get("selected", item.get("primary", False))),
                    account=account,
                ))
            page_token = data.get("nextPageToken")
            if not page_token:
                return result

    def list_events(self, calendar: CalendarInfo, start: datetime, end: datetime) -> list[CalendarEvent]:
        events: list[CalendarEvent] = []
        page_token = None
        from urllib.parse import quote
        path = f"/calendars/{quote(calendar.calendar_id, safe='')}/events"
        for _ in range(40):  # hard page cap — never loop forever on a bad server
            params: dict[str, Any] = {
                "timeMin": start.astimezone(UTC).isoformat().replace("+00:00", "Z"),
                "timeMax": end.astimezone(UTC).isoformat().replace("+00:00", "Z"),
                "singleEvents": "true",
                "orderBy": "startTime",
                "maxResults": 250,
                "fields": "nextPageToken,items(id,status,summary,location,htmlLink,start,end,attendees(self,responseStatus))",
            }
            if page_token:
                params["pageToken"] = page_token
            data = self._get(path, params)
            for item in data.get("items", []):
                ev = _event_from_api(item, calendar)
                if ev is not None:
                    events.append(ev)
            page_token = data.get("nextPageToken")
            if not page_token:
                break
        return events
