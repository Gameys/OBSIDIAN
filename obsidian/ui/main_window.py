"""Main window: sidebar navigation, pages, system tray and window behaviour."""
from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QByteArray, QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent, QFont, QIcon, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QHBoxLayout, QLabel, QMainWindow, QMenu, QPushButton, QStackedWidget,
    QSystemTrayIcon, QVBoxLayout, QWidget,
)

from obsidian import __version__
from obsidian.config import resource_path
from obsidian.context import AppContext
from obsidian.core.timeutil import local_today
from obsidian.integrations import updater
from obsidian.services.focus import FocusSnapshot
from obsidian.ui import icons, theme
from obsidian.ui import branding, privacy
from obsidian.ui.hub import Hub
from obsidian.ui.onboarding import OnboardingView
from obsidian.ui.pages.analytics import AnalyticsPage
from obsidian.ui.pages.calendar import CalendarPage
from obsidian.ui.pages.dashboard import DashboardPage
from obsidian.ui.pages.focus import FocusPage, mmss
from obsidian.ui.pages.goals import GoalsPage
from obsidian.ui.pages.notes import NotesPage
from obsidian.ui.pages.settings import SettingsPage
from obsidian.ui.pages.tasks import TasksPage
from obsidian.ui.rows import TaskDialog
from obsidian.ui.widget import DesktopWidget, WidgetManager
from obsidian.ui.widgets import Toast, label

log = logging.getLogger(__name__)

NAV = [
    ("dashboard", "Dashboard", "dashboard"),
    ("calendar", "Calendar", "calendar"),
    ("tasks", "Tasks", "tasks"),
    ("goals", "Goals", "goals"),
    ("focus", "Focus", "focus"),
    ("analytics", "Analytics", "analytics"),
    ("notes", "Notes", "notes"),
    ("settings", "Settings", "settings"),
]


def app_icon() -> QIcon:
    return branding.app_icon()


class LazyPages(Mapping):
    """Page widgets, each built the first time it is needed.

    ``pages[key]`` builds the page if necessary. ``values()`` / ``items()`` only cover pages that
    already exist, so refresh loops never force a build (a new page reads fresh data anyway).
    """

    def __init__(self, factories: dict[str, Callable[[], QWidget]],
                 on_build: Callable[[str, QWidget], None]) -> None:
        self._factories = factories
        self._built: dict[str, QWidget] = {}
        self._on_build = on_build

    def __getitem__(self, key: str) -> QWidget:
        page = self._built.get(key)
        if page is None:
            factory = self._factories[key]  # KeyError for unknown pages
            page = self._built[key] = factory()
            self._on_build(key, page)
        return page

    def __iter__(self):
        return iter(self._factories)

    def __len__(self) -> int:
        return len(self._factories)

    def __contains__(self, key: object) -> bool:
        return key in self._factories

    def values(self):  # type: ignore[override]
        return list(self._built.values())

    def items(self):  # type: ignore[override]
        return list(self._built.items())

    def is_built(self, key: str) -> bool:
        return key in self._built

    def missing(self) -> list[str]:
        return [k for k in self._factories if k not in self._built]


