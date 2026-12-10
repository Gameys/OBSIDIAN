"""Desktop widgets: resizable, customisable cards — as many as you like.

Each widget has its own config (sections + order, position, width, on-top) saved in the
"desktop_widgets" setting. Contents scale with the widget's width; drag an edge or corner to resize.
"""
from __future__ import annotations

import random
import uuid
from datetime import datetime, timedelta
from typing import Callable

from PySide6.QtCore import QObject, QPoint, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMenu,
    QProgressBar, QSpinBox, QToolButton, QVBoxLayout, QWidget,
)

from obsidian.core.timeutil import clock_text, format_duration, format_hours, local_today, now_utc
from obsidian.services import pep_talk
from obsidian.services.focus import FocusSnapshot
from obsidian.ui import branding, icons, theme
from obsidian.ui import privacy
from obsidian.ui.music import ElidedLabel, cover_pixmap, music_hub, time_text
from obsidian.ui.hub import Hub
from obsidian.ui.rows import relative_day
from obsidian.ui.widgets import Dot, RoundCheck, button, clear_layout, label

SECTIONS: list[tuple[str, str]] = [
    ("clock", "Clock & date"),
    ("next_event", "Next event"),
    ("upcoming", "Upcoming events"),
    ("objective", "Primary objective"),
    ("tasks", "Today's tasks"),
    ("focus", "Focus timer"),
    ("progress", "Today's progress"),
    ("stats", "Focus stats"),
    ("pep", "Pep talk"),
    ("music", "Music (Apple Music)"),
]
SECTION_NAMES = dict(SECTIONS)
DEFAULT_SECTIONS = ["clock", "next_event", "objective", "focus", "progress"]
BASE_WIDTH = 320
MIN_WIDTH, MAX_WIDTH = 220, 900
EDGE = 8          # px band along the border that resizes instead of moving
MARGIN = 24


def _mmss(seconds: float) -> str:
    return clock_text(seconds)


def new_config(**overrides) -> dict:
    cfg = {"id": uuid.uuid4().hex[:8], "sections": list(DEFAULT_SECTIONS), "x": None, "y": None,
           "w": BASE_WIDTH, "on_top": False, "locked": False}
    cfg.update(overrides)
    return clean_config(cfg)


def clean_config(raw: object) -> dict:
    """Validate a stored widget config (never trust settings blindly)."""
    c = raw if isinstance(raw, dict) else {}
    sections = [s for s in c.get("sections", []) if s in SECTION_NAMES] if isinstance(c.get("sections"), list) else []
    sections = list(dict.fromkeys(sections)) or list(DEFAULT_SECTIONS)
    w = c.get("w")
    w = int(w) if isinstance(w, (int, float)) and not isinstance(w, bool) else BASE_WIDTH
    pos = [c.get("x"), c.get("y")]
    x, y = (int(pos[0]), int(pos[1])) if all(isinstance(v, int) and not isinstance(v, bool) for v in pos) else (None, None)
    cid = c.get("id") if isinstance(c.get("id"), str) and c.get("id") else uuid.uuid4().hex[:8]
    return {"id": cid[:16], "sections": sections, "x": x, "y": y,
            "w": max(MIN_WIDTH, min(MAX_WIDTH, w)), "on_top": bool(c.get("on_top", False)),
            "locked": bool(c.get("locked", False))}


# ======================================================================== sections
class Section(QWidget):
    """One block of a widget. ``refresh`` reloads data; ``tick`` runs every second."""

    def __init__(self, card: "DesktopWidget", scale: float) -> None:
        super().__init__()
        self.card = card
        self.ctx = card.ctx
        self.s = scale
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(max(3, int(5 * scale)))

    def px(self, size: float) -> int:
        return max(8, int(round(size * self.s)))

    def heading(self, text: str) -> QLabel:
        # Not the "cardTitle" style: its fixed font size would stop the heading from scaling.
        lbl = QLabel(text)
        lbl.setFont(theme.font(self.px(10), QFont.Weight.DemiBold, 1.4 * self.s))
        lbl.setStyleSheet(f"color: {theme.TEXT_2};")
        return lbl

    def text(self, value: str = "", px: float = 13, weight=QFont.Weight.Normal, color: str | None = None,
             wrap: bool = True) -> QLabel:
        lbl = QLabel(value)
        lbl.setWordWrap(wrap)
        lbl.setFont(theme.font(self.px(px), weight))
        if color:
            lbl.setStyleSheet(f"color: {color};")
        return lbl

    def refresh(self) -> None:
        pass

    def tick(self) -> None:
        pass


class ClockSection(Section):
    def __init__(self, card, scale):
        super().__init__(card, scale)
        row = QHBoxLayout()
        row.setSpacing(3)
        self.time = self.text("", 46, QFont.Weight.Light, wrap=False)
        self.time.setFont(theme.font(self.px(46), QFont.Weight.Light, -1.6 * scale))
        self.sec = self.text("", 15, QFont.Weight.Light, theme.TEXT_3, wrap=False)
        row.addWidget(self.time)
        row.addWidget(self.sec, 0, Qt.AlignmentFlag.AlignBottom)
        row.addStretch(1)
        self.lay.addLayout(row)
        self.date = self.text("", 12, color=theme.TEXT_2)
        self.lay.addWidget(self.date)
        self.tick()

    def tick(self):
        now = datetime.now().astimezone()
        self.time.setText(now.strftime("%H:%M"))
        self.sec.setText(now.strftime("%S"))
        self.date.setText(now.strftime("%A, %d %B").replace(" 0", " "))


