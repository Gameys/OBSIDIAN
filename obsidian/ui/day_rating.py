"""Dashboard card: rate the day from 0 to 10."""
from __future__ import annotations

from datetime import timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QSizePolicy, QWidget

from obsidian.core.timeutil import local_today
from obsidian.services.day_rating import MAX_SCORE, WORDS
from obsidian.ui import theme
from obsidian.ui.hub import Hub
from obsidian.ui.widgets import Card, SegmentBar, label


def score_color(score: int) -> str:
    """Red at 0, amber in the middle, green at 10."""
    t = score / MAX_SCORE * 2
    return theme.mix(theme.DANGER, theme.WARNING, t) if t <= 1 else theme.mix(theme.WARNING, theme.SUCCESS, t - 1)


class DayRatingCard(Card):
    def __init__(self, ctx, hub: Hub, parent: QWidget | None = None) -> None:
        self.days = SegmentBar([("today", "Today"), ("yesterday", "Yesterday")], "today")
        super().__init__("Rate your day", self.days, parent=parent)
        self.ratings = ctx.ratings
        self.days.changed.connect(lambda _k: self.refresh())
        row = QHBoxLayout()
        row.setSpacing(4)
        self.buttons: list[QPushButton] = []
        for n in range(MAX_SCORE + 1):
            b = QPushButton(str(n))
            b.setCheckable(True)
            b.setFixedHeight(36)
            b.setMinimumWidth(18)
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(f"{n}/{MAX_SCORE} · {WORDS[n]}")
            b.setStyleSheet(f"QPushButton {{ padding: 0; }} QPushButton:hover {{ border-color: {score_color(n)}; }}"
                            f" QPushButton:checked {{ background: {score_color(n)}; border-color: {score_color(n)};"
                            f" color: {theme.PRIMARY_FG}; font-weight: 700; }}")
            b.clicked.connect(lambda _=False, score=n: self._rate(score))
            self.buttons.append(b)
            row.addWidget(b, 1)
        self.body.addLayout(row)
        foot = QHBoxLayout()
        self.verdict = label("", "muted")
        self.history = label("", "faint")
        foot.addWidget(self.verdict)
        foot.addStretch(1)
        foot.addWidget(self.history)
        self.body.addLayout(foot)
        hub.ratings_changed.connect(self.refresh)
        hub.day_changed.connect(self._new_day)
        self.refresh()

    def day(self):
        return local_today() - timedelta(days=1 if self.days.current == "yesterday" else 0)

    def _new_day(self) -> None:
        self.days.select("today", emit=False)  # "yesterday" now means another day
        self.refresh()

    def _rate(self, score: int) -> None:
        day = self.day()
        self.ratings.rate(day, None if self.ratings.get(day) == score else score)

    def refresh(self) -> None:
        score = self.ratings.get(self.day())
        for n, b in enumerate(self.buttons):
            b.setChecked(n == score)
        self.verdict.setText("Not rated yet" if score is None else f"{score}/{MAX_SCORE}  ·  {WORDS[score]}")
        average = self.ratings.average(local_today())
        self.history.setText("" if average is None else f"7-day average {average:.1f}")
