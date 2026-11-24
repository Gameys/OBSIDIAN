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
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

import requests
from google.auth.exceptions import RefreshError, TransportError
from google.auth.transport.requests import AuthorizedSession, Request
from google.oauth2.credentials import Credentials

from obsidian.core.models import CalendarEvent, CalendarInfo
from obsidian.core.timeutil import UTC, local_midnight, parse_rfc3339
from obsidian.integrations.base import AuthError, CalendarError, NetworkError
from obsidian.integrations.secure_store import SecureStore

log = logging.getLogger(__name__)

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
        self._session_factory = session_factory or AuthorizedSession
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

    def connect(self, timeout_seconds: int = 300) -> str:
        """Run the browser consent flow (blocking — call from a worker thread). Returns the account."""
        from google_auth_oauthlib.flow import InstalledAppFlow

        client = self.store.get_json(CLIENT_KEY)
        if not client:
            raise AuthError("Import your Google OAuth client file first.")
        flow = InstalledAppFlow.from_client_config(client, SCOPES)
        try:
            creds = flow.run_local_server(
                host="localhost", port=0, open_browser=True, timeout_seconds=timeout_seconds,
                prompt="consent", access_type="offline",
                success_message="OBSIDIAN is connected to Google Calendar. You can close this tab.",
            )
        except Exception as exc:  # the flow raises a variety of errors (timeout, denied, socket)
            log.warning("Google OAuth flow failed: %s", type(exc).__name__)
            raise AuthError("Google sign-in was cancelled or did not complete.") from None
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
            try:  # best effort; local removal already happened
                requests.post("https://oauth2.googleapis.com/revoke", params={"token": revoke},
                              timeout=10)
            except requests.RequestException:
                pass

    # ---- HTTP -----------------------------------------------------------
    def _session(self):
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
        return self._session_factory(creds)

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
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
