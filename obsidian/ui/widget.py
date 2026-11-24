"""Compact desktop widget: clock, next event, primary objective, focus timer and daily progress."""
from __future__ import annotations

from datetime import datetime
from typing import Callable

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QMenu, QProgressBar, QToolButton, QVBoxLayout, QWidget,
)

from obsidian.context import AppContext
from obsidian.core.timeutil import format_duration, now_utc
from obsidian.services.focus import FocusSnapshot
from obsidian.ui import icons, theme
from obsidian.ui import branding
from obsidian.ui.hub import Hub
from obsidian.ui.rows import relative_day
from obsidian.ui.widgets import RoundCheck, label

WIDTH = 320
MARGIN = 24


def _mmss(seconds: float) -> str:
    s = int(round(seconds))
    return f"{s // 60:02d}:{s % 60:02d}"


class DesktopWidget(QWidget):
    def __init__(self, ctx: AppContext, hub: Hub, open_app: Callable[[], None],
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.hub = hub
        self.open_app = open_app
        self.setObjectName("desktopWidget")
        self.setWindowTitle(f"{branding.NAME} widget")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self._apply_flags(bool(ctx.settings.get("widget_on_top")))
        self.setFixedWidth(WIDTH)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 18)
        lay.setSpacing(0)

        # header
        head = QHBoxLayout()
        head.setSpacing(6)
        logo = QLabel()
        logo.setPixmap(branding.logo_pixmap(14, stroke=1.6))
        head.addWidget(logo)
        brand = QLabel(branding.NAME.upper())
        brand.setFont(theme.font(10, QFont.Weight.DemiBold, 2.5))
        brand.setStyleSheet(f"color: {theme.TEXT_2};")
        head.addWidget(brand)
        head.addStretch(1)
        self.menu_btn = self._icon_btn("settings", "Widget options")
        self.menu_btn.clicked.connect(lambda: self._show_menu(self.menu_btn.mapToGlobal(
            QPoint(0, self.menu_btn.height()))))
        head.addWidget(self.menu_btn)
        close = self._icon_btn("close", "Hide widget")
        close.clicked.connect(lambda: ctx.settings.set("widget_enabled", False))
        head.addWidget(close)
        lay.addLayout(head)
        lay.addSpacing(10)

        # clock
        trow = QHBoxLayout()
        trow.setSpacing(3)
        self.time_lbl = QLabel()
        self.time_lbl.setFont(theme.font(46, QFont.Weight.Light, -1.6))
        self.sec_lbl = QLabel()
        self.sec_lbl.setFont(theme.font(15, QFont.Weight.Light))
        self.sec_lbl.setStyleSheet(f"color: {theme.TEXT_3};")
        trow.addWidget(self.time_lbl)
        trow.addWidget(self.sec_lbl, 0, Qt.AlignmentFlag.AlignBottom)
        trow.addStretch(1)
        lay.addLayout(trow)
        self.date_lbl = label("", "muted")
        lay.addWidget(self.date_lbl)
        lay.addSpacing(14)

        # next event
        lay.addWidget(self._section("NEXT EVENT"))
        lay.addSpacing(6)
        erow = QHBoxLayout()
        erow.setSpacing(10)
        self.event_bar = QWidget()
        self.event_bar.setFixedWidth(3)
        erow.addWidget(self.event_bar)
        ecol = QVBoxLayout()
        ecol.setSpacing(1)
        self.event_title = label("", "body")
        self.event_title.setFont(theme.font(13, QFont.Weight.Medium))
        self.event_meta = label("", "faint")
        ecol.addWidget(self.event_title)
        ecol.addWidget(self.event_meta)
        erow.addLayout(ecol, 1)
        self.event_count = label("", "body")
        self.event_count.setFont(theme.font(13, QFont.Weight.DemiBold))
        erow.addWidget(self.event_count, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(erow)
        lay.addSpacing(14)

        # objective
        lay.addWidget(self._section("PRIMARY OBJECTIVE"))
        lay.addSpacing(6)
        orow = QHBoxLayout()
        orow.setSpacing(10)
        self.obj_check = RoundCheck(False, 18)
        self.obj_check.clicked.connect(self._toggle_objective)
        orow.addWidget(self.obj_check, 0, Qt.AlignmentFlag.AlignTop)
        self.obj_text = label("", "body", wrap=True)
        orow.addWidget(self.obj_text, 1)
        lay.addLayout(orow)
        lay.addSpacing(14)

        # focus
        lay.addWidget(self._section("FOCUS"))
        lay.addSpacing(4)
        frow = QHBoxLayout()
        frow.setSpacing(10)
        self.focus_time = QLabel()
        self.focus_time.setFont(theme.font(24, QFont.Weight.DemiBold, -0.5))
        frow.addWidget(self.focus_time)
        self.focus_phase = label("", "faint")
        frow.addWidget(self.focus_phase, 0, Qt.AlignmentFlag.AlignVCenter)
        frow.addStretch(1)
        self.focus_btn = self._icon_btn("play", "Start / pause focus", size=18, color=theme.TEXT)
        self.focus_btn.clicked.connect(ctx.focus.toggle)
        frow.addWidget(self.focus_btn)
        lay.addLayout(frow)
        self.focus_bar = QProgressBar()
        self.focus_bar.setRange(0, 1000)
        self.focus_bar.setTextVisible(False)
        lay.addWidget(self.focus_bar)
        lay.addSpacing(14)

        # progress
        prow = QHBoxLayout()
        prow.addWidget(self._section("TODAY"))
        prow.addStretch(1)
        self.progress_text = label("", "faint")
        prow.addWidget(self.progress_text)
        lay.addLayout(prow)
        lay.addSpacing(6)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setTextVisible(False)
        lay.addWidget(self.progress)

        # live updates
        self.clock = QTimer(self)
        self.clock.timeout.connect(self._tick)
        self.clock.start(1000)
        self._pos_timer = QTimer(self)
        self._pos_timer.setSingleShot(True)
        self._pos_timer.timeout.connect(self._save_position)
        self._next = None
        for sig in (hub.tasks_changed, hub.goals_changed, hub.focus_sessions_changed, hub.calendar_changed,
                    hub.day_changed):
            sig.connect(self.refresh)
        hub.focus.tick.connect(self.render_focus)
        hub.settings_changed.connect(self._on_setting)
        self.refresh()
        self.adjustSize()

    # ---- construction helpers ----------------------------------------------------
    def _icon_btn(self, name: str, tip: str, size: int = 14, color: str = theme.TEXT_3) -> QToolButton:
        b = QToolButton()
        b.setObjectName("iconButton")
        b.setIcon(icons.icon(name, color, theme.TEXT, size))
        b.setIconSize(QSize(size, size))
        b.setToolTip(tip)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        return b

    @staticmethod
    def _section(text: str) -> QLabel:
        lbl = label(text, "cardTitle")
        lbl.setFont(theme.font(10, QFont.Weight.DemiBold, 1.4))
        return lbl

    def _apply_flags(self, on_top: bool) -> None:
        flags = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint
        flags |= Qt.WindowType.WindowStaysOnTopHint if on_top else Qt.WindowType.WindowStaysOnBottomHint
        visible = self.isVisible()
        self.setWindowFlags(flags)
        if visible:
            self.show()

    # ---- painting & interaction ------------------------------------------------------
    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 18, 18)
        bg = QColor(theme.PANEL)
        bg.setAlpha(246)
        p.fillPath(path, bg)
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.drawPath(path)
        p.end()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.windowHandle():
            self.windowHandle().startSystemMove()  # native drag, with Windows snapping
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, _event) -> None:
        self.open_app()

    def contextMenuEvent(self, event) -> None:
        self._show_menu(event.globalPos())

    def _show_menu(self, pos: QPoint) -> None:
        menu = QMenu(self)
        open_act = QAction(f"Open {branding.NAME}", menu)
        open_act.triggered.connect(self.open_app)
        menu.addAction(open_act)
        menu.addSeparator()
        top = QAction("Keep above other windows", menu)
        top.setCheckable(True)
        top.setChecked(bool(self.ctx.settings.get("widget_on_top")))
        top.toggled.connect(lambda v: self.ctx.settings.set("widget_on_top", v))
        menu.addAction(top)
        reset = QAction("Move to top-right corner", menu)
        reset.triggered.connect(self.reset_position)
        menu.addAction(reset)
        menu.addSeparator()
        hide = QAction("Hide widget", menu)
        hide.triggered.connect(lambda: self.ctx.settings.set("widget_enabled", False))
        menu.addAction(hide)
        menu.exec(pos)

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        if self.isVisible():
            self._pos_timer.start(600)

    # ---- position ------------------------------------------------------------------
    def _default_position(self) -> QPoint:
        screen = QApplication.primaryScreen()
        if screen is None:
            return QPoint(MARGIN, MARGIN)
        avail = screen.availableGeometry()
        return QPoint(avail.right() - WIDTH - MARGIN + 1, avail.top() + MARGIN)

    def restore_position(self) -> None:
        pos = self.ctx.settings.get("widget_position")
        point = None
        if isinstance(pos, list) and len(pos) == 2 and all(isinstance(v, int) for v in pos):
            candidate = QPoint(pos[0], pos[1])
            # only restore onto a connected monitor
            if QApplication.screenAt(candidate + QPoint(WIDTH // 2, 20)) is not None:
                point = candidate
        self.move(point or self._default_position())

    def reset_position(self) -> None:
        self.move(self._default_position())
        self._save_position()

    def _save_position(self) -> None:
        self.ctx.settings.set("widget_position", [self.x(), self.y()])

    def show_widget(self) -> None:
        self.restore_position()
        self.refresh()
        self.show()

    # ---- behaviour -------------------------------------------------------------------
    def _on_setting(self, key: str, value) -> None:
        if key == "widget_on_top":
            self._apply_flags(bool(value))
        elif key.startswith("daily_"):
            self.refresh()

    def _toggle_objective(self) -> None:
        primary = self.ctx.goals.primary()
        if primary is None:
            self.obj_check.setChecked(False)
            self.open_app()
            self.hub.navigate("goals")
            return
        self.ctx.goals.set_completed(primary.id, self.obj_check.isChecked())

    def _tick(self) -> None:
        if self.isVisible():
            self._render_clock()

    def _render_clock(self) -> None:
        now = datetime.now().astimezone()
        self.time_lbl.setText(now.strftime("%H:%M"))
        self.sec_lbl.setText(now.strftime("%S"))
        self.date_lbl.setText(now.strftime("%A, %d %B").replace(" 0", " "))
        if self._next is not None and self._next.start <= now_utc():
            self._load_event()
        self._render_countdown()

    def _load_event(self) -> None:
        self._next = self.ctx.calendar.next_event()
        nxt = self._next
        if nxt:
            start, end = nxt.start.astimezone(), nxt.end.astimezone()
            self.event_title.setText(nxt.title)
            self.event_meta.setText(f"{relative_day(start.date())} · {start:%H:%M}–{end:%H:%M}")
            color = nxt.color or theme.ACCENT
        else:
            connected = self.ctx.google.is_connected() or self.ctx.icloud.is_connected()
            self.event_title.setText("Nothing scheduled" if connected else "No calendar connected")
            self.event_meta.setText("Next 30 days are clear" if connected else "Connect one in Settings")
            color = theme.PANEL_3
        self.event_bar.setStyleSheet(f"background: {color}; border-radius: 1px;")

    def _render_countdown(self) -> None:
        if self._next:
            self.event_count.setText("in " + format_duration((self._next.start - now_utc()).total_seconds()))
        else:
            self.event_count.setText("")

    def render_focus(self, snap: FocusSnapshot) -> None:
        self.focus_time.setText(_mmss(snap.remaining))
        state = "" if snap.running else (" · paused" if snap.started else "")
        self.focus_phase.setText(snap.phase.label + state)
        self.focus_btn.setIcon(icons.icon("pause" if snap.running else "play", theme.TEXT, theme.ACCENT_HI, 18))
        self.focus_bar.setValue(int(snap.progress * 1000))

    def refresh(self) -> None:
        primary = self.ctx.goals.primary()
        self.obj_check.setChecked(bool(primary and primary.completed))
        if primary:
            self.obj_text.setText(primary.title)
            self.obj_text.setStyleSheet(f"color: {theme.TEXT_3}; text-decoration: line-through;"
                                        if primary.completed else "")
        else:
            self.obj_text.setText("Set today's objective…")
            self.obj_text.setStyleSheet(f"color: {theme.TEXT_3};")
        prog = self.ctx.analytics.daily_progress()
        self.progress.setValue(int(prog["overall"] * 1000))
        summary = self.ctx.tasks.today_summary()
        self.progress_text.setText(f"{round(prog['overall'] * 100)}% · {summary['completed_today']} tasks done")
        self._load_event()
        self.render_focus(self.ctx.focus.snapshot())
        self._render_clock()
        self.adjustSize()
