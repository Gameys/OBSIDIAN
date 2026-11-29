"""Analytics: focus hours, tasks completed, productivity history."""
from __future__ import annotations

from datetime import timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QBoxLayout, QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from obsidian.core.timeutil import format_hours, local_today
from obsidian.ui.activity import ActivityCard
from obsidian.ui.focus_hours import FocusHoursCard
from obsidian.ui.hub import Hub, Page
from obsidian.ui.rows import relative_day
from obsidian.ui.widgets import BarChart, Card, PageHeader, SegmentBar, StatTile, clear_layout, label, scroll_page


def _hours(v: float) -> str:
    return format_hours(v)


class AnalyticsPage(Page):
    def __init__(self, ctx, hub: Hub, parent: QWidget | None = None) -> None:
        super().__init__(ctx, hub, parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        area, lay = scroll_page()
        root.addWidget(area)
        self.scroll_layout = lay
        self.header = PageHeader("Analytics", "How your focus and output trend over time.")
        self.span = SegmentBar([("7", "7 days"), ("14", "14 days"), ("30", "30 days")], "14")
        self.span.changed.connect(lambda _k: self.refresh())
        self.header.right.addWidget(self.span)
        lay.addWidget(self.header)

        self.tiles = tiles = QGridLayout()
        tiles.setHorizontalSpacing(18)
        tiles.setVerticalSpacing(18)
        self.t_today = StatTile("Focus today", "focus")
        self.t_week = StatTile("Focus this week", "clock")
        self.t_tasks = StatTile("Tasks this week", "tasks")
        self.t_avg = StatTile("Avg session", "analytics")
        self.t_rate = StatTile("Completion rate", "check")
        self.t_streak = StatTile("Focus streak", "flame")
        self.tile_widgets = (self.t_today, self.t_week, self.t_tasks, self.t_avg, self.t_rate, self.t_streak)
        self._place_tiles(3)
        lay.addLayout(tiles)

        # Overall (focus + objectives + tasks), then the independent year graphs.
        self.overall_activity = ActivityCard(ctx, hub, "combined", False, "Overall · focus, objectives & tasks")
        self.focus_activity = ActivityCard(ctx, hub, "focus", False, "Focus · last 12 months", goal_editor=True)
        self.goals_activity = ActivityCard(ctx, hub, "goals", False, "Objectives · last 12 months")
        lay.addWidget(self.overall_activity)
        self.focus_hours = FocusHoursCard(ctx, hub)
        lay.addWidget(self.focus_hours)
        lay.addWidget(self.focus_activity)
        lay.addWidget(self.goals_activity)

        self.focus_card = Card("Daily focus hours")
        self.focus_chart = BarChart(_hours, 200)
        self.focus_card.body.addWidget(self.focus_chart)
        self.focus_note = label("", "faint")
        self.focus_card.body.addWidget(self.focus_note)
        lay.addWidget(self.focus_card)

        self.row = row = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        row.setSpacing(18)
        self.week_card = Card("Weekly focus hours · last 8 weeks")
        self.week_chart = BarChart(_hours, 180)
        self.week_card.body.addWidget(self.week_chart)
        row.addWidget(self.week_card, 1)
        self.tasks_card = Card("Tasks completed")
        self.tasks_chart = BarChart(lambda v: f"{int(v)}", 180)
        self.tasks_card.body.addWidget(self.tasks_chart)
        row.addWidget(self.tasks_card, 1)
        lay.addLayout(row)

        self.hist_card = Card("Productivity history")
        self.hist = QVBoxLayout()
        self.hist.setSpacing(0)
        self.hist_card.body.addLayout(self.hist)
        lay.addWidget(self.hist_card)
        lay.addStretch(1)

        for sig in (hub.tasks_changed, hub.goals_changed, hub.focus_sessions_changed, hub.day_changed):
            sig.connect(self.mark_dirty)

    def _place_tiles(self, columns: int) -> None:
        for t in self.tile_widgets:
            self.tiles.removeWidget(t)
        for i, t in enumerate(self.tile_widgets):
            self.tiles.addWidget(t, i // columns, i % columns)
        for c in range(3):
            self.tiles.setColumnStretch(c, 1 if c < columns else 0)

    def apply_mode(self, mode: str) -> None:
        compact = mode == "compact"
        self._place_tiles(2 if compact else 3)
        self.row.setDirection(QBoxLayout.Direction.TopToBottom if compact else QBoxLayout.Direction.LeftToRight)
        self.hist_card.setVisible(not compact)
        self.focus_note.setVisible(not compact)
        self.span.set_labels({"7": "7d", "14": "14d", "30": "30d"} if compact
                             else {"7": "7 days", "14": "14 days", "30": "30 days"})
        self.focus_hours.set_compact(compact)
    @staticmethod
    def _labels(days, every: int) -> list[str]:
        n = len(days)
        return [d.strftime("%a")[:2] if n <= 7 else (d.strftime("%d").lstrip("0") if (n - 1 - i) % every == 0 else "")
                for i, d in enumerate(days)]

    def refresh(self) -> None:
        a = self.ctx.analytics
        today = local_today()
        span = int(self.span.current)
        hist = a.history(span, today)
        stats = a.focus_stats(today)

        self.t_today.set(format_hours(a.focus_minutes_on(today)), f"{hist[-1].sessions} sessions")
        self.t_week.set(format_hours(a.focus_minutes_this_week(today)), "since Monday")
        self.t_tasks.set(str(a.tasks_completed_this_week(today)), "since Monday")
        self.t_avg.set(f"{round(stats.average_minutes)}m", f"longest {round(stats.longest_minutes)}m")
        self.t_rate.set(f"{round(stats.completion_rate * 100)}%",
                        f"{stats.completed_sessions} of {stats.total_sessions} sessions")
        self.t_streak.set(f"{stats.focus_day_streak}d",
                          f"best {stats.best_day:%d %b}".replace(" 0", " ") if stats.best_day else "no sessions yet")

        days = [h.day for h in hist]
        every = 1 if span <= 14 else 3
        target = float(self.ctx.settings.get("daily_focus_target_minutes"))
        self.focus_chart.set_data([h.focus_minutes for h in hist], self._labels(days, every), target)
        total = sum(h.focus_minutes for h in hist)
        active = sum(1 for h in hist if h.focus_minutes)
        self.focus_note.setText(f"{format_hours(total)} total over {span} days · {active} active days · "
                                f"dashed line = daily target ({format_hours(target)})")
        self.tasks_chart.set_data([h.tasks_completed for h in hist], self._labels(days, every))

        weeks = a.history(56, today)
        monday = today - timedelta(days=today.weekday())
        week_totals, week_labels = [], []
        for w in range(7, -1, -1):
            start = monday - timedelta(weeks=w)
            end = start + timedelta(days=6)
            week_totals.append(sum(h.focus_minutes for h in weeks if start <= h.day <= end))
            week_labels.append(f"{start:%d %b}".lstrip("0"))
        self.week_chart.set_data(week_totals, week_labels)

        clear_layout(self.hist)
        head = self._row("DAY", "FOCUS", "SESSIONS", "TASKS", "OBJECTIVES", header=True)
        self.hist.addWidget(head)
        for h in reversed(hist):
            goals = f"{h.goals_completed}/{h.goals_total}" if h.goals_total else "—"
            self.hist.addWidget(self._row(relative_day(h.day, today), format_hours(h.focus_minutes) if h.focus_minutes else "—",
                                          str(h.sessions or "—"), str(h.tasks_completed or "—"), goals))

    @staticmethod
    def _row(*cells: str, header: bool = False) -> QWidget:
        w = QWidget()
        w.setObjectName("row")
        lay = QHBoxLayout(w)
        lay.setContentsMargins(8, 7, 8, 7)
        for i, text in enumerate(cells):
            lbl = label(text, "cardTitle" if header else ("body" if i == 0 else "muted"))
            if i:
                lbl.setAlignment(Qt.AlignmentFlag.AlignRight)
            lay.addWidget(lbl, 2 if i == 0 else 1)
        return w
