"""Calendar account connection panels (Google OAuth and iCloud CalDAV)."""
from __future__ import annotations

import threading

from PySide6.QtCore import Qt, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from obsidian.context import AppContext
from obsidian.integrations.base import CalendarError
from obsidian.integrations.windows import open_url
from obsidian.ui import icons, theme
from obsidian.ui import branding
from obsidian.ui import privacy
from obsidian.ui.controllers import SyncController, run_async
from obsidian.ui.widgets import button, label

GOOGLE_STEPS = (
    "1. Open Google Cloud Console and create (or pick) a project.\n"
    "2. Enable the Google Calendar API for it.\n"
    "3. OAuth consent screen → External → add your Google address as a test user.\n"
    "4. Credentials → Create credentials → OAuth client ID → Desktop app.\n"
    "5. Download the JSON file and import it here."
)


class _Panel(QFrame):
    changed = Signal()

    def __init__(self, title: str, icon_name: str, subtitle: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("subCard")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 16, 18, 16)
        outer.setSpacing(10)
        head = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(icons.pixmap(icon_name, 18, theme.ACCENT))
        head.addWidget(ic)
        head.addSpacing(6)
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(label(title, "sectionLabel"))
        self.subtitle = label(subtitle, "muted", wrap=True)
        col.addWidget(self.subtitle)
        head.addLayout(col, 1)
        self.badge = label("", "chip")
        head.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignTop)
        outer.addLayout(head)
        self.content = QVBoxLayout()
        self.content.setSpacing(10)
        outer.addLayout(self.content)
        self.message = label("", "muted", wrap=True)
        self.message.hide()
        outer.addWidget(self.message)

    def set_compact(self, compact: bool) -> None:
        """Stack button rows vertically in narrow windows."""
        for row in getattr(self, "_rows", []):
            row.setDirection(row.Direction.TopToBottom if compact else row.Direction.LeftToRight)

    def show_message(self, text: str, kind: str = "muted") -> None:
        self.message.setObjectName({"error": "errorText", "success": "successText"}.get(kind, "muted"))
        self.message.style().unpolish(self.message)  # re-apply QSS for the new objectName
        self.message.style().polish(self.message)
        self.message.setText(text)
        self.message.setVisible(bool(text))

    def set_badge(self, text: str, connected: bool) -> None:
        self.badge.setText(("● " if connected else "") + text)
        self.badge.setStyleSheet(f"color: {theme.SUCCESS if connected else theme.TEXT_2};")