class NextEventSection(Section):
    def __init__(self, card, scale):
        super().__init__(card, scale)
        self.lay.addWidget(self.heading("NEXT EVENT"))
        row = QHBoxLayout()
        row.setSpacing(self.px(10))
        self.bar = QWidget()
        self.bar.setFixedWidth(3)
        row.addWidget(self.bar)
        col = QVBoxLayout()
        col.setSpacing(1)
        self.title = self.text("", 13, QFont.Weight.Medium)
        self.meta = self.text("", 11, color=theme.TEXT_3)
        col.addWidget(self.title)
        col.addWidget(self.meta)
        row.addLayout(col, 1)
        self.count = self.text("", 13, QFont.Weight.DemiBold, wrap=False)
        row.addWidget(self.count, 0, Qt.AlignmentFlag.AlignTop)
        self.lay.addLayout(row)
        self.event = None
        self.refresh()

    def refresh(self):
        self.event = self.ctx.calendar.next_event()
        e = self.event
        if e:
            start, end = e.start.astimezone(), e.end.astimezone()
            self.title.setText(privacy.mask(e.title))
            self.meta.setText(f"{relative_day(start.date())} · {start:%H:%M}–{end:%H:%M}")
            color = e.color or theme.ACCENT
        else:
            connected = self.ctx.google.is_connected() or self.ctx.icloud.is_connected()
            self.title.setText("Nothing scheduled" if connected else "No calendar connected")
            self.meta.setText("Next 30 days are clear" if connected else "Connect one in Settings")
            color = theme.PANEL_3
        self.bar.setStyleSheet(f"background: {color}; border-radius: 1px;")
        self.tick()

    def tick(self):
        if self.event and self.event.start <= now_utc():
            self.refresh()
            return
        self.count.setText("in " + format_duration((self.event.start - now_utc()).total_seconds()) if self.event else "")


class UpcomingSection(Section):
    LIMIT = 4

    def __init__(self, card, scale):
        super().__init__(card, scale)
        self.lay.addWidget(self.heading("UPCOMING"))
        self.rows = QVBoxLayout()
        self.rows.setSpacing(self.px(4))
        self.lay.addLayout(self.rows)
        self.refresh()

    def refresh(self):
        clear_layout(self.rows)
        events = [e for e in self.ctx.calendar.upcoming(days=3, limit=self.LIMIT + 2) if not e.all_day]
        if not events:
            self.rows.addWidget(self.text("Nothing in the next 3 days", 12, color=theme.TEXT_3))
            return
        today = local_today()
        for e in events[:self.LIMIT]:
            start = e.start.astimezone()
            when = start.strftime("%H:%M") if start.date() == today else f"{relative_day(start.date())[:3]} {start:%H:%M}"
            row = QHBoxLayout()
            row.setSpacing(self.px(8))
            row.addWidget(Dot(e.color or theme.ACCENT, self.px(7)), 0, Qt.AlignmentFlag.AlignVCenter)
            t = self.text(when, 12, QFont.Weight.Medium, theme.TEXT_2, wrap=False)
            t.setMinimumWidth(self.px(44))
            row.addWidget(t)
            row.addWidget(self.text(privacy.mask(e.title), 12), 1)
            self.rows.addLayout(row)


class ObjectiveSection(Section):
    def __init__(self, card, scale):
        super().__init__(card, scale)
        self.lay.addWidget(self.heading("PRIMARY OBJECTIVE"))
        row = QHBoxLayout()
        row.setSpacing(self.px(10))
        self.check = RoundCheck(False, self.px(18))
        self.check.clicked.connect(self._toggle)
        row.addWidget(self.check, 0, Qt.AlignmentFlag.AlignTop)
        self.label = self.text("", 13)
        row.addWidget(self.label, 1)
        self.lay.addLayout(row)
        self.refresh()

    def _toggle(self):
        primary = self.ctx.goals.primary()
        if primary is None:
            self.check.setChecked(False)
            self.card.manager.open_app("goals")
            return
        self.ctx.goals.set_completed(primary.id, self.check.isChecked())

    def refresh(self):
        primary = self.ctx.goals.primary()
        self.check.setChecked(bool(primary and primary.completed))
        if primary:
            self.label.setText(primary.title)
            self.label.setStyleSheet(f"color: {theme.TEXT_3}; text-decoration: line-through;" if primary.completed else "")
        else:
            self.label.setText("Set today's objective…")
            self.label.setStyleSheet(f"color: {theme.TEXT_3};")


