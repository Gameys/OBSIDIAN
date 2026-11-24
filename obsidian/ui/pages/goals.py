"""Goals: daily objectives, completion tracking and history."""
from __future__ import annotations

from datetime import timedelta

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QCheckBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from obsidian.core.timeutil import local_today
from obsidian.core.validation import ValidationError
from obsidian.ui import icons, theme
from obsidian.ui.activity import ActivityCard
from obsidian.ui.hub import Hub, Page
from obsidian.ui.rows import GoalRow, relative_day
from obsidian.ui.widgets import (
    ResponsiveGrid,
    BarChart, Card, EmptyState, PageHeader, ProgressRing, StatTile, button, clear_layout, label, scroll_page,
)


class GoalsPage(Page):
    def __init__(self, ctx, hub: Hub, parent: QWidget | None = None) -> None:
        super().__init__(ctx, hub, parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        area, lay = scroll_page()
        root.addWidget(area)
        self.scroll_layout = lay
        self.header = PageHeader("Goals", "Set daily objectives and track how consistently you hit them.")
        lay.addWidget(self.header)

        self.grid = grid = ResponsiveGrid()
        lay.addLayout(grid)

        # Today's objectives
        self.today_card = Card("Today's objectives", padding=20)
        add_row = QHBoxLayout()
        self.new_goal = QLineEdit()
        self.new_goal.setPlaceholderText("Add an objective for today and press Enter")
        self.new_goal.setMaxLength(200)
        self.new_goal.returnPressed.connect(self._add)
        self.as_primary = QCheckBox("Primary")
        self.as_primary.setToolTip("Make this today's primary objective")
        add_btn = button("Add", "", "plus")
        add_btn.clicked.connect(self._add)
        add_row.addWidget(self.new_goal, 1)
        add_row.addWidget(self.as_primary)
        add_row.addWidget(add_btn)
        self.today_card.body.addLayout(add_row)
        self.goal_list = QVBoxLayout()
        self.goal_list.setSpacing(2)
        self.today_card.body.addLayout(self.goal_list)
        self.carry_btn = button("Carry over unfinished objectives from yesterday", "ghost", "arrow-right")
        self.carry_btn.clicked.connect(self._carry)
        self.today_card.body.addWidget(self.carry_btn, 0, Qt.AlignmentFlag.AlignLeft)
        self.today_card.body.addStretch(1)
        grid.add("today", self.today_card)

        # Today ring
        self.ring_card = Card("Completion today")
        rrow = QHBoxLayout()
        self.ring = ProgressRing(118, 9)
        rrow.addWidget(self.ring)
        rrow.addSpacing(12)
        rcol = QVBoxLayout()
        self.ring_text = label("", "body", wrap=True)
        self.ring_text.setFont(theme.font(15, QFont.Weight.Medium))
        self.ring_sub = label("", "muted", wrap=True)
        rcol.addStretch(1)
        rcol.addWidget(self.ring_text)
        rcol.addWidget(self.ring_sub)
        rcol.addStretch(1)
        rrow.addLayout(rcol, 1)
        self.ring_card.body.addLayout(rrow)
        grid.add("ring", self.ring_card)

        tiles = QHBoxLayout()
        tiles.setSpacing(18)
        self.t_streak = StatTile("Streak", "flame")
        self.t_rate = StatTile("30-day rate", "goals")
        tiles.addWidget(self.t_streak)
        tiles.addWidget(self.t_rate)
        tw = QWidget()
        tw.setLayout(tiles)
        tiles.setContentsMargins(0, 0, 0, 0)
        grid.add("tiles", tw)
        grid.define("wide", 2, [("today", 0, 0, 2, 1), ("ring", 0, 1, 1, 1), ("tiles", 1, 1, 1, 1)])
        grid.define("compact", 1, [("today", 0, 0, 1, 1), ("ring", 1, 0, 1, 1), ("tiles", 2, 0, 1, 1)])
        grid.apply("wide")

        # Year heatmap
        self.activity = ActivityCard(ctx, hub, "goals", False, "Objectives · last 12 months")
        lay.addWidget(self.activity)

        # History chart
        self.chart_card = Card("Objective completion · last 30 days")
        self.chart = BarChart(lambda v: f"{round(v)}%", 180)
        self.chart_card.body.addWidget(self.chart)
        lay.addWidget(self.chart_card)

        # History list
        self.hist_card = Card("History")
        self.hist_list = QVBoxLayout()
        self.hist_list.setSpacing(0)
        self.hist_card.body.addLayout(self.hist_list)
        lay.addWidget(self.hist_card)
        lay.addStretch(1)
        hub.goals_changed.connect(self.mark_dirty)
        hub.day_changed.connect(self.mark_dirty)

    def apply_mode(self, mode: str) -> None:
        self.grid.apply(mode)
        compact = mode == "compact"
        self.chart_card.setVisible(not compact)
        self.hist_card.setVisible(not compact)
        tiles = self.t_streak.parentWidget().layout()  # the two stat tiles: side by side, or stacked
        tiles.setDirection(tiles.Direction.TopToBottom if compact else tiles.Direction.LeftToRight)

    def _add(self) -> None:
        try:
            self.ctx.goals.add(self.new_goal.text(), primary=self.as_primary.isChecked())
        except ValidationError as exc:
            self.hub.toast(str(exc), "error")
            return
        self.new_goal.clear()
        self.as_primary.setChecked(False)

    def _carry(self) -> None:
        n = self.ctx.goals.carry_over_unfinished(local_today() - timedelta(days=1))
        self.hub.toast(f"Carried over {n} objective{'s' if n != 1 else ''}" if n else "Nothing to carry over",
                       "success" if n else "info")

    def refresh(self) -> None:
        ctx = self.ctx
        today = local_today()
        goals = ctx.goals.for_day(today)
        clear_layout(self.goal_list)
        if not goals:
            self.goal_list.addWidget(EmptyState("goals", "No objectives yet",
                                                "The first objective you add becomes today's primary objective."))
        for g in goals:
            row = GoalRow(g, ctx, self.hub)
            if g.is_primary:
                row.edit.setFont(theme.font(15, QFont.Weight.DemiBold))
            self.goal_list.addWidget(row)
        yesterday = [g for g in ctx.goals.for_day(today - timedelta(days=1)) if not g.completed]
        titles = {g.title for g in goals}
        self.carry_btn.setVisible(any(g.title not in titles for g in yesterday))

        done = sum(g.completed for g in goals)
        ratio = done / len(goals) if goals else 0.0
        self.ring.set_value(ratio, f"{round(ratio * 100)}%")
        primary = ctx.goals.primary(today)
        if primary:
            self.ring_text.setText(primary.title)
            self.ring_sub.setText(("Primary objective complete. " if primary.completed else "Primary objective in progress. ")
                                  + f"{done} of {len(goals)} done.")
        else:
            self.ring_text.setText("No primary objective")
            self.ring_sub.setText("Decide what matters most today.")

        streak = ctx.goals.streak(today)
        self.t_streak.set(f"{streak} day{'s' if streak != 1 else ''}", "primary objective completed")
        hist = ctx.goals.history(30, today)
        tracked = [h for h in hist if h.total]
        rate = (sum(h.completed for h in tracked) / sum(h.total for h in tracked)) if tracked else 0.0
        self.t_rate.set(f"{round(rate * 100)}%", f"across {len(tracked)} tracked day{'s' if len(tracked) != 1 else ''}")
        self.chart.set_data([h.ratio * 100 for h in hist],
                            [h.day.strftime("%d").lstrip("0") if i % 3 == 2 or i == len(hist) - 1 else ""
                             for i, h in enumerate(hist)])

        clear_layout(self.hist_list)
        past = [h for h in reversed(hist) if h.total and h.day < today][:14]
        if not past:
            self.hist_list.addWidget(label("Past days will appear here once you start setting objectives.", "muted"))
        for h in past:
            row = QHBoxLayout()
            row.setContentsMargins(6, 8, 6, 8)
            ic = QLabel()
            ic.setPixmap(icons.pixmap("check" if h.primary_done else "close", 14,
                                      theme.SUCCESS if h.primary_done else theme.TEXT_3, 2.2))
            row.addWidget(ic)
            row.addSpacing(8)
            d = label(relative_day(h.day, today), "muted")
            d.setFixedWidth(150)
            row.addWidget(d)
            row.addWidget(label(h.primary_title or "—", "body"), 1)
            row.addWidget(label(f"{h.completed}/{h.total}", "faint"))
            w = QWidget()
            w.setObjectName("row")
            w.setLayout(row)
            self.hist_list.addWidget(w)
