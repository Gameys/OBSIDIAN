"""'When you focus': weekday x hour heatmap, switchable to a by-hour bar graph."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QStackedWidget, QToolTip, QWidget

from obsidian.core.timeutil import format_hours
from obsidian.services.analytics import activity_level
from obsidian.ui import activity, theme
from obsidian.ui.hub import Hub
from obsidian.ui.widgets import BarChart, Card, SegmentBar, label

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
LEFT, TOP, GAP = 34, 18, 3


def hour_span(h: int) -> str:
    return f"{h:02d}:00–{(h + 1) % 24:02d}:00"


class HourHeatmap(QWidget):
    """7 rows (weekdays) x 24 columns (hours); shade = focused minutes in that slot."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.grid = [[0.0] * 24 for _ in range(7)]
        self._cells: dict[tuple[int, int], QRectF] = {}
        self._hover: tuple[int, int] | None = None
        self.on_height = None  # called when the heatmap's height changes with its width
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(TOP + 7 * (20 + GAP))

    def set_data(self, grid: list[list[float]]) -> None:
        self.grid = grid
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(LEFT + 24 * 30, self.height())

    def _cell(self) -> tuple[float, float]:
        w = max(6.0, (self.width() - LEFT - 2) / 24 - GAP)
        h = max(8.0, min(22.0, w * 0.75))
        return w, h

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        _w, h = self._cell()
        height = int(TOP + 7 * (h + GAP))
        if height != self.height():
            self.setFixedHeight(height)
            if self.on_height:
                self.on_height()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cw, ch = self._cell()
        peak = max((v for row in self.grid for v in row), default=0.0)
        palette = activity.levels()
        p.setFont(theme.font(10, QFont.Weight.Medium))
        p.setPen(QColor(theme.TEXT_3))
        for hour in range(0, 24, 3):
            p.drawText(QRectF(LEFT + hour * (cw + GAP), 0, 40, TOP - 4),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom, f"{hour:02d}")
        self._cells.clear()
        for d in range(7):
            y = TOP + d * (ch + GAP)
            p.setPen(QColor(theme.TEXT_3))
            p.drawText(QRectF(0, y, LEFT - 6, ch), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, DAYS[d])
            for hour in range(24):
                rect = QRectF(LEFT + hour * (cw + GAP), y, cw, ch)
                self._cells[(d, hour)] = rect
                v = self.grid[d][hour]
                level = activity_level(v / peak) if peak > 0 and v > 0 else 0
                path = QPainterPath()
                path.addRoundedRect(rect, 3, 3)
                p.fillPath(path, QColor(palette[level]))
                if self._hover == (d, hour):
                    p.setPen(QPen(QColor(theme.TEXT), 1.2))
                    p.drawPath(path)
        p.end()

    def _at(self, pos) -> tuple[int, int] | None:
        for key, rect in self._cells.items():
            if rect.adjusted(-GAP / 2, -GAP / 2, GAP / 2, GAP / 2).contains(pos):
                return key
        return None

    def mouseMoveEvent(self, e) -> None:
        key = self._at(e.position())
        if key != self._hover:
            self._hover = key
            self.update()
        if key:
            d, h = key
            mins = self.grid[d][h]
            QToolTip.showText(e.globalPosition().toPoint() + QPoint(12, 12),
                              f"{DAY_NAMES[d]} {hour_span(h)}\n{format_hours(mins) if mins else 'no focus'}", self)
        else:
            QToolTip.hideText()

    def leaveEvent(self, _e) -> None:
        self._hover = None
        QToolTip.hideText()
        self.update()


class FocusHoursCard(Card):
    VIEWS = [("heat", "Heatmap"), ("graph", "Graph")]
    RANGES = [("30", "30 days"), ("90", "90 days"), ("365", "Year")]

    def __init__(self, ctx, hub: Hub, parent: QWidget | None = None) -> None:
        self.view = SegmentBar(self.VIEWS, "heat")
        self.range = SegmentBar(self.RANGES, "90")
        acc = QWidget()
        row = QHBoxLayout(acc)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(self.view)
        row.addWidget(self.range)
        super().__init__("When you focus", acc, parent=parent)
        self.ctx = ctx
        self.stack = QStackedWidget()
        self.heatmap = HourHeatmap()
        self.heatmap.on_height = lambda: self._show_view(self.view.current)
        self.chart = BarChart(lambda v: format_hours(v), 190)
        self.chart.highlight_last = False
        self.stack.addWidget(self.heatmap)
        self.stack.addWidget(self.chart)
        self.body.addWidget(self.stack)
        self.summary = label("", "muted", wrap=True)
        self.body.addWidget(self.summary)
        self.view.changed.connect(self._show_view)
        self.range.changed.connect(lambda _k: self.refresh())
        for sig in (hub.focus_sessions_changed, hub.day_changed):
            sig.connect(self.refresh)
        hub.settings_changed.connect(lambda k, v: self.heatmap.update() if k.startswith("heatmap_") else None)
        self._show_view("heat")
        self.refresh()

    def _show_view(self, key: str) -> None:
        self.stack.setCurrentWidget(self.heatmap if key == "heat" else self.chart)
        self.stack.setFixedHeight(self.heatmap.height() if key == "heat" else self.chart.height())

    def set_compact(self, compact: bool) -> None:
        self.range.set_labels({"30": "30d" if compact else "30 days", "90": "90d" if compact else "90 days"})
        self.view.set_labels({"heat": "Map" if compact else "Heatmap"})

    def refresh(self) -> None:
        grid = self.ctx.analytics.focus_by_hour(int(self.range.current))
        self.heatmap.set_data(grid)
        by_hour = [sum(grid[d][h] for d in range(7)) for h in range(24)]
        self.chart.set_data(by_hour, [f"{h:02d}" if h % 3 == 0 else "" for h in range(24)])
        self._show_view(self.view.current)
        total = sum(by_hour)
        if total <= 0:
            self.summary.setText("No focus sessions in this period yet. Start one on the Focus page.")
            return
        peak_hour = max(range(24), key=lambda h: by_hour[h])
        by_day = [sum(row) for row in grid]
        peak_day = max(range(7), key=lambda d: by_day[d])
        # the best 4-hour window of the day
        window = max(range(24), key=lambda h: sum(by_hour[(h + i) % 24] for i in range(4)))
        share = sum(by_hour[(window + i) % 24] for i in range(4)) / total
        self.summary.setText(
            f"You focus most around {hour_span(peak_hour)} · busiest day: {DAY_NAMES[peak_day]} · "
            f"{round(share * 100)}% of your focus happens {window:02d}:00–{(window + 4) % 24:02d}:00")