class TasksSection(Section):
    LIMIT = 4

    def __init__(self, card, scale):
        super().__init__(card, scale)
        self.lay.addWidget(self.heading("TODAY'S TASKS"))
        self.rows = QVBoxLayout()
        self.rows.setSpacing(self.px(5))
        self.lay.addLayout(self.rows)
        self.refresh()

    def refresh(self):
        clear_layout(self.rows)
        today = local_today()
        open_tasks = self.ctx.tasks.outstanding()
        due = [t for t in open_tasks if t.due_date and t.due_date <= today]
        rest = [t for t in open_tasks if t not in due]
        tasks = due + rest
        if not tasks:
            self.rows.addWidget(self.text("All clear — nothing outstanding", 12, color=theme.TEXT_3))
            return
        for t in tasks[:self.LIMIT]:
            row = QHBoxLayout()
            row.setSpacing(self.px(8))
            check = RoundCheck(False, self.px(16))
            check.clicked.connect(lambda _=False, tid=t.id: self.ctx.tasks.set_completed(tid, True))
            row.addWidget(check, 0, Qt.AlignmentFlag.AlignTop)
            color = theme.DANGER if t.is_overdue(today) else None
            row.addWidget(self.text(privacy.mask(t.title), 12, color=color), 1)
            self.rows.addLayout(row)
        if len(tasks) > self.LIMIT:
            self.rows.addWidget(self.text(f"+{len(tasks) - self.LIMIT} more", 11, color=theme.TEXT_3))


