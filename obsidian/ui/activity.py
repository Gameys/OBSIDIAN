"""GitHub-style contribution heatmap of focus and objectives."""
from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QColorDialog, QHBoxLayout, QMenu, QSizePolicy, QSpinBox, QToolButton, QToolTip, QWidget,
)

from obsidian.core.timeutil import format_hours, local_today
from obsidian.services.analytics import ActivitySummary, DayActivity, activity_level
from obsidian.ui import icons, theme
from obsidian.ui.hub import Hub
from obsidian.ui.widgets import Card, SegmentBar, label

MAX_CELL = 17
MIN_CELL = 6
GAP = 3
LEFT = 30   # weekday labels
TOP = 18    # month labels
METRICS = [("combined", "Overall"), ("focus", "Focus"), ("goals", "Goals"), ("tasks", "Tasks")]
TARGET_KEYS = {"focus": "daily_focus_target_minutes", "tasks": "daily_task_target"}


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
    parts.append(f"{d.tasks_completed} task{'s' if d.tasks_completed != 1 else ''} done")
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
        palette = levels()
        for d in days:
            idx = (d.day - first).days
            col, row = idx // 7, d.day.weekday()
            x, y = LEFT + col * step, TOP + row * step
            rect = QRectF(x, y, cell, cell)
            self._cells[d.day] = rect
            path = QPainterPath()
            path.addRoundedRect(rect, radius, radius)
            p.fillPath(path, QColor(palette[activity_level(d.score(self.metric_key))]))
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
        for i, c in enumerate(levels()):
            path = QPainterPath()
            path.addRoundedRect(QRectF(36 + i * 15, 2, 11, 11), 2.5, 2.5)
            p.fillPath(path, QColor(c))
        p.drawText(QRectF(36 + 5 * 15 + 2, 0, 40, 16), Qt.AlignmentFlag.AlignVCenter, "More")
        p.end()


def set_graph_style(settings) -> None:
    """Load the graph colour style (shared by every heatmap; applied live)."""
    global STYLE, CUSTOM
    STYLE = settings.get("heatmap_style") or "theme"
    if STYLE not in theme.HEATMAP_STYLES:
        STYLE = "theme"
    CUSTOM = settings.get("heatmap_color")


def levels() -> list[str]:
    return theme.heatmap_levels(STYLE, CUSTOM)


def style_menu(ctx, parent: QWidget) -> QMenu:
    """Menu of graph colour styles, with a swatch strip per style."""
    menu = QMenu(parent)
    group = QActionGroup(menu)
    for key, name in theme.HEATMAP_STYLES.items():
        if key == "custom":
            continue
        act = QAction(style_icon(theme.heatmap_levels(key, CUSTOM)), name, menu)
        act.setCheckable(True)
        act.setChecked(STYLE == key)
        act.triggered.connect(lambda _=False, k=key: ctx.settings.set("heatmap_style", k))
        group.addAction(act)
        menu.addAction(act)
    menu.addSeparator()
    custom = QAction(style_icon(theme.heatmap_levels("custom", CUSTOM)), "Custom colour…", menu)
    custom.setCheckable(True)
    custom.setChecked(STYLE == "custom")
    group.addAction(custom)
    custom.triggered.connect(lambda: pick_custom_color(ctx, parent))
    menu.addAction(custom)
    return menu


def pick_custom_color(ctx, parent: QWidget) -> bool:
    dialog = QColorDialog(QColor(CUSTOM if theme.valid_hex(CUSTOM) else theme.ACCENT), parent.window())
    dialog.setWindowTitle("Graph colour")
    dialog.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog, True)
    if not dialog.exec() or not dialog.selectedColor().isValid():
        return False
    ctx.settings.set("heatmap_color", dialog.selectedColor().name().upper())
    ctx.settings.set("heatmap_style", "custom")
    return True