class GooglePanel(_Panel):
    def __init__(self, ctx: AppContext, sync: SyncController | None, parent: QWidget | None = None) -> None:
        super().__init__("Google Calendar", "calendar",
                         "The calendars Notion Calendar shows come from your Google account. "
                         f"{branding.NAME} reads them directly, read-only.", parent)
        self.ctx = ctx
        self.sync = sync
        self.busy = False

        self.steps = label(GOOGLE_STEPS, "muted", wrap=True)
        self.content.addWidget(self.steps)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.console_btn = button("Open Cloud Console", "ghost", "link")
        self.console_btn.clicked.connect(lambda: open_url("https://console.cloud.google.com/apis/credentials"))
        self.import_btn = button("Import client file…", "", "upload")
        self.import_btn.clicked.connect(self._import)
        self.connect_btn = button("Connect Google", "primary", "arrow-right")
        self.connect_btn.clicked.connect(self._connect)
        self.disconnect_btn = button("Disconnect", "danger")
        self.disconnect_btn.clicked.connect(self._disconnect)
        self.remove_client_btn = button("Remove client file", "ghost")
        self.remove_client_btn.clicked.connect(self._remove_client)
        self.copy_btn = button("Copy sign-in link", "ghost", "link")
        self.copy_btn.setToolTip("Paste this into the browser where you're signed in to Google")
        self.copy_btn.clicked.connect(self._copy_link)
        self.cancel_btn = button("Cancel", "")
        self.cancel_btn.clicked.connect(self._cancel)
        for b in (self.console_btn, self.import_btn, self.remove_client_btn, self.copy_btn):
            row.addWidget(b)
        row.addStretch(1)
        self.button_row = row
        self._rows = [row]
        row.addWidget(self.disconnect_btn)
        row.addWidget(self.cancel_btn)
        row.addWidget(self.connect_btn)
        self.content.addLayout(row)
        self._cancel_event: threading.Event | None = None
        self._auth_url = ""
        if sync:
            # Bound QObject slot: Qt disconnects it automatically if this panel is destroyed.
            sync.status_changed.connect(self._on_sync_status)
        self.refresh()

    @Slot(str, str)
    def _on_sync_status(self, _state: str, _text: str) -> None:
        self.refresh()

    def refresh(self) -> None:
        g = self.ctx.google
        has_client = g.has_client_config()
        connected = g.is_connected()
        self.steps.setVisible(not has_client)
        self.console_btn.setVisible(not has_client)
        self.import_btn.setVisible(not connected and not self.busy)
        self.import_btn.setText("Replace client file…" if has_client else "Import client file…")
        self.remove_client_btn.setVisible(has_client and not connected and not self.busy)
        self.copy_btn.setVisible(self.busy and bool(self._auth_url))
        self.cancel_btn.setVisible(self.busy)
        self.connect_btn.setVisible(has_client and not connected)
        self.connect_btn.setEnabled(not self.busy)
        self.connect_btn.setText("Waiting for Google…" if self.busy else "Connect Google")
        self.disconnect_btn.setVisible(connected)
        if connected:
            self.set_badge(privacy.mask(g.account_label()), True)
            state = self.ctx.calendar.state("google")
            if self.sync and self.sync.state == "auth" and state.get("last_error"):
                self.show_message(state["last_error"], "error")
                self.connect_btn.setVisible(True)
                self.connect_btn.setText("Reconnect")
            elif state.get("last_error"):
                self.show_message(state["last_error"], "muted")
            else:
                self.show_message("")
        elif has_client:
            self.set_badge(f"Client {g.client_id_hint()}", False)
        else:
            self.set_badge("Not set up", False)

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import Google OAuth client file", "",
                                              "Google client file (*.json)")
        if not path:
            return
        try:
            self.ctx.google.import_client_config(path)
        except CalendarError as exc:
            self.show_message(str(exc), "error")
            return
        self.show_message("Client file stored securely in Windows Credential Manager. "
                          "You can delete the downloaded file now.", "success")
        self.refresh()
        self.changed.emit()

    def _remove_client(self) -> None:
        self.ctx.google.remove_client_config()
        self.show_message("")
        self.refresh()
        self.changed.emit()

    def _connect(self) -> None:
        if self.busy:
            return
        self.busy = True
        self._auth_url = ""
        cancel = threading.Event()
        self._cancel_event = cancel
        self.show_message("A browser tab opened. Sign in to Google and allow read-only calendar access. "
                          "If Google shows an error, click Cancel and check the step it mentions.")
        self.refresh()

        def got_url(url: str) -> None:
            self._auth_url = url  # plain attribute write; picked up by the next refresh
        run_async(lambda: self.ctx.google.connect(cancel=cancel, on_url=got_url),
                  self._connected, self._connect_failed)
        QTimer.singleShot(800, self.refresh)  # reveal "Copy sign-in link" once the URL exists

    def _cancel(self) -> None:
        if self._cancel_event:
            self._cancel_event.set()
        self.cancel_btn.setEnabled(False)

    def _copy_link(self) -> None:
        if self._auth_url:
            QGuiApplication.clipboard().setText(self._auth_url)
            self.show_message("Sign-in link copied. Paste it into the browser where you use your Google account.")

    def _connected(self, account: str) -> None:
        self.busy = False
        self.cancel_btn.setEnabled(True)
        self.show_message(f"Connected{(' as ' + privacy.mask(account)) if account else ''}.", "success")
        self.refresh()
        self.changed.emit()
        if self.sync:
            self.sync.sync_now()

    def _connect_failed(self, exc: Exception) -> None:
        self.busy = False
        self.cancel_btn.setEnabled(True)
        self.show_message(str(exc) if isinstance(exc, CalendarError) else "Sign-in failed.", "error")
        self.refresh()

    def _disconnect(self) -> None:
        run_async(self.ctx.google.disconnect, lambda _: self._after_disconnect())

    def _after_disconnect(self) -> None:
        self.ctx.calendar.remove_source("google")
        self.show_message("Disconnected. Cached Google events were removed.")
        self.refresh()
        self.changed.emit()
        if self.sync:
            self.sync.sync_now()