class FocusSection(Section):
    def __init__(self, card, scale):
        super().__init__(card, scale)
        self.lay.addWidget(self.heading("FOCUS"))
        row = QHBoxLayout()
        row.setSpacing(self.px(10))
        self.time = self.text("", 24, QFont.Weight.DemiBold, wrap=False)
        row.addWidget(self.time)
        self.phase = self.text("", 11, color=theme.TEXT_3, wrap=False)
        row.addWidget(self.phase, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch(1)
        self.btn = QToolButton()
        self.btn.setObjectName("iconButton")
        self.btn.setIconSize(QSize(self.px(18), self.px(18)))
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setToolTip("Start / pause focus")
        self.btn.clicked.connect(self.ctx.focus.toggle)
        row.addWidget(self.btn)
        self.lay.addLayout(row)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.lay.addWidget(self.bar)
        self.render(self.ctx.focus.snapshot())

    def render(self, snap: FocusSnapshot):
        self.time.setText(_mmss(snap.remaining))
        state = "" if snap.running else (" · paused" if snap.started else "")
        current = self.ctx.labels.current if self.ctx.labels and snap.phase.value == "focus" else None
        self.phase.setText(snap.phase.label + (f" · {current.name}" if current else "") + state)
        self.phase.setStyleSheet(f"color: {current.color if current else theme.TEXT_3};")
        self.btn.setIcon(icons.icon("pause" if snap.running else "play", theme.TEXT, theme.ACCENT_HI, self.px(18)))
        self.bar.setValue(int(snap.progress * 1000))

    def refresh(self):
        self.render(self.ctx.focus.snapshot())


class ProgressSection(Section):
    def __init__(self, card, scale):
        super().__init__(card, scale)
        head = QHBoxLayout()
        head.addWidget(self.heading("TODAY"))
        head.addStretch(1)
        self.summary = self.text("", 11, color=theme.TEXT_3, wrap=False)
        head.addWidget(self.summary)
        self.lay.addLayout(head)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.lay.addWidget(self.bar)
        self.refresh()

    def refresh(self):
        prog = self.ctx.analytics.daily_progress()
        done = self.ctx.tasks.today_summary()["completed_today"]
        self.bar.setValue(int(prog["overall"] * 1000))
        self.summary.setText(f"{round(prog['overall'] * 100)}% · {done} task{'s' if done != 1 else ''} done")


class StatsSection(Section):
    def __init__(self, card, scale):
        super().__init__(card, scale)
        self.lay.addWidget(self.heading("FOCUS STATS"))
        row = QHBoxLayout()
        row.setSpacing(self.px(14))
        self.cells = []
        for _ in range(3):
            col = QVBoxLayout()
            col.setSpacing(0)
            v = self.text("", 17, QFont.Weight.DemiBold, wrap=False)
            c = self.text("", 10, color=theme.TEXT_3, wrap=False)
            col.addWidget(v)
            col.addWidget(c)
            row.addLayout(col)
            self.cells.append((v, c))
        row.addStretch(1)
        self.lay.addLayout(row)
        self.refresh()

    def refresh(self):
        a = self.ctx.analytics
        today = local_today()
        stats = a.focus_stats(today)
        values = [(format_hours(a.focus_minutes_on(today)), "today"),
                  (format_hours(a.focus_minutes_this_week(today)), "this week"),
                  (f"{stats.focus_day_streak}d", "streak")]
        for (v, c), (value, caption) in zip(self.cells, values):
            v.setText(value)
            c.setText(caption)


class PepSection(Section):
    def __init__(self, card, scale):
        super().__init__(card, scale)
        self.label = self.text("", 13, QFont.Weight.Medium)
        self.label.setStyleSheet(f"color: {theme.SILVER};")
        self.lay.addWidget(self.label)
        self.mood, self.raw = "", ""
        self.rng = random.Random()
        self.rotated_at = datetime.min
        self.refresh()

    def refresh(self):
        from obsidian.ui.pep_talk_banner import focus_state
        s = focus_state(self.ctx)
        mood = pep_talk.mood(s)
        stale = datetime.now() - self.rotated_at > timedelta(minutes=self.rng.randint(40, 90))
        if mood != self.mood or not self.raw or stale:
            self.raw = pep_talk.pick(mood, self.rng, avoid=self.raw)
            self.mood = mood
            self.rotated_at = datetime.now()
        self.label.setText("“" + pep_talk.fill(self.raw, s) + "”")


class MusicSection(Section):
    """Now playing in Apple Music (or any app using Windows media controls), with controls."""

    def __init__(self, card, scale):
        super().__init__(card, scale)
        self.hub = music_hub()
        head = QHBoxLayout()
        head.addWidget(self.heading("MUSIC"))
        head.addStretch(1)
        self.source = self.text("", 10, color=theme.TEXT_3, wrap=False)
        head.addWidget(self.source)
        self.lay.addLayout(head)

        row = QHBoxLayout()
        row.setSpacing(self.px(12))
        self.art_size = self.px(58)
        self.art = QLabel()
        self.art.setFixedSize(self.art_size, self.art_size)
        row.addWidget(self.art, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(self.px(1))
        self.title = ElidedLabel()
        self.title.setFont(theme.font(self.px(14), QFont.Weight.DemiBold))
        col.addWidget(self.title)
        self.sub = ElidedLabel()
        self.sub.setFont(theme.font(self.px(11)))
        self.sub.setStyleSheet(f"color: {theme.TEXT_2};")
        col.addWidget(self.sub)
        controls = QHBoxLayout()
        controls.setSpacing(self.px(4))
        self.prev_btn = self._btn("prev", "Previous", 15, lambda: self.hub.command("prev"))
        self.play_btn = self._btn("play", "Play / pause", 19, self._toggle)
        self.next_btn = self._btn("next", "Next", 15, lambda: self.hub.command("next"))
        for b in (self.prev_btn, self.play_btn, self.next_btn):
            controls.addWidget(b)
        self.open_btn = QToolButton()
        self.open_btn.setObjectName("iconButton")
        self.open_btn.setText("Open Apple Music")
        self.open_btn.setFont(theme.font(self.px(11), QFont.Weight.Medium))
        self.open_btn.setStyleSheet(f"color: {theme.ACCENT_HI};")
        self.open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_btn.clicked.connect(self.hub.open_player)
        controls.addWidget(self.open_btn)
        controls.addStretch(1)
        col.addSpacing(self.px(2))
        col.addLayout(controls)
        row.addLayout(col, 1)
        self.lay.addLayout(row)

        times = QHBoxLayout()
        times.setSpacing(self.px(8))
        self.pos = self.text("", 10, color=theme.TEXT_3, wrap=False)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.dur = self.text("", 10, color=theme.TEXT_3, wrap=False)
        times.addWidget(self.pos)
        times.addWidget(self.bar, 1)
        times.addWidget(self.dur)
        self.times = QWidget()
        self.times.setLayout(times)
        times.setContentsMargins(0, 0, 0, 0)
        self.lay.addWidget(self.times)

        self._art_data = object()
        self._play_icon = None
        self.hub.changed.connect(self.render)
        self.hub.attach(self)
        self.render(self.hub.state)

    def _btn(self, name: str, tip: str, size: float, slot) -> QToolButton:
        b = QToolButton()
        b.setObjectName("iconButton")
        b.setIcon(icons.icon(name, theme.TEXT, theme.ACCENT_HI, self.px(size)))
        b.setIconSize(QSize(self.px(size), self.px(size)))
        b.setToolTip(tip)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(slot)
        return b

    def _toggle(self) -> None:
        self.hub.command("toggle")

    def render(self, np_) -> None:
        active = np_.active
        if not self.hub.available:
            title, sub = "Music unavailable", "Needs Windows 10 or later"
        elif active:
            title = np_.title or "Unknown title"
            sub = " — ".join(x for x in (np_.artist, np_.album) if x)
        else:
            title, sub = "Nothing playing", "Play something in Apple Music"
        self.title.set_full_text(privacy.mask(title))
        self.sub.set_full_text(sub)
        self.title.setStyleSheet(f"color: {theme.TEXT if active else theme.TEXT_2};")
        self.source.setText(np_.app_name if active else "")
        for b, ok in ((self.prev_btn, np_.can_prev), (self.next_btn, np_.can_next), (self.play_btn, np_.can_toggle)):
            b.setVisible(active)
            b.setEnabled(bool(ok))
        self.open_btn.setVisible(not active and self.hub.available)
        if self._play_icon != np_.playing:
            self._play_icon = np_.playing
            name = "pause" if np_.playing else "play"
            self.play_btn.setIcon(icons.icon(name, theme.TEXT, theme.ACCENT_HI, self.px(19)))
        if self._art_data is not np_.art:
            self._art_data = np_.art
            self.art.setPixmap(cover_pixmap(self.hub.art_image(), self.art_size, self.px(8)))
        show_times = active and np_.duration > 0
        if self.times.isVisibleTo(self) != show_times or getattr(self, "_was_active", None) != active:
            self._was_active = active
            self.times.setVisible(show_times)
            QTimer.singleShot(0, self.card.fit_height)
        self.tick()

    def tick(self) -> None:
        np_ = self.hub.state
        if not (np_.active and np_.duration > 0):
            return
        pos = np_.position_now()
        self.pos.setText(time_text(pos))
        self.dur.setText(time_text(np_.duration))
        self.bar.setValue(int(1000 * pos / np_.duration))


SECTION_CLASSES: dict[str, type[Section]] = {
    "clock": ClockSection, "next_event": NextEventSection, "upcoming": UpcomingSection,
    "objective": ObjectiveSection, "tasks": TasksSection, "focus": FocusSection,
    "progress": ProgressSection, "stats": StatsSection, "pep": PepSection, "music": MusicSection,
}


# ======================================================================== one widget
class DesktopWidget(QWidget):
    def __init__(self, manager: "WidgetManager", config: dict) -> None:
        super().__init__()
        self.manager = manager
        self.ctx = manager.ctx
        self.hub = manager.hub
        self.config = clean_config(config)
        self.sections: dict[str, Section] = {}
        self.scale = 1.0
        self.setObjectName("desktopWidget")
        self.setWindowTitle(f"{branding.NAME} widget")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)
        self.setMinimumWidth(MIN_WIDTH)
        self.setMaximumWidth(MAX_WIDTH)
        self._apply_flags(self.config["on_top"])

        self.outer = QVBoxLayout(self)
        self.outer.setSpacing(0)
        # header
        head = QHBoxLayout()
        head.setSpacing(6)
        self.logo = QLabel()
        head.addWidget(self.logo)
        self.brand = QLabel(branding.NAME.upper())
        self.brand.setStyleSheet(f"color: {theme.TEXT_2};")
        head.addWidget(self.brand)
        head.addStretch(1)
        self.lock_btn = self._icon_btn("lock", "Locked in place — click to unlock")
        self.lock_btn.clicked.connect(lambda: self.set_locked(False))
        head.addWidget(self.lock_btn)
        self.menu_btn = self._icon_btn("settings", "Customise this widget")
        self.menu_btn.clicked.connect(self.customise)
        head.addWidget(self.menu_btn)
        self.close_btn = self._icon_btn("close", "Close this widget")
        self.close_btn.clicked.connect(lambda: self.manager.close_widget(self))
        head.addWidget(self.close_btn)
        self.outer.addLayout(head)
        self.body = QVBoxLayout()
        self.outer.addLayout(self.body)
        self.outer.addStretch(1)

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.timeout.connect(self._store_geometry)
        self._rescale_timer = QTimer(self)
        self._rescale_timer.setSingleShot(True)
        self._rescale_timer.timeout.connect(self._rescale)
        self.resize(self.config["w"], 200)
        if theme.GLASS:
            from obsidian.ui import frost
            frost.source().changed.connect(self.update)
        self.lock_btn.setVisible(self.config["locked"])
        self.rebuild()

    # ---- construction ----------------------------------------------------------
    def _icon_btn(self, name: str, tip: str) -> QToolButton:
        b = QToolButton()
        b.setObjectName("iconButton")
        b.setIcon(icons.icon(name, theme.TEXT_3, theme.TEXT, 14))
        b.setIconSize(QSize(14, 14))
        b.setToolTip(tip)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        return b

    def _apply_flags(self, on_top: bool) -> None:
        flags = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint
        flags |= Qt.WindowType.WindowStaysOnTopHint if on_top else Qt.WindowType.WindowStaysOnBottomHint
        visible = self.isVisible()
        self.setWindowFlags(flags)
        if visible:
            self.show()

    def rebuild(self) -> None:
        """(Re)create the sections at the current scale."""
        self.scale = max(0.7, min(2.6, self.width() / BASE_WIDTH))
        s = self.scale
        m = max(12, int(18 * s))
        self.outer.setContentsMargins(m, int(14 * s), m, int(16 * s))
        self.logo.setPixmap(branding.logo_pixmap(max(12, int(14 * s)), stroke=1.6))
        self.brand.setFont(theme.font(max(8, int(10 * s)), QFont.Weight.DemiBold, 2.5))
        clear_layout(self.body)
        self.sections = {}
        self.body.setSpacing(max(8, int(14 * s)))
        self.body.addSpacing(max(4, int(6 * s)))
        for key in self.config["sections"]:
            section = SECTION_CLASSES[key](self, s)
            self.sections[key] = section
            self.body.addWidget(section)
        self.fit_height()

    def fit_height(self) -> None:
        lay = self.layout()
        lay.activate()
        # Wrapped text needs its height measured at the real width, not the generic size hint.
        h = lay.totalHeightForWidth(self.width()) if lay.hasHeightForWidth() else -1
        if h <= 0:
            h = max(self.minimumSizeHint().height(), self.sizeHint().height())
        if abs(self.height() - h) > 1:
            self.resize(self.width(), h)

    # ---- live data ------------------------------------------------------------
    def refresh(self) -> None:
        for s in self.sections.values():
            s.refresh()
        self.fit_height()

    def tick(self) -> None:
        for s in self.sections.values():
            s.tick()

    def render_focus(self, snap: FocusSnapshot) -> None:
        focus = self.sections.get("focus")
        if isinstance(focus, FocusSection):
            focus.render(snap)

    # ---- painting & interaction --------------------------------------------------
    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        radius = 18 * min(1.6, self.scale)
        path.addRoundedRect(rect, radius, radius)
        if theme.GLASS:  # frosted: blurred wallpaper under a light wash, with a soft glass edge
            from obsidian.ui import frost
            p.save()
            p.setClipPath(path)
            frost.paint_glass(p, self, theme.PANEL, 0.42)
            p.restore()
            p.setPen(QPen(theme.qcolor(theme.TEXT, 34), 1))
        else:
            bg = QColor(theme.PANEL)
            bg.setAlpha(246)
            p.fillPath(path, bg)
            p.setPen(QPen(QColor(theme.BORDER), 1))
        p.drawPath(path)
        if not self.config["locked"]:  # subtle resize grip, bottom-right
            p.setPen(QPen(QColor(theme.TEXT_3), 1.2))
            w, h = self.width(), self.height()
            for i in (4, 8):
                p.drawLine(QPoint(w - 6 - i, h - 6), QPoint(w - 6, h - 6 - i))
        p.end()

    def _edges(self, pos: QPoint) -> Qt.Edge:
        edges = Qt.Edge(0)
        if pos.x() <= EDGE:
            edges |= Qt.Edge.LeftEdge
        elif pos.x() >= self.width() - EDGE:
            edges |= Qt.Edge.RightEdge
        if pos.y() >= self.height() - EDGE:
            edges |= Qt.Edge.BottomEdge
        elif pos.y() <= EDGE:
            edges |= Qt.Edge.TopEdge
        if pos.x() >= self.width() - 18 and pos.y() >= self.height() - 18:
            edges = Qt.Edge.RightEdge | Qt.Edge.BottomEdge  # the grip corner
        return edges

    def mouseMoveEvent(self, event) -> None:
        if self.config["locked"]:
            self.unsetCursor()
            super().mouseMoveEvent(event)
            return
        e = self._edges(event.position().toPoint())
        corner_a = (Qt.Edge.LeftEdge | Qt.Edge.TopEdge, Qt.Edge.RightEdge | Qt.Edge.BottomEdge)
        corner_b = (Qt.Edge.RightEdge | Qt.Edge.TopEdge, Qt.Edge.LeftEdge | Qt.Edge.BottomEdge)
        if e in corner_a:
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif e in corner_b:
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif e & (Qt.Edge.LeftEdge | Qt.Edge.RightEdge):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif e & (Qt.Edge.TopEdge | Qt.Edge.BottomEdge):
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        else:
            self.unsetCursor()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event) -> None:
        if self.config["locked"]:
            event.accept()  # locked: no moving or resizing (buttons inside still work)
            return
        if event.button() == Qt.MouseButton.LeftButton and self.windowHandle():
            edges = self._edges(event.position().toPoint())
            if edges:
                self.windowHandle().startSystemResize(edges)  # native resize (snap-aware)
            else:
                self.windowHandle().startSystemMove()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, _event) -> None:
        self.manager.open_app()

    def contextMenuEvent(self, event) -> None:
        self.context_menu().exec(event.globalPos())

    def context_menu(self) -> QMenu:
        menu = QMenu(self)
        for text, fn in ((f"Open {branding.NAME}", self.manager.open_app), ("Customise…", self.customise)):
            act = QAction(text, menu)
            act.triggered.connect(lambda _=False, f=fn: f())
            menu.addAction(act)
        menu.addSeparator()
        lock = QAction("Lock position && size", menu)
        lock.setCheckable(True)
        lock.setChecked(self.config["locked"])
        lock.toggled.connect(self.set_locked)
        menu.addAction(lock)
        top = QAction("Keep above other windows", menu)
        top.setCheckable(True)
        top.setChecked(self.config["on_top"])
        top.toggled.connect(self.set_on_top)
        menu.addAction(top)
        for text, fn in (("Reset size", self.reset_size), ("Move to top-right corner", self.reset_position)):
            act = QAction(text, menu)
            act.triggered.connect(lambda _=False, f=fn: f())
            act.setEnabled(not self.config["locked"])
            menu.addAction(act)
        menu.addSeparator()
        for text, fn in (("New widget", lambda: self.manager.add()),
                         ("New music widget", lambda: self.manager.add_music()),
                         ("Duplicate this widget", lambda: self.manager.duplicate(self))):
            act = QAction(text, menu)
            act.triggered.connect(lambda _=False, f=fn: f())
            menu.addAction(act)
        last = len(self.manager.widgets) == 1
        remove = QAction("Hide widgets" if last else "Remove this widget", menu)
        remove.triggered.connect(lambda: self.manager.close_widget(self))
        menu.addAction(remove)
        return menu

    # ---- geometry ------------------------------------------------------------------
    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if abs(self.width() / BASE_WIDTH - self.scale) > 0.03:
            self._rescale_timer.start(120)
        if self.isVisible():
            self._save_timer.start(600)

    def _rescale(self) -> None:
        self.rebuild()

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        if self.isVisible():
            self._save_timer.start(600)
        if theme.GLASS:
            self.update()  # keep the frosted wallpaper lined up with the desktop

    def _store_geometry(self) -> None:
        self.config.update(x=self.x(), y=self.y(), w=self.width())
        self.manager.save()

    def default_position(self, index: int = 0) -> QPoint:
        screen = QApplication.primaryScreen()
        if screen is None:
            return QPoint(MARGIN, MARGIN)
        avail = screen.availableGeometry()
        offset = 36 * index
        return QPoint(avail.right() - self.width() - MARGIN + 1 - offset, avail.top() + MARGIN + offset)

    def restore_position(self) -> None:
        x, y = self.config["x"], self.config["y"]
        point = None
        if x is not None and y is not None:
            candidate = QPoint(x, y)
            if QApplication.screenAt(candidate + QPoint(min(self.width(), 200) // 2, 20)) is not None:
                point = candidate
        self.move(point or self.default_position(self.manager.index_of(self)))

    def reset_position(self) -> None:
        self.move(self.default_position(self.manager.index_of(self)))
        self._store_geometry()

    def reset_size(self) -> None:
        self.resize(BASE_WIDTH, self.height())
        self.rebuild()
        self._store_geometry()

    def set_locked(self, locked: bool) -> None:
        if self.isVisible():
            self.config.update(x=self.x(), y=self.y(), w=self.width())
        self.config["locked"] = bool(locked)
        self.lock_btn.setVisible(bool(locked))
        self.unsetCursor()
        self.update()
        self.manager.save()

    def set_on_top(self, on: bool) -> None:
        self.config["on_top"] = bool(on)
        self._apply_flags(bool(on))
        self.manager.save()

    def show_widget(self) -> None:
        self.restore_position()
        self.refresh()
        self.show()

    # ---- customise -----------------------------------------------------------------
    def customise(self) -> None:
        dialog = CustomiseDialog(self.config, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.apply_config(dialog.result_config())

    def apply_config(self, cfg: dict) -> None:
        cfg = clean_config({**self.config, **cfg})
        on_top_changed = cfg["on_top"] != self.config["on_top"]
        self.config = cfg
        if on_top_changed:
            self._apply_flags(cfg["on_top"])
        self.lock_btn.setVisible(cfg["locked"])
        self.resize(cfg["w"], self.height())
        self.rebuild()
        self.manager.save()


class CustomiseDialog(QDialog):
    """Pick and order the sections (drag to reorder), size and layer of one widget."""

    def __init__(self, config: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = dict(config)
        self.setWindowTitle("Customise widget")
        self.setMinimumWidth(380)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 20)
        lay.setSpacing(10)
        lay.addWidget(label("Customise widget", "sectionLabel"))
        lay.addWidget(label("Tick what this widget shows. Drag to change the order.", "muted", wrap=True))
        self.list = QListWidget()
        self.list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.list.setDefaultDropAction(Qt.DropAction.MoveAction)
        ordered = list(config["sections"]) + [k for k, _ in SECTIONS if k not in config["sections"]]
        for key in ordered:
            item = QListWidgetItem(SECTION_NAMES[key])
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsDragEnabled)
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsDropEnabled)
            item.setCheckState(Qt.CheckState.Checked if key in config["sections"] else Qt.CheckState.Unchecked)
            self.list.addItem(item)
        self.list.setMinimumHeight(26 * len(SECTIONS) + 12)
        lay.addWidget(self.list)
        row = QHBoxLayout()
        row.addWidget(label("Width", "body"))
        row.addStretch(1)
        self.width_spin = QSpinBox()
        self.width_spin.setRange(MIN_WIDTH, MAX_WIDTH)
        self.width_spin.setSingleStep(20)
        self.width_spin.setSuffix(" px")
        self.width_spin.setValue(config["w"])
        self.width_spin.setFixedWidth(110)
        row.addWidget(self.width_spin)
        lay.addLayout(row)
        self.on_top = QCheckBox("Keep above other windows")
        self.on_top.setChecked(config["on_top"])
        lay.addWidget(self.on_top)
        self.locked = QCheckBox("Lock position and size")
        self.locked.setChecked(config.get("locked", False))
        lay.addWidget(self.locked)
        self.error = label("", "errorText")
        self.error.hide()
        lay.addWidget(self.error)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = button("Cancel", "ghost")
        cancel.clicked.connect(self.reject)
        save = button("Save", "primary")
        save.clicked.connect(self._save)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        lay.addLayout(buttons)

    def showEvent(self, e) -> None:
        super().showEvent(e)
        theme.title_bar(int(self.winId()))

    def selected_sections(self) -> list[str]:
        out = []
        for i in range(self.list.count()):
            item = self.list.item(i)
            if item.checkState() == Qt.CheckState.Checked:
                out.append(item.data(Qt.ItemDataRole.UserRole))
        return out

    def result_config(self) -> dict:
        return {"sections": self.selected_sections(), "w": self.width_spin.value(),
                "on_top": self.on_top.isChecked(), "locked": self.locked.isChecked()}

    def _save(self) -> None:
        if not self.selected_sections():
            self.error.setText("Pick at least one thing to show.")
            self.error.show()
            return
        self.accept()


# ======================================================================== manager
class WidgetManager(QObject):
    """Creates, shows, persists and removes desktop widgets."""

    def __init__(self, ctx, hub: Hub, open_app: Callable[..., None], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.hub = hub
        self._open_app = open_app
        self.widgets: list[DesktopWidget] = [DesktopWidget(self, c) for c in self._load()]
        self.clock = QTimer(self)
        self.clock.timeout.connect(self._tick)
        self.clock.start(1000)
        for sig in (hub.tasks_changed, hub.goals_changed, hub.focus_sessions_changed, hub.calendar_changed,
                    hub.day_changed):
            sig.connect(self.refresh)
        hub.focus.tick.connect(self._render_focus)
        hub.settings_changed.connect(self._on_setting)
        hub.labels_changed.connect(self.refresh)

    # ---- persistence -------------------------------------------------------------
    def _load(self) -> list[dict]:
        raw = self.ctx.settings.get("desktop_widgets")
        if isinstance(raw, list) and raw:
            return [clean_config(c) for c in raw][:12]
        # first run of multi-widget version: carry over the single widget's settings
        pos = self.ctx.settings.get("widget_position")
        x, y = (pos if isinstance(pos, list) and len(pos) == 2 else (None, None))
        return [new_config(x=x, y=y, on_top=bool(self.ctx.settings.get("widget_on_top")))]

    def save(self) -> None:
        self.ctx.settings.set("desktop_widgets", [dict(w.config) for w in self.widgets])

    # ---- queries -------------------------------------------------------------------
    @property
    def enabled(self) -> bool:
        return bool(self.ctx.settings.get("widget_enabled"))

    def index_of(self, w: DesktopWidget) -> int:
        return self.widgets.index(w) if w in self.widgets else len(self.widgets)

    @property
    def first(self) -> DesktopWidget:
        return self.widgets[0]

    def any_visible(self) -> bool:
        return any(w.isVisible() for w in self.widgets)

    # ---- actions -----------------------------------------------------------------
    def open_app(self, page: str | None = None) -> None:
        self._open_app()
        if page:
            self.hub.navigate(page)

    def show_all(self) -> None:
        for w in self.widgets:
            w.show_widget()

    def hide_all(self) -> None:
        for w in self.widgets:
            w.hide()

    def add(self, config: dict | None = None) -> DesktopWidget:
        cfg = clean_config({**(config or new_config()), "id": uuid.uuid4().hex[:8]})
        w = DesktopWidget(self, cfg)
        self.widgets.append(w)
        if cfg["x"] is None:
            p = w.default_position(len(self.widgets) - 1)
            w.config.update(x=p.x(), y=p.y())
        self.save()
        if self.enabled:
            w.show_widget()
        else:
            self.ctx.settings.set("widget_enabled", True)  # shows every widget
        return w

    def add_music(self) -> DesktopWidget:
        """A small widget showing only what's playing in Apple Music."""
        return self.add(new_config(sections=["music"], w=300))

    def duplicate(self, w: DesktopWidget) -> DesktopWidget:
        cfg = dict(w.config, x=w.x() + 36, y=w.y() + 36)
        return self.add(cfg)

    def close_widget(self, w: DesktopWidget) -> None:
        """Remove a widget; closing the last one just hides widgets (its setup is kept)."""
        if len(self.widgets) <= 1:
            self.ctx.settings.set("widget_enabled", False)
            return
        self.widgets.remove(w)
        w.hide()
        w.deleteLater()
        self.save()

    def reset_positions(self) -> None:
        for w in self.widgets:
            w.reset_position()

    @property
    def all_locked(self) -> bool:
        return all(w.config["locked"] for w in self.widgets)

    def lock_all(self, locked: bool) -> None:
        for w in self.widgets:
            w.set_locked(locked)

    def close_all(self) -> None:
        for w in self.widgets:
            if w.isVisible():
                w.config.update(x=w.x(), y=w.y(), w=w.width())
            w.close()
        self.save()

    # ---- live updates ----------------------------------------------------------------
    def refresh(self) -> None:
        for w in self.widgets:
            if w.isVisible():
                w.refresh()

    def _tick(self) -> None:
        for w in self.widgets:
            if w.isVisible():
                w.tick()

    def _render_focus(self, snap: FocusSnapshot) -> None:
        for w in self.widgets:
            if w.isVisible():
                w.render_focus(snap)

    def _on_setting(self, key: str, _value) -> None:
        if key.startswith("daily_") or key == "focus_label_id":
            self.refresh()
