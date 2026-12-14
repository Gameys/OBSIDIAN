"""Dashboard pep talk banner: a one-liner that rotates at random times and reacts to today's focus."""
from __future__ import annotations

import random
from datetime import datetime, timedelta

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from obsidian.core.timeutil import local_today, now_utc
from obsidian.services import pep_talk
from obsidian.services.focus import Phase
from obsidian.storage.repositories import FocusRepository
from obsidian.ui import icons, theme
from obsidian.ui.hub import Hub
from obsidian.ui.widgets import ColorBar, icon_button

MIN_ROTATE_MIN, MAX_ROTATE_MIN = 40, 90   # "every random hour"
RECHECK_MS = 5 * 60 * 1000
MOOD_STYLE = {  # (icon, colour)
    "marathon": ("star-fill", "WARNING"),
    "idle_morning": ("sun", "TEXT_2"), "idle_late": ("flame", "WARNING"), "behind": ("clock", "WARNING"),
    "on_track": ("check", "SUCCESS"), "target_met": ("star-fill", "SUCCESS"), "grinder": ("flame", "ACCENT"),
    "late_night": ("clock", "TEXT_2"),
}


def focus_state(ctx, now: datetime | None = None) -> pep_talk.FocusState:
    """Today's focus situation (including a session in progress) for the pep talk."""
    now = now or datetime.now().astimezone()
    today = local_today()
    engine = ctx.focus
    running = engine.running and engine.phase == Phase.FOCUS
    live = engine.elapsed() / 60 if engine.phase == Phase.FOCUS else 0.0
    sessions = FocusRepository(ctx.db).between(today, today, kind="focus")
    done = sum(s.actual_seconds for s in sessions) / 60
    cutoff = now_utc() - timedelta(minutes=150)
    recent = sum(s.actual_seconds for s in sessions if s.ended_at >= cutoff) / 60
    return pep_talk.FocusState(now=now, focus_minutes=done + live,
                               target_minutes=float(ctx.settings.get("daily_focus_target_minutes")),
                               recent_minutes=recent + live, running=running)


class PepTalkBanner(QFrame):
    quote_changed = Signal(str, str)  # (text, mood) - the TopBar bridge mirrors the banner

    def __init__(self, ctx, hub: Hub, parent: QWidget | None = None, rng: random.Random | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.hub = hub
        self.rng = rng or random.Random()
        self.setObjectName("card")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 12, 10, 12)
        lay.setSpacing(12)
        self.bar = ColorBar(theme.ACCENT)
        lay.addWidget(self.bar)
        self.icon = QLabel()
        lay.addWidget(self.icon)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setFont(theme.font(15, QFont.Weight.Medium, -0.1))
        lay.addWidget(self.text, 1)
        self.shuffle = icon_button("refresh", "Another one")
        self.shuffle.setIconSize(QSize(15, 15))
        self.shuffle.clicked.connect(lambda: self.rotate(force=True))
        lay.addWidget(self.shuffle, 0, Qt.AlignmentFlag.AlignVCenter)

        self.mood = ""
        self.raw = ""
        self.rotate_timer = QTimer(self)
        self.rotate_timer.setSingleShot(True)
        self.rotate_timer.timeout.connect(lambda: self.rotate(force=True))
        self.check_timer = QTimer(self)
        self.check_timer.timeout.connect(self.rotate)
        self.check_timer.start(RECHECK_MS)
        hub.focus_sessions_changed.connect(self.rotate)
        hub.day_changed.connect(lambda: self.rotate(force=True))
        hub.settings_changed.connect(self._on_setting)
        if not ctx.settings.get("pep_talk"):
            self.hide()  # never setVisible(True) before we have a parent: it would open a window
        self.rotate(force=True)

    # ---- state ------------------------------------------------------------------
    def state(self, now: datetime | None = None) -> pep_talk.FocusState:
        return focus_state(self.ctx, now)

    def rotate(self, force: bool = False) -> None:
        """New phrase when forced (timer/shuffle) or when the mood has changed."""
        s = self.state()
        mood = pep_talk.mood(s)
        if force or mood != self.mood or not self.raw:
            self.raw = pep_talk.pick(mood, self.rng, avoid=self.raw)
            self.mood = mood
            self.rotate_timer.start(self.rng.randint(MIN_ROTATE_MIN, MAX_ROTATE_MIN) * 60 * 1000)
        text = pep_talk.fill(self.raw, s)  # numbers stay current between rotations
        if text != self.text.text():
            self.text.setText(text)
            self.quote_changed.emit(text, mood)
        icon_name, color_token = MOOD_STYLE.get(mood, ("sun", "ACCENT"))
        color = getattr(theme, color_token)
        self.icon.setPixmap(icons.pixmap(icon_name, 18, color, 1.9))
        self.bar.color = color
        self.bar.update()

    def current_quote(self) -> tuple[str, str]:
        return self.text.text(), self.mood

    def _on_setting(self, key: str, value) -> None:
        if key == "pep_talk":
            self.setVisible(bool(value))
        elif key == "daily_focus_target_minutes":
            self.rotate()