class MainWindow(QMainWindow):
    def __init__(self, ctx: AppContext, hub: Hub) -> None:
        super().__init__()
        self.ctx = ctx
        self.hub = hub
        self._quitting = False
        self.setWindowTitle(branding.NAME)
        self.setWindowIcon(app_icon())
        self.setMinimumSize(400, 480)
        self.resize(1360, 860)
        self.rail = False  # sidebar collapsed to icons

        self.root = QStackedWidget()
        self.root.setObjectName("root")
        self.setCentralWidget(self.root)
        if theme.GLASS:  # frosted theme: repaint the glass when the wallpaper changes
            from obsidian.ui import frost
            frost.source().changed.connect(self.update)

        # main shell -----------------------------------------------------------
        shell = QWidget()
        shell_lay = QHBoxLayout(shell)
        shell_lay.setContentsMargins(0, 0, 0, 0)
        shell_lay.setSpacing(0)
        shell_lay.addWidget(self._build_sidebar())
        self.pages = QStackedWidget()
        # Only the dashboard is built before the window appears; the other pages are built right
        # after it is on screen (or instantly if you open one first). Saves ~1 s at startup.
        self.page_widgets = LazyPages({
            "dashboard": lambda: DashboardPage(ctx, hub),
            "calendar": lambda: CalendarPage(ctx, hub),
            "tasks": lambda: TasksPage(ctx, hub),
            "goals": lambda: GoalsPage(ctx, hub),
            "focus": lambda: FocusPage(ctx, hub),
            "analytics": lambda: AnalyticsPage(ctx, hub),
            "notes": lambda: NotesPage(ctx, hub),
            "settings": lambda: SettingsPage(ctx, hub),
        }, self._page_built)
        self.page_widgets["dashboard"]
        shell_lay.addWidget(self.pages, 1)
        self.root.addWidget(shell)

        self.onboarding: OnboardingView | None = None
        if ctx.first_run:
            self.onboarding = OnboardingView(ctx, hub)
            self.onboarding.finished.connect(self._onboarding_done)
            self.root.addWidget(self.onboarding)
            self.root.setCurrentWidget(self.onboarding)

        self.toast = Toast(self)
        hub._toast = self.toast.show_message
        hub._navigate = self.navigate
        self.navigate("dashboard")

        # shortcuts
        for i, (key, _t, _i) in enumerate(NAV, start=1):
            QShortcut(QKeySequence(f"Ctrl+{i}"), self, activated=lambda k=key: self.navigate(k))
        QShortcut(QKeySequence("Ctrl+N"), self, activated=lambda: TaskDialog(ctx, self).exec())
        QShortcut(QKeySequence("Ctrl+Shift+N"), self, activated=self.new_note)
        QShortcut(QKeySequence("Ctrl+R"), self, activated=hub.sync.sync_now)
        QShortcut(QKeySequence("Ctrl+Q"), self, activated=self.quit)

        # desktop widget
        self.widgets = WidgetManager(ctx, hub, self._open_from_widget, self)

        # tray
        self.tray: QSystemTrayIcon | None = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self._build_tray()

        # day rollover
        self._today = local_today()
        self.day_timer = QTimer(self)
        self.day_timer.timeout.connect(self._check_day)
        self.day_timer.start(30_000)

        hub.focus.tick.connect(self._on_focus_tick)
        hub.focus.notify.connect(self._notify)
        hub.sync.status_changed.connect(self._on_sync_status)
        hub.settings_changed.connect(self._on_setting)
        self._on_focus_tick(hub.focus.snapshot())
        self._on_sync_status(hub.sync.state, hub.sync.text)

        # update detection
        self._pending_update: Path | None = None
        self._update_announced = False
        self.update_timer = QTimer(self)
        self.update_timer.timeout.connect(self.check_for_update)
        self.update_timer.start(60_000)
        QTimer.singleShot(1500, self.check_for_update)

        self._geometry_timer = QTimer(self)
        self._geometry_timer.setSingleShot(True)
        self._geometry_timer.timeout.connect(self._save_geometry)
        self._restore_geometry()
        self.apply_layout_mode(self.mode_for_width(self.width()), force=True)
        self._prebuild = QTimer(self)  # build the remaining pages one by one once we're on screen
        self._prebuild.setSingleShot(True)
        self._prebuild.timeout.connect(self._build_next_page)
        self._prebuild.start(600)
        if ctx.settings.get("always_on_top"):
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)

    @property
    def widget(self) -> DesktopWidget:
        """The first desktop widget (kept for callers that expect one)."""
        return self.widgets.first

    # ---- construction ------------------------------------------------------------
    def _build_sidebar(self) -> QWidget:
        side = QWidget()
        side.setObjectName("sidebar")
        side.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        side.setFixedWidth(236)
        self.side = side
        lay = QVBoxLayout(side)
        lay.setContentsMargins(16, 26, 16, 18)
        lay.setSpacing(4)
        self.side_lay = lay
        brand = QHBoxLayout()
        brand.setContentsMargins(8, 0, 0, 0)
        self.brand = brand
        logo = QLabel()
        logo.setPixmap(branding.logo_pixmap(26))
        logo.setToolTip(branding.NAME)
        brand.addWidget(logo)
        brand.addSpacing(8)
        self.brand_words = QWidget()
        words = QVBoxLayout(self.brand_words)
        words.setContentsMargins(0, 0, 0, 0)
        words.setSpacing(0)
        words.addWidget(label(branding.NAME.upper(), "wordmark"))
        words.addWidget(label("Personal command center", "wordmarkSub"))
        brand.addWidget(self.brand_words)
        brand.addStretch(1)
        lay.addLayout(brand)
        lay.addSpacing(28)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons: dict[str, QPushButton] = {}
        for i, (key, title, icon_name) in enumerate(NAV):
            if key == "settings":
                lay.addStretch(1)
            b = QPushButton("  " + title)
            b.setObjectName("navButton")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setIcon(icons.icon(icon_name, theme.TEXT_2, theme.TEXT, 18))
            b.setIconSize(QSize(18, 18))
            b.setToolTip(f"{title}  (Ctrl+{i + 1})")
            b.clicked.connect(lambda _=False, k=key: self.navigate(k))
            self.nav_group.addButton(b)
            self.nav_buttons[key] = b
            lay.addWidget(b)

        lay.addSpacing(12)
        self.update_chip = QPushButton("  Update ready · Restart")
        self.update_chip.setObjectName("navButton")
        self.update_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_chip.setIcon(icons.icon("upload", theme.ACCENT_HI, theme.ACCENT_HI, 18))
        self.update_chip.setIconSize(QSize(18, 18))
        self.update_chip.setStyleSheet(f"color: {theme.ACCENT_HI};")
        self.update_chip.setToolTip(f"A newer {branding.NAME} build is ready. Click to install it and restart.")
        self.update_chip.clicked.connect(self.install_pending_update)
        self.update_chip.hide()
        lay.addWidget(self.update_chip)
        self.focus_chip = QPushButton("")
        self.focus_chip.setObjectName("navButton")
        self.focus_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.focus_chip.clicked.connect(lambda: self.navigate("focus"))
        self.focus_chip.hide()
        lay.addWidget(self.focus_chip)
        self.sync_label = label("", "sidebarFooter")
        self.sync_label.setContentsMargins(12, 6, 0, 0)
        lay.addWidget(self.sync_label)
        self.ver_label = ver = label(f"v{__version__}", "sidebarFooter")
        ver.setContentsMargins(12, 2, 0, 0)
        lay.addWidget(ver)
        return side

    # ---- responsive layout --------------------------------------------------------------
    @staticmethod
    def mode_for_width(width: int) -> str:
        if width >= 1180:
            return "wide"
        if width >= 860:
            return "medium"
        return "compact"

    def apply_layout_mode(self, mode: str, force: bool = False) -> None:
        if mode == self.hub.mode and not force:
            return
        self.hub.mode = mode
        rail = mode != "wide"
        self.rail = rail
        self.side.setFixedWidth(64 if rail else 236)
        self.side_lay.setContentsMargins(*((10, 20, 10, 14) if rail else (16, 26, 16, 18)))
        self.brand.setContentsMargins(*((9, 0, 0, 0) if rail else (8, 0, 0, 0)))
        self.brand_words.setVisible(not rail)
        for key, title, _icon in NAV:
            btn = self.nav_buttons[key]
            btn.setText("" if rail else "  " + title)
            btn.setStyleSheet("padding: 10px 0px 10px 12px;" if rail else "")
        self.update_chip.setText("" if rail else "  Update ready · Restart")
        self.ver_label.setVisible(not rail)
        self.sync_label.setVisible(not rail and bool(self.sync_label.text()))
        self._on_focus_tick(self.hub.focus.snapshot())
        for page in self.page_widgets.values():
            page.set_mode(mode)

    def resizeEvent(self, event) -> None:  # noqa: D401 — Qt override
        super().resizeEvent(event)
        self.apply_layout_mode(self.mode_for_width(self.width()))
        self._geometry_timer.start(800)
        if self.toast.isVisible():
            self.toast.move((self.width() - self.toast.width()) // 2, self.height() - self.toast.height() - 28)

    def _build_tray(self) -> None:
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip(branding.NAME)
        menu = QMenu()
        open_act = QAction(f"Open {branding.NAME}", menu)
        open_act.triggered.connect(self.show_and_raise)
        f = open_act.font()
        f.setWeight(QFont.Weight.DemiBold)
        open_act.setFont(f)
        menu.addAction(open_act)
        menu.addSeparator()
        self.tray_focus = QAction("Start focus", menu)
        self.tray_focus.triggered.connect(self.ctx.focus.toggle)
        menu.addAction(self.tray_focus)
        new_task = QAction("New task…", menu)
        new_task.triggered.connect(lambda: (self.show_and_raise(), TaskDialog(self.ctx, self).exec()))
        menu.addAction(new_task)
        sync = QAction("Sync calendar", menu)
        sync.triggered.connect(self.hub.sync.sync_now)
        menu.addAction(sync)
        menu.addSeparator()
        self.tray_widget = QAction("Show desktop widgets", menu)
        self.tray_widget.setCheckable(True)
        self.tray_widget.setChecked(bool(self.ctx.settings.get("widget_enabled")))
        self.tray_widget.toggled.connect(lambda v: self.ctx.settings.set("widget_enabled", v))
        menu.addAction(self.tray_widget)
        add_widget = QAction("Add desktop widget", menu)
        add_widget.triggered.connect(lambda: self.widgets.add())
        menu.addAction(add_widget)
        add_music = QAction("Add music widget", menu)
        add_music.triggered.connect(lambda: self.widgets.add_music())
        menu.addAction(add_music)
        self.tray_lock = QAction("Lock widgets", menu)
        self.tray_lock.setCheckable(True)
        self.tray_lock.triggered.connect(lambda checked: self.widgets.lock_all(checked))
        menu.addAction(self.tray_lock)
        menu.aboutToShow.connect(lambda: self.tray_lock.setChecked(self.widgets.all_locked))
        self.tray_top = QAction("Always on top", menu)
        self.tray_top.setCheckable(True)
        self.tray_top.setChecked(bool(self.ctx.settings.get("always_on_top")))
        self.tray_top.toggled.connect(lambda v: self.ctx.settings.set("always_on_top", v))
        menu.addAction(self.tray_top)
        menu.addSeparator()
        self.tray_update = QAction("Install update and restart", menu)
        self.tray_update.triggered.connect(self.install_pending_update)
        self.tray_update.setVisible(False)
        menu.addAction(self.tray_update)
        restart_act = QAction(f"Restart {branding.NAME}", menu)
        restart_act.triggered.connect(self.restart)
        menu.addAction(restart_act)
        quit_act = QAction(f"Quit {branding.NAME}", menu)
        quit_act.triggered.connect(self.quit)
        menu.addAction(quit_act)
        self.tray_menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.messageClicked.connect(self.show_and_raise)
        self.tray.show()

    # ---- navigation ----------------------------------------------------------------
    def _page_built(self, key: str, page: QWidget) -> None:
        self.pages.addWidget(page)
        if self.hub.mode:
            page.set_mode(self.hub.mode)

    def _build_next_page(self) -> None:
        """One page per event-loop turn, so the window stays responsive while they're built."""
        missing = self.page_widgets.missing()
        if missing:
            self.page_widgets[missing[0]]
            if len(missing) > 1:
                self._prebuild.start(0)

    def navigate(self, key: str) -> None:
        if key not in self.page_widgets:
            return
        if self.onboarding is not None and self.root.currentWidget() is self.onboarding:
            return
        self.pages.setCurrentWidget(self.page_widgets[key])
        self.nav_buttons[key].setChecked(True)

    def new_note(self) -> None:
        self.navigate("notes")
        if self.current_page() == "notes":  # not while the welcome screen is showing
            self.page_widgets["notes"].new_note()

    def current_page(self) -> str:
        w = self.pages.currentWidget()
        return next(k for k, v in self.page_widgets.items() if v is w)

    def _onboarding_done(self) -> None:
        self.root.setCurrentIndex(0)
        if self.onboarding:
            self.onboarding.deleteLater()
            self.onboarding = None
        self.ctx.first_run = False
        self.navigate("dashboard")
        self.page_widgets["dashboard"].mark_dirty()
        self.page_widgets["settings"].mark_dirty()
        self.hub.sync.sync_now()
        self.toast.show_message(f"Welcome to {branding.NAME}", "success")

    # ---- window behaviour --------------------------------------------------------------
    def show_and_raise(self) -> None:
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        theme.title_bar(int(self.winId()))

    def _tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            if self.isVisible() and not self.isMinimized() and self.isActiveWindow():
                self.hide()
            else:
                self.show_and_raise()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if (event.type() == QEvent.Type.WindowStateChange and self.isMinimized()
                and self.ctx.settings.get("minimize_to_tray") and self.tray):
            QTimer.singleShot(0, self.hide)

    def closeEvent(self, event: QCloseEvent) -> None:
        self._save_geometry()
        if not self._quitting and self.ctx.settings.get("close_to_tray") and self.tray:
            event.ignore()
            self.hide()
            if not self.ctx.settings.get("tray_hint_shown"):
                self.ctx.settings.set("tray_hint_shown", True)
                self.tray.showMessage(branding.NAME, f"{branding.NAME} is still running in the tray. Right-click the icon to quit.",
                                      app_icon(), 4000)
            return
        event.accept()
        self.quit()

    def quit(self) -> None:
        self._quitting = True
        self._save_geometry()
        if self.page_widgets.is_built("notes"):
            self.page_widgets["notes"].flush()  # the last few keystrokes
        engine = self.ctx.focus
        if engine.elapsed() > 0:
            engine.pause()
            engine.reset()  # records a partial focus session
        self.widgets.close_all()
        from obsidian.ui import music
        music.set_music_hub(None)  # stop watching Windows' media sessions
        if self.tray:
            self.tray.hide()
        QApplication.quit()

    # ---- restart & updates ------------------------------------------------------------
    def restart(self) -> None:
        try:
            updater.spawn_restart()
        except OSError as exc:
            self.toast.show_message(f"Could not restart ({exc})", "error")
            return
        self.quit()

    def check_for_update(self) -> Path | None:
        pending, rejected = updater.inspect_update(updater.current_exe())
        self._pending_update = pending
        if rejected and rejected != getattr(self, "_rejected_reason", None):
            self._rejected_reason = rejected  # tell the user once per rejected file
            self.toast.show_message(f"Update blocked: {rejected}", "error", 8000)
            if self.tray and not self.isVisible():
                self.tray.showMessage(branding.NAME, f"An update was blocked: {rejected}", app_icon(), 8000)
        self.update_chip.setVisible(pending is not None)
        if self.tray:
            self.tray_update.setVisible(pending is not None)
        if pending and not self._update_announced:
            self._update_announced = True
            self.toast.show_message(f"A new version of {branding.NAME} is ready — click “Update ready” to install", "info", 6000)
            if self.tray and not self.isVisible():
                self.tray.showMessage(branding.NAME, "A new version is ready. Right-click the tray icon → "
                                      "Install update and restart.", app_icon(), 6000)
        self.hub.update_available.emit(str(pending) if pending else "")
        return pending

    def install_pending_update(self) -> None:
        pending = self.check_for_update()
        if pending is None:
            self.toast.show_message("No update found", "info")
            return
        self.install_update(pending)

    def install_update(self, new_exe: Path) -> None:
        exe = updater.current_exe()
        if exe is None:
            self.toast.show_message("Updates can only be installed in the packaged app (OBSIDIAN.exe)", "error")
            return
        try:
            version = updater.install(exe, new_exe)
        except updater.UpdateError as exc:
            self.toast.show_message(str(exc), "error", 8000)
            return
        self.toast.show_message(f"Verified and installed version {version} — restarting…", "success")
        QTimer.singleShot(600, self.restart)

    def _restore_geometry(self) -> None:
        geo = self.ctx.settings.get("window_geometry")
        if geo:
            try:
                self.restoreGeometry(QByteArray.fromBase64(geo.encode()))
            except (TypeError, ValueError):
                pass
        # Guard against a window restored onto a disconnected monitor.
        screen = QApplication.screenAt(self.frameGeometry().center())
        if screen is None and QApplication.primaryScreen():
            avail = QApplication.primaryScreen().availableGeometry()
            self.resize(min(self.width(), avail.width()), min(self.height(), avail.height()))
            self.move(avail.center() - self.rect().center())

    def _save_geometry(self) -> None:
        self.ctx.settings.set("window_geometry", bytes(self.saveGeometry().toBase64()).decode())

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        self._geometry_timer.start(800)
        if theme.GLASS:
            self.update()  # the frosted wallpaper behind the window has to follow it

    def paintEvent(self, event) -> None:
        if not theme.GLASS:
            super().paintEvent(event)
            return
        from obsidian.ui import frost
        p = QPainter(self)
        frost.paint_glass(p, self, theme.BG, 0.58)
        p.end()

    def set_always_on_top(self, on: bool) -> None:
        visible = self.isVisible()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on)
        if visible:
            self.show()
        if self.tray and self.tray_top.isChecked() != on:
            self.tray_top.blockSignals(True)
            self.tray_top.setChecked(on)
            self.tray_top.blockSignals(False)

    # ---- hub reactions ------------------------------------------------------------------
    def _on_setting(self, key: str, value) -> None:
        if key == "always_on_top":
            self.set_always_on_top(bool(value))
        elif key == "widget_enabled":
            self.set_widget_visible(bool(value))
        elif key == "hide_emails":
            privacy.configure(self.ctx.settings)  # re-render everything that can show an email
            for page in self.page_widgets.values():
                page.mark_dirty()
            self.widgets.refresh()

    def set_widget_visible(self, on: bool) -> None:
        if on:
            self.widgets.show_all()
        else:
            self.widgets.hide_all()
        if self.tray and self.tray_widget.isChecked() != on:
            self.tray_widget.blockSignals(True)
            self.tray_widget.setChecked(on)
            self.tray_widget.blockSignals(False)

    def _open_from_widget(self) -> None:
        if not self.isVisible():
            self.navigate("dashboard")
        self.show_and_raise()

    def _on_focus_tick(self, snap: FocusSnapshot) -> None:
        active = snap.running or snap.started
        if active:
            state = "" if snap.running else " (paused)"
            self.focus_chip.setText("" if self.rail else f"  {snap.phase.label} · {mmss(snap.remaining)}{state}")
            self.focus_chip.setToolTip(f"{snap.phase.label} · {mmss(snap.remaining)}{state}")
            self.focus_chip.setIcon(icons.icon("focus", theme.ACCENT, theme.ACCENT, 18))
            self.focus_chip.setIconSize(QSize(18, 18))
        self.focus_chip.setVisible(active)
        if self.tray:
            self.tray_focus.setText("Pause focus" if snap.running else ("Resume focus" if snap.started else
                                                                       f"Start {snap.phase.label.lower()}"))
            tip = branding.NAME
            if active:
                tip += f" — {snap.phase.label} {mmss(snap.remaining)}"
            self.tray.setToolTip(tip)

    def _on_sync_status(self, state: str, text: str) -> None:
        color = {"ok": theme.TEXT_3, "syncing": theme.ACCENT, "offline": theme.WARNING, "auth": theme.DANGER,
                 "error": theme.DANGER}.get(state, theme.TEXT_3)
        short = {"auth": "Calendar needs reconnecting", "error": "Calendar sync error"}.get(state, text)
        self.sync_label.setText(f"● {short}" if short else "")
        self.sync_label.setStyleSheet(f"color: {color};")
        self.sync_label.setToolTip(text)
        self.sync_label.setVisible(bool(short) and not self.rail)

    def _notify(self, title: str, message: str) -> None:
        if self.tray and self.tray.supportsMessages():
            self.tray.showMessage(title, message, app_icon(), 6000)
        if self.isVisible():
            self.toast.show_message(f"{title} — {message}", "success", 5000)

    def _check_day(self) -> None:
        today = local_today()
        if today != self._today:
            self._today = today
            self.hub.day_changed.emit()
