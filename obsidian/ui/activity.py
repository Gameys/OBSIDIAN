"""GitHub-style contribution heatmap of focus and objectives."""
from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QSpinBox, QToolTip, QWidget

from obsidian.core.timeutil import format_hours, local_today
from obsidian.services.analytics import ActivitySummary, DayActivity, activity_level
from obsidian.ui import theme
from obsidian.ui.hub import Hub
from obsidian.ui.widgets import Card, SegmentBar, label

LEVEL_COLORS = [theme.PANEL_3, "#2A3446", "#3E5170", "#6C86AD", "#B3C4DE"]
MAX_CELL = 17
MIN_CELL = 6
GAP = 3
LEFT = 30   # weekday labels
TOP = 18    # month labels
METRICS = [("combined", "Combined"), ("focus", "Focus"), ("goals", "Goals")]


def describe(d: DayActivity) -> str:
    when = d.day.strftime("%a %d %b %Y").replace(" 0", " ")
    parts = []
    if d.focus_minutes:
        parts.append(f"{format_hours(d.focus_minutes)} focus · {d.sessions} session{'s' if d.sessions != 1 else ''}")
    else:
        parts.append("no focus")
    if d.goals_total:
        parts.append(f"{d.goals_completed}/{d.goals_total} objectives" + (" · primary ✓" if d.primary_done else ""))
    else:
        parts.append("no objectives")
    return f"{when}\n" + "\n".join(parts)