def style_icon(colors: list[str], w: int = 58, h: int = 12) -> QIcon:
    """A small strip of the five graph colours."""
    pm = QPixmap(w * 2, h * 2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    for i, c in enumerate(colors):
        p.setBrush(QColor(c))
        p.drawRoundedRect(QRectF(i * 24, 0, 20, 20), 4, 4)
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


STYLE = "theme"
CUSTOM: str | None = None


class ActivityCard(Card):
    """Heatmap card. ``metric`` fixes the view; ``selectable`` shows the Combined/Focus/Goals switch."""

    def __init__(self, ctx, hub: Hub, metric: str = "combined", selectable: bool = True,
                 title: str = "Activity", goal_editor: bool = False, parent: QWidget | None = None) -> None:
        set_graph_style(ctx.settings)
        self.switch = SegmentBar(METRICS, metric) if selectable else None
        self.goal_spin: QSpinBox | None = None
        self.goal_key = ""
        main: QWidget | None = self.switch
        if goal_editor and not selectable:
            main = self._build_goal_editor(ctx, metric)
        accessory = QWidget()
        acc = QHBoxLayout(accessory)
        acc.setContentsMargins(0, 0, 0, 0)
        acc.setSpacing(8)
        if main is not None:
            acc.addWidget(main)
        self.style_btn = QToolButton()
        self.style_btn.setObjectName("iconButton")
        self.style_btn.setIcon(icons.icon("palette", theme.TEXT_2, theme.TEXT, 16))
        self.style_btn.setIconSize(QSize(16, 16))
        self.style_btn.setToolTip("Graph colours")
        self.style_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.style_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.style_btn.clicked.connect(self._open_style_menu)
        acc.addWidget(self.style_btn)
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
        self.legend = Legend()
        foot.addWidget(self.legend)
        self.body.addLayout(foot)
        self.detail = label("", "body", wrap=True)
        self.detail.hide()
        self.body.addWidget(self.detail)
        self.summary: ActivitySummary | None = None
        for sig in (hub.focus_sessions_changed, hub.goals_changed, hub.day_changed, hub.tasks_changed):
            sig.connect(self.refresh)
        hub.settings_changed.connect(self._on_setting)
        self.refresh()

    def _build_goal_editor(self, ctx, metric: str) -> QWidget:
        """'Daily goal [ 240 min ]' (focus) or '[ 5 tasks ]' (tasks): what counts as a full, brightest day."""
        self.goal_key = TARGET_KEYS.get(metric, "daily_focus_target_minutes")
        is_tasks = self.goal_key == "daily_task_target"
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(label("Daily goal", "muted"))
        spin = QSpinBox()
        spin.setRange(1, 50) if is_tasks else spin.setRange(15, 960)
        spin.setSingleStep(1 if is_tasks else 15)
        spin.setSuffix(" tasks" if is_tasks else " min")
        spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        spin.setFixedWidth(104)
        spin.setToolTip(("Tasks you want to finish each day." if is_tasks else "Minutes of focus you want each day.")
                        + " Days that reach it show at full brightness.")
        spin.setValue(int(ctx.settings.get(self.goal_key)))
        spin.setKeyboardTracking(False)  # save when typing is finished, not on every keystroke
        spin.valueChanged.connect(lambda v: ctx.settings.set(self.goal_key, v))
        row.addWidget(spin)
        self.goal_spin = spin
        return box

    def _open_style_menu(self) -> None:
        menu = style_menu(self.ctx, self)
        menu.exec(self.style_btn.mapToGlobal(QPoint(0, self.style_btn.height())))

    def _on_setting(self, key: str, value) -> None:
        if key in ("heatmap_style", "heatmap_color"):
            set_graph_style(self.ctx.settings)  # live: just repaint
            self.graph.update()
            self.legend.update()
            return
        if key not in TARGET_KEYS.values():
            return
        if self.goal_spin is not None and key == self.goal_key and self.goal_spin.value() != int(value):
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
        noun = {"focus": "focus days", "goals": "days with objectives completed",
                "tasks": "days with tasks done"}.get(self.metric_key, "active days")
        parts = [f"{s.active_days} {noun} in the last year",
                 f"current streak {s.current_streak}d", f"longest {s.longest_streak}d"]
        if self.metric_key == "focus":
            target = float(self.ctx.settings.get("daily_focus_target_minutes"))
            met = sum(1 for d in s.days if d.focus_minutes >= target)
            parts.append(f"goal of {format_hours(target)} met on {met} day{'s' if met != 1 else ''}")
        if self.metric_key == "tasks":
            target_n = int(self.ctx.settings.get("daily_task_target"))
            met = sum(1 for d in s.days if d.tasks_completed >= target_n)
            parts.append(f"goal of {target_n} met on {met} day{'s' if met != 1 else ''}")
            parts.append(f"{sum(d.tasks_completed for d in s.days)} tasks completed")
        elif self.metric_key == "combined":
            parts.append(f"{format_hours(s.focus_minutes)} focused")
            parts.append(f"{s.goals_completed} objectives")
            parts.append(f"{sum(d.tasks_completed for d in s.days)} tasks")
        else:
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
