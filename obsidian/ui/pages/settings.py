"""Settings: Windows behaviour, daily targets, calendar accounts, data."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QBoxLayout, QFileDialog, QHBoxLayout, QSpinBox, QVBoxLayout, QWidget

from obsidian import __version__
from obsidian.config import data_dir, is_frozen
from obsidian.core.validation import ValidationError
from obsidian.integrations.windows import create_desktop_shortcut, shortcut_path
from obsidian.ui import theme
from obsidian.ui import branding
from obsidian.ui.accounts import GooglePanel, ICloudPanel
from obsidian.ui.personalise import PersonaliseCard
from obsidian.ui.hub import Hub, Page
from obsidian.ui.widgets import Card, PageHeader, SettingRow, ToggleSwitch, button, divider, label, scroll_page


class SettingsPage(Page):
    def __init__(self, ctx, hub: Hub, parent: QWidget | None = None) -> None:
        super().__init__(ctx, hub, parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        area, lay = scroll_page()
        root.addWidget(area)
        self.scroll_layout = lay
        lay.addWidget(PageHeader("Settings", "Preferences are saved automatically."))

        self.row = row = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        row.setSpacing(18)
        left = QVBoxLayout()
        left.setSpacing(18)
        right = QVBoxLayout()
        right.setSpacing(18)
        row.addLayout(left, 1)
        row.addLayout(right, 1)
        lay.addLayout(row)

        # Windows ------------------------------------------------------------
        win = Card("Windows")
        self.startup = ToggleSwitch(ctx.startup.is_enabled())
        self.startup.toggled.connect(self._startup)
        win.body.addWidget(SettingRow("Launch at Windows startup", f"Start {branding.NAME} automatically when you sign in.",
                                      self.startup))
        self.toggles: dict[str, ToggleSwitch] = {}
        for key, title, desc in (
            ("start_minimized", "Start in the tray at login", "When launched at sign-in, stay quietly in the tray."),
            ("close_to_tray", "Keep running when closed", f"Closing the window hides {branding.NAME} to the system tray."),
            ("minimize_to_tray", "Minimise to tray", "Minimising hides the taskbar button; reopen from the tray."),
            ("always_on_top", "Always on top", f"Keep the {branding.NAME} window above other windows."),
            ("notifications", "Notifications", "Show break and focus notifications from the tray."),
        ):
            sw = ToggleSwitch(bool(ctx.settings.get(key)))
            sw.toggled.connect(lambda v, k=key: ctx.settings.set(k, v))
            self.toggles[key] = sw
            win.body.addWidget(divider())
            win.body.addWidget(SettingRow(title, desc, sw))
        left.addWidget(win)

        # Desktop widgets ---------------------------------------------------------
        wcard = Card("Desktop widgets")
        sw = ToggleSwitch(bool(ctx.settings.get("widget_enabled")))
        sw.toggled.connect(lambda v: ctx.settings.set("widget_enabled", v))
        self.toggles["widget_enabled"] = sw
        wcard.body.addWidget(SettingRow(
            "Show desktop widgets",
            "Cards on your desktop with the things you choose. Drag to move, drag an edge or corner to resize, "
            f"double-click to open {branding.NAME}. Right-click (or ⚙) to customise, duplicate or remove one.",
            sw))
        wcard.body.addWidget(divider())
        add = button("Add widget", "", "plus")
        add.clicked.connect(lambda: self.window().widgets.add())
        wcard.body.addWidget(SettingRow("New widget", "Each widget has its own contents, size and position.", add))
        wcard.body.addWidget(divider())
        add_music = button("Add music widget", "", "music")
        add_music.clicked.connect(lambda: self.window().widgets.add_music())
        wcard.body.addWidget(SettingRow(
            "Music widget", "Shows what's playing in Apple Music, with play/pause, next and previous. "
            "Uses Windows' media controls, so no Apple sign-in is needed.", add_music))
        wcard.body.addWidget(divider())
        self.lock_switch = ToggleSwitch(False)
        self.lock_switch.toggled.connect(lambda v: self.window().widgets.lock_all(v))
        wcard.body.addWidget(SettingRow(
            "Lock widgets", "Stop all widgets from being moved or resized. Their buttons still work. "
            "Lock or unlock a single widget from its right-click menu.", self.lock_switch))
        wcard.body.addWidget(divider())
        reset = button("Reset positions", "", "pin")
        reset.clicked.connect(lambda: (ctx.settings.set("widget_enabled", True),
                                       self.window().widgets.reset_positions()))
        wcard.body.addWidget(SettingRow("Widget positions", "Line the widgets up again in the top-right corner.",
                                        reset))
        left.addWidget(wcard)

        # Daily targets ---------------------------------------------------------
        targets = Card("Daily targets")
        self.focus_target = QSpinBox()
        self.focus_target.setRange(15, 960)
        self.focus_target.setSingleStep(15)
        self.focus_target.setSuffix(" min")
        self.focus_target.setFixedWidth(110)
        self.focus_target.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.focus_target.setValue(int(ctx.settings.get("daily_focus_target_minutes")))
        self.focus_target.valueChanged.connect(lambda v: self._set("daily_focus_target_minutes", v))
        targets.body.addWidget(SettingRow("Focus time", "Minutes of focused work you aim for each day.",
                                          self.focus_target))
        targets.body.addWidget(divider())
        self.task_target = QSpinBox()
        self.task_target.setRange(1, 50)
        self.task_target.setFixedWidth(110)
        self.task_target.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.task_target.setValue(int(ctx.settings.get("daily_task_target")))
        self.task_target.valueChanged.connect(lambda v: self._set("daily_task_target", v))
        targets.body.addWidget(SettingRow("Tasks completed", "How many tasks you aim to finish each day.",
                                          self.task_target))
        for key, title, desc in (
            ("pep_talk", "Dashboard pep talk",
             "A rotating line on the dashboard that cheers you on — or roasts you — based on today's focus."),
            ("agenda_tasks", "Calendar events as tasks",
             "Show yesterday's and today's events in Tasks so you can tick off what you actually did."),
        ):
            sw = ToggleSwitch(bool(ctx.settings.get(key)))
            sw.toggled.connect(lambda v, k=key: ctx.settings.set(k, v))
            self.toggles[key] = sw
            targets.body.addWidget(divider())
            targets.body.addWidget(SettingRow(title, desc, sw))
        left.addWidget(targets)

        # Privacy -----------------------------------------------------------------
        priv = Card("Privacy")
        hide = ToggleSwitch(bool(ctx.settings.get("hide_emails")))
        hide.toggled.connect(lambda v: ctx.settings.set("hide_emails", v))
        self.toggles["hide_emails"] = hide
        priv.body.addWidget(SettingRow(
            "Hide email addresses",
            "Masks emails everywhere they appear (calendar names, connected accounts, events, tasks and "
            "desktop widgets), e.g. you@gmail.com becomes ••••••@gmail.com. Handy for screenshots and "
            "screen sharing.", hide))
        bar = ToggleSwitch(bool(ctx.settings.get("bar_bridge")))
        bar.toggled.connect(lambda v: ctx.settings.set("bar_bridge", v))
        self.toggles["bar_bridge"] = bar
        priv.body.addWidget(divider())
        priv.body.addWidget(SettingRow(
            "Share with TopBar",
            "Lets TopBar show your focus timer, pep talk and today's progress, and start or pause focus from "
            "the bar. It's a local connection that only your Windows account can open; nothing leaves this PC.",
            bar))
        left.addWidget(priv)

        # Data -------------------------------------------------------------------
        data = Card("Application")
        shortcut_btn = button("Create desktop shortcut", "", "link")
        shortcut_btn.clicked.connect(self._shortcut)
        data.body.addWidget(SettingRow("Desktop shortcut", f"Add a {branding.NAME} shortcut to your desktop.", shortcut_btn))
        data.body.addWidget(divider())
        folder_btn = button("Open data folder", "", "folder")
        folder_btn.clicked.connect(lambda: os.startfile(str(data_dir())))  # noqa: S606
        data.body.addWidget(SettingRow("Local data", str(data_dir()), folder_btn))
        data.body.addWidget(divider())
        restart_btn = button("Restart", "", "refresh")
        restart_btn.clicked.connect(lambda: self.window().restart())
        data.body.addWidget(SettingRow(f"{branding.NAME} {__version__}{'' if is_frozen() else ' (source)'}",
                                       "Restart to apply an update or recover from a problem.", restart_btn))
        data.body.addWidget(divider())
        upd = QWidget()
        ul = QHBoxLayout(upd)
        ul.setContentsMargins(0, 0, 0, 0)
        ul.setSpacing(8)
        self.install_now = button("Install now", "primary", "upload")
        self.install_now.clicked.connect(lambda: self.window().install_pending_update())
        self.install_now.hide()
        pick = button("Install update…", "", "folder")
        pick.clicked.connect(self._pick_update)
        pick.setEnabled(is_frozen())
        ul.addWidget(self.install_now)
        ul.addWidget(pick)
        self.update_row = SettingRow("Updates", "You're on the latest build.", upd)
        self.update_status = self.update_row.description_label
        data.body.addWidget(self.update_row)
        hub.update_available.connect(self._on_update)
        data.body.addWidget(divider())
        data.body.addWidget(label("Tokens are kept in Windows Credential Manager, never in the database.", "faint",
                                  wrap=True))
        left.addWidget(data)
        left.addStretch(1)

        # Accounts -------------------------------------------------------------
        # Personalise: colours, name, logo
        self.personalise = PersonaliseCard(ctx, hub.toast, lambda: self.window().restart())
        right.addWidget(self.personalise)

        accounts = Card("Calendar accounts")
        self.google = GooglePanel(ctx, hub.sync)
        self.icloud = ICloudPanel(ctx, hub.sync)
        self.google.changed.connect(hub.calendar_changed.emit)
        self.icloud.changed.connect(hub.calendar_changed.emit)
        accounts.body.addWidget(self.google)
        accounts.body.addWidget(self.icloud)
        right.addWidget(accounts)
        right.addStretch(1)

        hub.settings_changed.connect(self._on_setting)

    def apply_mode(self, mode: str) -> None:
        self.row.setDirection(QBoxLayout.Direction.LeftToRight if mode == "wide"
                              else QBoxLayout.Direction.TopToBottom)
        compact = mode == "compact"
        for row in self.findChildren(SettingRow):
            row.set_stacked(compact)
        self.google.set_compact(compact)
        self.icloud.set_compact(compact)
        self.personalise.set_columns(2 if compact else 4)

    def _set(self, key: str, value) -> None:
        try:
            self.ctx.settings.set(key, value)
        except ValidationError as exc:
            self.hub.toast(str(exc), "error")

    def _startup(self, on: bool) -> None:
        try:
            self.ctx.startup.set_enabled(on)
            self.hub.toast(f"{branding.NAME} will start with Windows" if on else "Startup with Windows disabled", "success")
        except OSError as exc:
            self.hub.toast(f"Could not change startup setting: {exc}", "error")
            self.startup.blockSignals(True)
            self.startup.setChecked(self.ctx.startup.is_enabled())
            self.startup.blockSignals(False)

    def _on_update(self, path: str) -> None:
        self.install_now.setVisible(bool(path))
        self.update_status.setText("A new version is ready to install." if path else "You're on the latest build.")
        self.update_status.setStyleSheet(f"color: {theme.ACCENT_HI};" if path else "")

    def _pick_update(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose the new OBSIDIAN.exe", "", "OBSIDIAN (*.exe)")
        if path:
            self.window().install_update(Path(path))

    def _shortcut(self) -> None:
        try:
            create_desktop_shortcut()
            self.hub.toast(f"Shortcut created: {shortcut_path().name}", "success")
        except Exception as exc:  # COM/PowerShell failures
            self.hub.toast(f"Could not create shortcut ({type(exc).__name__})", "error")

    def _sync_lock_switch(self) -> None:
        widgets = getattr(self.window(), "widgets", None)
        if widgets is not None and self.lock_switch.isChecked() != widgets.all_locked:
            self.lock_switch.blockSignals(True)
            self.lock_switch.setChecked(widgets.all_locked)
            self.lock_switch.blockSignals(False)

    def _on_setting(self, key: str, value) -> None:
        if key == "desktop_widgets":
            self._sync_lock_switch()
        sw = self.toggles.get(key)
        if sw and sw.isChecked() != bool(value):
            sw.blockSignals(True)
            sw.setChecked(bool(value))
            sw.blockSignals(False)

    def showEvent(self, event) -> None:
        self._dirty = True  # account state can change elsewhere (sync errors), always re-read
        super().showEvent(event)

    def refresh(self) -> None:
        self._sync_lock_switch()
        self.startup.blockSignals(True)
        self.startup.setChecked(self.ctx.startup.is_enabled())
        self.startup.blockSignals(False)
        self.google.refresh()
        self.icloud.refresh()