class ContributionGraph(QWidget):
    day_clicked = Signal(object)  # date

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.days: list[DayActivity] = []
        self.metric_key = "combined"
        self.selected: date | None = None
        self._hover: date | None = None
        self._cells: dict[date, QRectF] = {}
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(TOP + 7 * (12 + GAP))
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        height = int(TOP + 7 * (self._layout() + GAP))  # cells stay square as the card widens
        if height != self.height():
            self.setFixedHeight(height)

    def set_data(self, days: list[DayActivity], metric: str) -> None:
        self.days = days
        self.metric_key = metric
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(LEFT + 53 * (MAX_CELL + GAP), self.height())

    def _visible(self) -> list[DayActivity]:
        """The most recent whole weeks that fit the current width (all 53 when there's room)."""
        weeks_total = (len(self.days) + 6) // 7
        fit = max(1, int((self.width() - LEFT - 2) // (MIN_CELL + GAP)))
        if weeks_total <= fit:
            return self.days
        return self.days[(weeks_total - fit) * 7:]  # days start on a Monday, so this stays aligned

    def _layout(self) -> float:
        weeks = max(1, (len(self._visible()) + 6) // 7)
        cell = (self.width() - LEFT - 2) / weeks - GAP
        return max(MIN_CELL, min(MAX_CELL, cell))

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.days:
            p.end()
            return
        cell = self._layout()
        step = cell + GAP
        radius = max(2.0, cell * 0.22)
        days = self._visible()
        first = days[0].day
        self._cells.clear()
        p.setFont(theme.font(10, QFont.Weight.Medium))
        # weekday labels (Mon / Wed / Fri)
        p.setPen(QColor(theme.TEXT_3))
        for row, name in ((0, "Mon"), (2, "Wed"), (4, "Fri")):
            p.drawText(QRectF(0, TOP + row * step, LEFT - 6, cell), Qt.AlignmentFlag.AlignRight
                       | Qt.AlignmentFlag.AlignVCenter, name)
        # month labels: above the first week of each month, skipping labels that would collide
        p.setPen(QColor(theme.TEXT_3))
        last_month, last_col = None, -10
        for d in days[::7]:  # Mondays
            col = (d.day - first).days // 7
            month_start = d.day + timedelta(days=6)  # the week's Sunday decides which month it shows
            if month_start.month != last_month:
                last_month = month_start.month
                if col - last_col >= 3:
                    p.drawText(QRectF(LEFT + col * step, 0, 40, TOP - 4),
                               Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom, month_start.strftime("%b"))
                    last_col = col
        for d in days:
            idx = (d.day - first).days
            col, row = idx // 7, d.day.weekday()
            x, y = LEFT + col * step, TOP + row * step
            rect = QRectF(x, y, cell, cell)
            self._cells[d.day] = rect
            path = QPainterPath()
            path.addRoundedRect(rect, radius, radius)
            p.fillPath(path, QColor(LEVEL_COLORS[activity_level(d.score(self.metric_key))]))
            if d.day == self.selected or d.day == self._hover:
                p.setPen(QPen(QColor(theme.TEXT if d.day == self.selected else theme.SILVER), 1.2))
                p.drawPath(path)
            elif d.day == local_today():
                p.setPen(QPen(QColor(theme.ACCENT), 1))
                p.drawPath(path)
        p.end()

    def _day_at(self, pos) -> date | None:
        for day, rect in self._cells.items():
            if rect.adjusted(-GAP / 2, -GAP / 2, GAP / 2, GAP / 2).contains(pos):
                return day
        return None

    def mouseMoveEvent(self, event) -> None:
        day = self._day_at(event.position())
        if day != self._hover:
            self._hover = day
            self.update()
        if day is not None:
            info = next((d for d in self.days if d.day == day), None)
            if info:
                QToolTip.showText(event.globalPosition().toPoint() + QPoint(12, 12), describe(info), self)
        else:
            QToolTip.hideText()

    def leaveEvent(self, _event) -> None:
        self._hover = None
        QToolTip.hideText()
        self.update()

    def mousePressEvent(self, event) -> None:
        day = self._day_at(event.position())
        if day is not None:
            self.selected = None if day == self.selected else day
            self.update()
            self.day_clicked.emit(self.selected)


class Legend(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(150, 16)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setFont(theme.font(10, QFont.Weight.Medium))
        p.setPen(QColor(theme.TEXT_3))
        p.drawText(QRectF(0, 0, 30, 16), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, "Less")
        for i, c in enumerate(LEVEL_COLORS):
            path = QPainterPath()
            path.addRoundedRect(QRectF(36 + i * 15, 2, 11, 11), 2.5, 2.5)
            p.fillPath(path, QColor(c))
        p.drawText(QRectF(36 + 5 * 15 + 2, 0, 40, 16), Qt.AlignmentFlag.AlignVCenter, "More")
        p.end()


class ActivityCard(Card):
    """Heatmap card. ``metric`` fixes the view; ``selectable`` shows the Combined/Focus/Goals switch."""

    def __init__(self, ctx, hub: Hub, metric: str = "combined", selectable: bool = True,
                 title: str = "Activity", goal_editor: bool = False, parent: QWidget | None = None) -> None:
        self.switch = SegmentBar(METRICS, metric) if selectable else None
        self.goal_spin: QSpinBox | None = None
        accessory: QWidget | None = self.switch
        if goal_editor and not selectable:
            accessory = self._build_goal_editor(ctx)
        super().__init__(title, accessory, parent=parent)
        self.ctx = ctx
        self.metric_key = metric
        self.base_title = title
        if self.switch:
            self.switch.changed.connect(self._set_metric)
        self.graph = ContributionGraph()
        self.graph.day_clicked.connect(self._show_day)
        self.body.addWidget(self.graph)
        foot = QHBoxLayout()
        self.stats = label("", "muted", wrap=True)
        foot.addWidget(self.stats, 1)
        foot.addWidget(Legend())
        self.body.addLayout(foot)
        self.detail = label("", "body", wrap=True)
        self.detail.hide()
        self.body.addWidget(self.detail)
        self.summary: ActivitySummary | None = None
        for sig in (hub.focus_sessions_changed, hub.goals_changed, hub.day_changed, hub.tasks_changed):
            sig.connect(self.refresh)
        hub.settings_changed.connect(self._on_setting)
        self.refresh()

    def _build_goal_editor(self, ctx) -> QWidget:
        """'Daily goal [ 240 min ]': how much focus counts as a full (brightest) day."""
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(label("Daily goal", "muted"))
        spin = QSpinBox()
        spin.setRange(15, 960)
        spin.setSingleStep(15)
        spin.setSuffix(" min")
        spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        spin.setFixedWidth(104)
        spin.setToolTip("Minutes of focus you want each day. Days that reach it show at full brightness.")
        spin.setValue(int(ctx.settings.get("daily_focus_target_minutes")))
        spin.setKeyboardTracking(False)  # save when typing is finished, not on every keystroke
        spin.valueChanged.connect(lambda v: ctx.settings.set("daily_focus_target_minutes", v))
        row.addWidget(spin)
        self.goal_spin = spin
        return box

    def _on_setting(self, key: str, value) -> None:
        if key != "daily_focus_target_minutes":
            return
        if self.goal_spin is not None and self.goal_spin.value() != int(value):
            self.goal_spin.blockSignals(True)
            self.goal_spin.setValue(int(value))
            self.goal_spin.blockSignals(False)
        self.refresh()

    def _set_metric(self, metric: str) -> None:
        self.metric_key = metric
        self.refresh()

    def refresh(self) -> None:
        self.summary = self.ctx.analytics.activity(52, metric=self.metric_key)
        s = self.summary
        self.graph.set_data(s.days, self.metric_key)
        noun = {"focus": "focus days", "goals": "days with objectives completed"}.get(self.metric_key, "active days")
        parts = [f"{s.active_days} {noun} in the last year",
                 f"current streak {s.current_streak}d", f"longest {s.longest_streak}d"]
        if self.metric_key == "focus":
            target = float(self.ctx.settings.get("daily_focus_target_minutes"))
            met = sum(1 for d in s.days if d.focus_minutes >= target)
            parts.append(f"goal of {format_hours(target)} met on {met} day{'s' if met != 1 else ''}")
        if self.metric_key != "goals":
            parts.append(f"{format_hours(s.focus_minutes)} focused")
        if self.metric_key != "focus":
            parts.append(f"{s.goals_completed} objectives done")
        self.stats.setText(" · ".join(parts))
        if self.graph.selected:
            self._show_day(self.graph.selected)

    def _show_day(self, day: date | None) -> None:
        if day is None or self.summary is None:
            self.detail.hide()
            return
        info = next((d for d in self.summary.days if d.day == day), None)
        if info is None:
            self.detail.hide()
            return
        goals = self.ctx.goals.for_day(day)
        lines = [describe(info).replace("\n", "  ·  ", 1).replace("\n", " · ")]
        if goals:
            lines.append("   ".join(("✓ " if g.completed else "○ ") + g.title + (" ★" if g.is_primary else "")
                                    for g in goals[:6]))
        self.detail.setText("\n".join(lines))
        self.detail.show()
