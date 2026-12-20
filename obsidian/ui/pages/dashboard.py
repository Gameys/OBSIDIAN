"""Dashboard: the at-a-glance home screen."""
from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QVBoxLayout, QWidget

from obsidian.core.timeutil import format_duration, format_hours, local_today, now_utc
from obsidian.core.validation import ValidationError
from obsidian.ui import theme
from obsidian.ui import privacy
from obsidian.ui.day_rating import DayRatingCard
from obsidian.ui.hub import Hub, Page
from obsidian.ui.music_card import MusicCard
from obsidian.ui.pep_talk_banner import PepTalkBanner
from obsidian.ui.rows import EventRow, TaskRow, TaskDialog, relative_day
from obsidian.ui.widgets import (
    Card, EmptyState, PageHeader, ProgressRing, ResponsiveGrid, RoundCheck, StatTile, button, clear_layout, label,
    scroll_page,
)


def greeting(now: datetime) -> str:
    h = now.hour
    if h < 5:
        return "Working late"
    if h < 12:
        return "Good morning"
    if h < 18:
        return "Good afternoon"
    return "Good evening"


class DashboardPage(Page):
    def __init__(self, ctx, hub: Hub, parent: QWidget | None = None) -> None:
        super().__init__(ctx, hub, parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        area, lay = scroll_page()
        root.addWidget(area)

        self.header = PageHeader("Dashboard", "")
        add = button("New task", "", "plus")
        add.clicked.connect(lambda: TaskDialog(ctx, self.window()).exec())
        self.header.right.addWidget(add)
        lay.addWidget(self.header)
        self.pep = PepTalkBanner(ctx, hub)
        lay.addWidget(self.pep)

        self.scroll_layout = lay
        self.grid = grid = ResponsiveGrid()
        lay.addLayout(grid)

        # Clock -----------------------------------------------------------
        self.clock_card = Card(padding=26)
        crow = QHBoxLayout()
        crow.setSpacing(0)
        tcol = QVBoxLayout()
        tcol.setSpacing(2)
        self.greet = label("", "muted")
        self.greet.setFont(theme.font(13, QFont.Weight.Medium, 0.3))
        tcol.addWidget(self.greet)
        trow = QHBoxLayout()
        trow.setSpacing(4)
        self.time_lbl = QLabel()
        self.time_lbl.setFont(theme.font(68, QFont.Weight.Light, -2.5))
        self.sec_lbl = QLabel()
        self.sec_lbl.setFont(theme.font(22, QFont.Weight.Light))
        self.sec_lbl.setStyleSheet(f"color: {theme.TEXT_3};")
        trow.addWidget(self.time_lbl)
        trow.addWidget(self.sec_lbl, 0, Qt.AlignmentFlag.AlignBottom)
        trow.addStretch(1)
        tcol.addLayout(trow)
        crow.addLayout(tcol, 1)
        dcol = QVBoxLayout()
        dcol.setSpacing(4)
        dcol.addStretch(1)
        self.weekday_lbl = QLabel()
        self.weekday_lbl.setFont(theme.font(20, QFont.Weight.DemiBold, -0.2))
        self.weekday_lbl.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.date_lbl = label("", "muted")
        self.date_lbl.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.week_lbl = label("", "faint")
        self.week_lbl.setAlignment(Qt.AlignmentFlag.AlignRight)
        dcol.addWidget(self.weekday_lbl)
        dcol.addWidget(self.date_lbl)
        dcol.addWidget(self.week_lbl)
        crow.addLayout(dcol)
        self.clock_card.body.addLayout(crow)
        grid.add("clock", self.clock_card)

        # Next event ----------------------------------------------------------
        self.next_card = Card("Next event")
        self.next_count = label("—", "statValue")
        self.next_title = label("", "body", wrap=True)
        self.next_title.setFont(theme.font(14, QFont.Weight.Medium))
        self.next_meta = label("", "muted", wrap=True)
        self.next_now = label("", "faint", wrap=True)
        for w in (self.next_count, self.next_title, self.next_meta, self.next_now):
            self.next_card.body.addWidget(w)
        self.next_card.body.addStretch(1)
        self.next_connect = button("Connect calendar", "", "calendar")
        self.next_connect.clicked.connect(lambda: hub.navigate("settings"))
        self.next_card.body.addWidget(self.next_connect, 0, Qt.AlignmentFlag.AlignLeft)
        grid.add("next", self.next_card)

        # Primary objective ---------------------------------------------------
        manage = button("All objectives", "ghost", "arrow-right")
        manage.clicked.connect(lambda: hub.navigate("goals"))
        self.obj_card = Card("Today's primary objective", manage, padding=22)
        orow = QHBoxLayout()
        orow.setSpacing(12)
        self.obj_check = RoundCheck(False, 26)
        self.obj_check.clicked.connect(self._toggle_objective)
        self.obj_edit = QLineEdit()
        self.obj_edit.setObjectName("inlineEdit")
        self.obj_edit.setMaxLength(200)
        self.obj_edit.setPlaceholderText("Set the one thing that would make today a success…")
        self.obj_edit.setFont(theme.font(19, QFont.Weight.Medium, -0.2))
        self.obj_edit.editingFinished.connect(self._save_objective)
        orow.addWidget(self.obj_check)
        orow.addWidget(self.obj_edit, 1)
        self.obj_card.body.addLayout(orow)
        self.obj_sub = label("", "muted")
        self.obj_card.body.addWidget(self.obj_sub)
        grid.add("obj", self.obj_card)

        # Daily progress -----------------------------------------------------------
        self.prog_card = Card("Daily progress")
        prow = QHBoxLayout()
        prow.setSpacing(22)
        self.ring = ProgressRing(124, 9)
        prow.addWidget(self.ring)
        bars = QVBoxLayout()
        bars.setSpacing(6)
        self.bars: dict[str, tuple[QLabel, QLabel, QProgressBar]] = {}
        for key, name in (("goals", "Objectives"), ("focus", "Focus"), ("tasks", "Tasks")):
            head = QHBoxLayout()
            n = label(name, "muted")
            v = label("", "faint")
            head.addWidget(n)
            head.addStretch(1)
            head.addWidget(v)
            bar = QProgressBar()
            bar.setRange(0, 1000)
            bar.setTextVisible(False)
            bars.addLayout(head)
            bars.addWidget(bar)
            bars.addSpacing(4)
            self.bars[key] = (n, v, bar)
        prow.addLayout(bars, 1)
        self.prog_card.body.addLayout(prow)
        grid.add("prog", self.prog_card)

        self.rating_card = DayRatingCard(ctx, hub)
        grid.add("rate", self.rating_card)
        self.music_card = MusicCard()
        grid.add("music", self.music_card)

        # Stat tiles -----------------------------------------------------------
        self.t_focus = StatTile("Focus today", "focus")
        self.t_done = StatTile("Completed", "tasks")
        self.t_open = StatTile("Outstanding", "list")
        self.t_streak = StatTile("Focus streak", "flame")
        for i, t in enumerate((self.t_focus, self.t_done, self.t_open, self.t_streak)):
            grid.add(f"t{i}", t)

        # Upcoming + tasks -------------------------------------------------------
        cal_btn = button("Calendar", "ghost", "arrow-right")
        cal_btn.clicked.connect(lambda: hub.navigate("calendar"))
        self.up_card = Card("Upcoming appointments", cal_btn)
        self.up_list = QVBoxLayout()
        self.up_list.setSpacing(2)
        self.up_card.body.addLayout(self.up_list)
        self.up_card.body.addStretch(1)
        grid.add("up", self.up_card)

        all_btn = button("All tasks", "ghost", "arrow-right")
        all_btn.clicked.connect(lambda: hub.navigate("tasks"))
        self.task_card = Card("Today's tasks", all_btn)
        self.quick = QLineEdit()
        self.quick.setPlaceholderText("Add a task for today and press Enter")
        self.quick.setMaxLength(200)
        self.quick.returnPressed.connect(self._quick_add)
        self.task_card.body.addWidget(self.quick)
        self.task_list = QVBoxLayout()
        self.task_list.setSpacing(2)
        self.task_card.body.addLayout(self.task_list)
        self.task_card.body.addStretch(1)
        grid.add("tasks", self.task_card)
        grid.define("wide", 4, [("clock", 0, 0, 1, 3), ("next", 0, 3, 1, 1), ("obj", 1, 0, 1, 2),
                                ("prog", 1, 2, 1, 2), ("rate", 2, 0, 1, 2), ("music", 2, 2, 1, 2),
                                ("t0", 3, 0, 1, 1), ("t1", 3, 1, 1, 1), ("t2", 3, 2, 1, 1),
                                ("t3", 3, 3, 1, 1), ("up", 4, 0, 1, 2), ("tasks", 4, 2, 1, 2)])
        grid.define("medium", 2, [("clock", 0, 0, 1, 2), ("next", 1, 0, 1, 1), ("prog", 1, 1, 1, 1),
                                  ("obj", 2, 0, 1, 2), ("rate", 3, 0, 1, 1), ("music", 3, 1, 1, 1),
                                  ("t0", 4, 0, 1, 1), ("t1", 4, 1, 1, 1), ("t2", 5, 0, 1, 1),
                                  ("t3", 5, 1, 1, 1), ("up", 6, 0, 1, 1), ("tasks", 6, 1, 1, 1)])
        # compact: essentials only, no stat tiles
        grid.define("compact", 1, [("clock", 0, 0, 1, 1), ("next", 1, 0, 1, 1), ("obj", 2, 0, 1, 1),
                                   ("prog", 3, 0, 1, 1), ("rate", 4, 0, 1, 1), ("music", 5, 0, 1, 1),
                                   ("tasks", 6, 0, 1, 1), ("up", 7, 0, 1, 1)])
        grid.apply("wide")
        self.mode = "wide"
        lay.addStretch(1)

        # Live updates ---------------------------------------------------------
        self.clock = QTimer(self)
        self.clock.timeout.connect(self._tick)
        self.clock.start(1000)
        self._minute = -1
        for sig in (hub.tasks_changed, hub.goals_changed, hub.focus_sessions_changed, hub.calendar_changed,
                    hub.day_changed):
            sig.connect(self.mark_dirty)
        hub.settings_changed.connect(lambda k, v: self.mark_dirty() if k.startswith("daily_") else None)
        hub.sync.status_changed.connect(lambda *_: self.mark_dirty())
        self._tick()

    def apply_mode(self, mode: str) -> None:
        self.mode = mode
        self.grid.apply(mode)
        compact = mode == "compact"
        self.time_lbl.setFont(theme.font(48 if compact else 68, QFont.Weight.Light, -1.8 if compact else -2.5))
        self.sec_lbl.setFont(theme.font(16 if compact else 22, QFont.Weight.Light))
        self.weekday_lbl.setFont(theme.font(16 if compact else 20, QFont.Weight.DemiBold, -0.2))
        self.week_lbl.setVisible(not compact)
        self.greet.setVisible(not compact)
        self.obj_edit.setFont(theme.font(15 if compact else 19, QFont.Weight.Medium, -0.2))
        self.obj_sub.setVisible(not compact)
        margin = 16 if compact else 26
        self.clock_card.outer.setContentsMargins(margin, margin - 4, margin, margin - 4)

    # ---- actions ------------------------------------------------------------
    def _save_objective(self) -> None:
        text = self.obj_edit.text().strip()
        primary = self.ctx.goals.primary()
        if not text or (primary and primary.title == text):
            if not text and primary:
                self.obj_edit.setText(primary.title)
            return
        try:
            self.ctx.goals.set_primary_objective(text)
            self.hub.toast("Primary objective set", "success")
        except ValidationError as exc:
            self.hub.toast(str(exc), "error")

    def _toggle_objective(self) -> None:
        primary = self.ctx.goals.primary()
        if primary is None:
            self.obj_check.setChecked(False)
            self.obj_edit.setFocus()
            return
        self.ctx.goals.set_completed(primary.id, self.obj_check.isChecked())
        if self.obj_check.isChecked():
            self.hub.toast("Primary objective complete", "success")

    def _quick_add(self) -> None:
        try:
            self.ctx.tasks.create(self.quick.text(), due=local_today())
            self.quick.clear()
        except ValidationError as exc:
            self.hub.toast(str(exc), "error")

    # ---- rendering ----------------------------------------------------------
    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._tick()  # catch the clock up straight away after being hidden

    def _tick(self) -> None:
        if not self.isVisible():  # nothing to update while in the tray or on another page
            return
        now = datetime.now().astimezone()
        self.time_lbl.setText(now.strftime("%H:%M"))
        self.sec_lbl.setText(now.strftime("%S"))
        if now.minute != self._minute:
            self._minute = now.minute
            self.greet.setText(greeting(now).upper())
            self.weekday_lbl.setText(now.strftime("%A"))
            self.date_lbl.setText(now.strftime("%d %B %Y").lstrip("0"))
            iso = now.isocalendar()
            self.week_lbl.setText(f"Week {iso.week} · Day {now.timetuple().tm_yday}")
            self.header.subtitle.setText(f"{greeting(now)}. Here is your day at a glance.")
            self._load_next()
            if self.isVisible():
                self._render_events()
        self._render_countdown()

    def _load_next(self) -> None:
        self._next = self.ctx.calendar.next_event()
        self._current = self.ctx.calendar.current_events()
        self._connected = self.hub.sync.any_connected()

    def _render_countdown(self) -> None:
        now = now_utc()
        if (not hasattr(self, "_next") or (self._next and self._next.start <= now)
                or any(e.end <= now for e in self._current)):
            self._load_next()
        nxt, current, connected = self._next, self._current, self._connected
        self.next_connect.setVisible(not connected)
        if nxt:
            secs = (nxt.start - now_utc()).total_seconds()
            self.next_count.setText("in " + format_duration(secs))
            self.next_title.setText(privacy.mask(nxt.title))
            start, end = nxt.start.astimezone(), nxt.end.astimezone()
            day = relative_day(start.date())
            self.next_meta.setText(privacy.mask(f"{day} · {start:%H:%M}–{end:%H:%M} · {nxt.calendar_name}"))
        else:
            self.next_count.setText("Clear")
            self.next_title.setText("No upcoming events" if connected else "No calendar connected")
            self.next_meta.setText("Nothing scheduled in the next 30 days." if connected
                                   else "Connect Google Calendar to see your schedule.")
        if current:
            e = current[0]
            left = format_duration((e.end - now_utc()).total_seconds())
            self.next_now.setText(f"Now: {e.title} · ends in {left}")
            self.next_now.setStyleSheet(f"color: {theme.SUCCESS};")
        else:
            self.next_now.setText(self.hub.sync.text if connected else "")
            self.next_now.setStyleSheet("")

    def _render_events(self) -> None:
        clear_layout(self.up_list)
        events = self.ctx.calendar.upcoming(days=7, limit=4 if self.mode == "compact" else 7)
        if not events:
            msg = ("Your next seven days are clear." if self.hub.sync.any_connected()
                   else "Connect a calendar in Settings to see appointments here.")
            self.up_list.addWidget(EmptyState("calendar", "No upcoming appointments", msg))
            return
        last_day = None
        for e in events:
            day = max(e.start.astimezone().date(), local_today())
            if day != last_day:
                hdr = label(relative_day(day).upper(), "dayHeader")
                hdr.setContentsMargins(8, 8 if last_day else 0, 0, 2)
                self.up_list.addWidget(hdr)
                last_day = day
            self.up_list.addWidget(EventRow(e))

    def refresh(self) -> None:
        ctx = self.ctx
        today = local_today()
        # objective
        primary = ctx.goals.primary()
        goals = ctx.goals.for_day()
        if not self.obj_edit.hasFocus():
            self.obj_edit.setText(primary.title if primary else "")
        self.obj_check.setChecked(bool(primary and primary.completed))
        done_goals = sum(g.completed for g in goals)
        self.obj_sub.setText(f"{done_goals} of {len(goals)} objectives complete today" if goals
                             else "Press Enter to save. Add supporting objectives on the Goals page.")
        # progress
        prog = ctx.analytics.daily_progress(today)
        self.ring.set_value(prog["overall"], f"{round(prog['overall'] * 100)}%", "TODAY")
        focus_min = ctx.analytics.focus_minutes_on(today)
        target = ctx.settings.get("daily_focus_target_minutes")
        summary = ctx.tasks.today_summary()
        task_target = ctx.settings.get("daily_task_target")
        values = {
            "goals": (prog["goals"], f"{done_goals}/{len(goals)}" if goals else "none set"),
            "focus": (prog["focus"], f"{format_hours(focus_min)} / {format_hours(target)}"),
            "tasks": (prog["tasks"], f"{summary['completed_today']} / {task_target}"),
        }
        for key, (ratio, text) in values.items():
            _n, v, bar = self.bars[key]
            v.setText(text)
            bar.setValue(int(ratio * 1000))
        # tiles
        self.t_focus.set(format_hours(focus_min), f"of {format_hours(target)} target")
        week_done = ctx.analytics.tasks_completed_this_week(today)
        self.t_done.set(str(summary["completed_today"]), f"today · {week_done} this week")
        parts = []
        if summary["overdue"]:
            parts.append(f"{summary['overdue']} overdue")
        if summary["due_today"]:
            parts.append(f"{summary['due_today']} due today")
        self.t_open.set(str(summary["outstanding"]), " · ".join(parts) or "nothing urgent")
        stats = ctx.analytics.focus_stats(today)
        self.t_streak.set(f"{stats.focus_day_streak} day{'s' if stats.focus_day_streak != 1 else ''}",
                          f"{stats.completed_sessions} sessions completed in total")
        # tasks
        clear_layout(self.task_list)
        open_tasks = ctx.tasks.outstanding()
        relevant = [t for t in open_tasks if t.due_date and t.due_date <= today]
        others = [t for t in open_tasks if t not in relevant]
        shown = (relevant + others)[:4 if self.mode == "compact" else 6]
        if not shown:
            self.task_list.addWidget(EmptyState("tasks", "All clear", "No outstanding tasks. Add one above."))
        for t in shown:
            self.task_list.addWidget(TaskRow(t, ctx, self.hub, compact=True))
        done_today = ctx.tasks.completed_on(today)[:0 if self.mode == "compact" else 3]
        for t in done_today:
            self.task_list.addWidget(TaskRow(t, ctx, self.hub, compact=True))
        self._render_events()
        self._load_next()
        self._render_countdown()