class ICloudPanel(_Panel):
    def __init__(self, ctx: AppContext, sync: SyncController | None, parent: QWidget | None = None) -> None:
        super().__init__("iCloud Calendar", "cloud",
                         "Optional. Uses CalDAV with an app-specific password from appleid.apple.com.", parent)
        self.ctx = ctx
        self.sync = sync
        self.form = QWidget()
        form = QHBoxLayout(self.form)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(8)
        self.user = QLineEdit()
        self.user.setPlaceholderText("Apple ID (email)")
        self.user.setMaxLength(254)
        self.password = QLineEdit()
        self.password.setPlaceholderText("App-specific password")
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setMaxLength(64)
        self.password.returnPressed.connect(self._connect)
        self.connect_btn = button("Connect", "primary")
        self.connect_btn.clicked.connect(self._connect)
        form.addWidget(self.user, 3)
        form.addWidget(self.password, 3)
        form.addWidget(self.connect_btn)
        self.content.addWidget(self.form)
        row = QHBoxLayout()
        self.help_btn = button("Create app-specific password", "ghost", "link")
        self.help_btn.clicked.connect(lambda: open_url("https://account.apple.com/account/manage"))
        row.addWidget(self.help_btn)
        row.addStretch(1)
        self.disconnect_btn = button("Disconnect", "danger")
        self.disconnect_btn.clicked.connect(self._disconnect)
        row.addWidget(self.disconnect_btn)
        self.content.addLayout(row)
        self._rows = [form, row]
        self.refresh()

    def refresh(self) -> None:
        connected = self.ctx.icloud.is_connected()
        self.form.setVisible(not connected)
        self.help_btn.setVisible(not connected)
        self.disconnect_btn.setVisible(connected)
        self.set_badge(privacy.mask(self.ctx.icloud.account_label()) if connected else "Not connected", connected)

    def _connect(self) -> None:
        user, pw = self.user.text(), self.password.text()
        self.connect_btn.setEnabled(False)
        self.connect_btn.setText("Checking…")
        self.show_message("")
        run_async(lambda: self.ctx.icloud.connect(user, pw), self._connected, self._failed)

    def _connected(self, account: str) -> None:
        self.password.clear()
        self.connect_btn.setEnabled(True)
        self.connect_btn.setText("Connect")
        self.show_message(f"Connected as {privacy.mask(account)}.", "success")
        self.refresh()
        self.changed.emit()
        if self.sync:
            self.sync.sync_now()

    def _failed(self, exc: Exception) -> None:
        self.connect_btn.setEnabled(True)
        self.connect_btn.setText("Connect")
        self.show_message(str(exc) if isinstance(exc, CalendarError) else "Could not connect to iCloud.", "error")

    def _disconnect(self) -> None:
        self.ctx.icloud.disconnect()
        self.ctx.calendar.remove_source("icloud")
        self.show_message("Disconnected. Cached iCloud events were removed.")
        self.refresh()
        self.changed.emit()
        if self.sync:
            self.sync.sync_now()
