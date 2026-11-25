"""Tasks: create, edit, delete, prioritise, filter."""
from __future__ import annotations

from datetime import timedelta

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import QComboBox, QDateEdit, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from obsidian.core.models import PRIORITY_LABELS
from obsidian.core.timeutil import local_today
from obsidian.core.validation import ValidationError
from obsidian.ui.hub import Hub, Page
from obsidian.ui.activity import ActivityCard
from obsidian.ui.rows import TaskDialog, TaskRow, relative_day
from obsidian.ui.widgets import (
    Card, EmptyState, PageHeader, SegmentBar, SettingRow, ToggleSwitch, button, clear_layout, label, scroll_page,
)

FILTERS = [("open", "Open"), ("today", "Today"), ("overdue", "Overdue"), ("agenda", "Agenda"),
           ("done", "Completed"), ("all", "All")]


class TasksPage(Page):
    def __init__(self, ctx, hub: Hub, parent: QWidget | None = None) -> None:
        super().__init__(ctx, hub, parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        area, lay = scroll_page()
        root.addWidget(area)
        self.scroll_layout = lay

        self.header = PageHeader("Tasks", "")
        new = button("New task", "primary", "plus")
        new.clicked.connect(self.new_task)
        self.header.right.addWidget(new)
        lay.addWidget(self.header)

        # quick add
        add_card = Card(padding=16)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.title = QLineEdit()
        self.title.setPlaceholderText("Add a task…")
        self.title.setMaxLength(200)
        self.title.returnPressed.connect(self._add)
        self.priority = QComboBox()
        for k, v in PRIORITY_LABELS.items():
            self.priority.addItem(f"{v} priority", k)
        self.priority.setCurrentIndex(1)
        self.priority.setMinimumWidth(150)
        self.due_mode = QComboBox()
        for text, key in (("No deadline", "none"), ("Today", "today"), ("Tomorrow", "tomorrow"), ("Pick date…", "pick")):
            self.due_mode.addItem(text, key)
        self.due_mode.setMinimumWidth(130)
        self.due = QDateEdit()
        self.due.setCalendarPopup(True)
        self.due.setDisplayFormat("d MMM yyyy")
        t = local_today()
        self.due.setDate(QDate(t.year, t.month, t.day))
        self.due.setVisible(False)
        self.due_mode.currentIndexChanged.connect(lambda _: self.due.setVisible(self.due_mode.currentData() == "pick"))
        add = button("Add", "", "plus")
        add.clicked.connect(self._add)
        row.addWidget(self.title, 1)
        row.addWidget(self.priority)
        row.addWidget(self.due_mode)
        row.addWidget(self.due)
        row.addWidget(add)
        add_card.body.addLayout(row)
        lay.addWidget(add_card)

        # agenda as tasks
        link_card = Card(padding=16)
        self.agenda_switch = ToggleSwitch(bool(ctx.settings.get("agenda_tasks")))
        self.agenda_switch.toggled.connect(self._toggle_agenda)
        self.agenda_row = SettingRow(
            "Calendar events as tasks",
            "Yesterday's and today's events become tasks, so you can tick off what you actually did. "
            "Missed ones from yesterday show as overdue. Completed ones count toward your stats.",
            self.agenda_switch)
        link_card.body.addWidget(self.agenda_row)
        lay.addWidget(link_card)

        # filters
        frow = QHBoxLayout()
        self.filter = SegmentBar(FILTERS, "open")
        self.filter.changed.connect(lambda _k: self.refresh())
        frow.addWidget(self.filter)
        frow.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search tasks")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(240)
        self.search.textChanged.connect(lambda _t: self.refresh())
        frow.addWidget(self.search)
        lay.addLayout(frow)

        self.list_card = Card(padding=12, spacing=2)
        self.items = QVBoxLayout()
        self.items.setSpacing(2)
        self.list_card.body.addLayout(self.items)
        lay.addWidget(self.list_card)

        self.activity = ActivityCard(ctx, hub, "tasks", False, "Tasks · last 12 months", goal_editor=True)
        lay.addWidget(self.activity)
        lay.addStretch(1)
        hub.tasks_changed.connect(self.mark_dirty)
        hub.day_changed.connect(self.mark_dirty)
        hub.calendar_changed.connect(self.mark_dirty)
        hub.settings_changed.connect(self._on_setting)

    def apply_mode(self, mode: str) -> None:
        compact = mode == "compact"
        self.priority.setVisible(not compact)  # compact quick-add: title + Add (details via New task)
        self.due_mode.setVisible(not compact)
        self.due.setVisible(not compact and self.due_mode.currentData() == "pick")
        self.search.setVisible(not compact)
        self.agenda_row.set_stacked(compact)
        self.filter.set_labels({"overdue": "Late" if compact else "Overdue", "done": "Done" if compact else "Completed"})
        if compact:
            self.search.clear()

    def _toggle_agenda(self, on: bool) -> None:
        self.ctx.settings.set("agenda_tasks", on)  # the hub links/unlinks event tasks
        if on:
            connected = self.ctx.google.is_connected() or self.ctx.icloud.is_connected()
            self.hub.toast("Calendar events added as tasks" if connected
                           else "Linked — connect a calendar in Settings to see events here", "success")
            self.filter.select("agenda")
        else:
            self.hub.toast("Calendar events unlinked (completed ones are kept)")

    def _on_setting(self, key: str, value) -> None:
        if key == "agenda_tasks" and self.agenda_switch.isChecked() != bool(value):
            self.agenda_switch.blockSignals(True)
            self.agenda_switch.setChecked(bool(value))
            self.agenda_switch.blockSignals(False)
        if key in ("agenda_tasks", "daily_task_target"):
            self.mark_dirty()

    def new_task(self) -> None:
        TaskDialog(self.ctx, self.window()).exec()

    def _add(self) -> None:
        from datetime import timedelta
        mode = self.due_mode.currentData()
        today = local_today()
        due = {"none": None, "today": today, "tomorrow": today + timedelta(days=1),
               "pick": self.due.date().toPython()}[mode]
        try:
            self.ctx.tasks.create(self.title.text(), priority=self.priority.currentData(), due=due)
        except ValidationError as exc:
            self.hub.toast(str(exc), "error")
            return
        self.title.clear()
        self.hub.toast("Task added", "success")

    def refresh(self) -> None:
        today = local_today()
        tasks = self.ctx.tasks.all()
        s = self.ctx.tasks.today_summary()
        self.header.subtitle.setText(
            f"{s['outstanding']} open · {s['completed_today']} completed today"
            + (f" · {s['overdue']} overdue" if s["overdue"] else ""))
        key = self.filter.current
        future_event = lambda t: t.from_calendar and t.due_date is not None and t.due_date > today  # noqa: E731
        if key == "open":
            tasks = [t for t in tasks if not t.completed and not future_event(t)]
        elif key == "today":
            tasks = [t for t in tasks if (not t.completed and t.due_date and t.due_date <= today)
                     or (t.completed and t.completed_at and t.completed_at.astimezone().date() == today)]
        elif key == "overdue":
            tasks = [t for t in tasks if t.is_overdue(today)]
        elif key == "agenda":
            yesterday = today - timedelta(days=1)
            tasks = sorted((t for t in tasks if t.from_calendar and t.due_date and yesterday <= t.due_date <= today),
                           key=lambda t: (t.due_date, t.notes, t.title))
        elif key == "done":
            tasks = sorted((t for t in tasks if t.completed), key=lambda t: t.completed_at or t.created_at,
                           reverse=True)
        q = self.search.text().strip().lower()
        if q:
            tasks = [t for t in tasks if q in t.title.lower() or q in t.notes.lower()]
        clear_layout(self.items)
        if not tasks:
            agenda_msg = ("No calendar events yesterday or today." if self.ctx.agenda and
                          self.ctx.agenda.enabled else "Turn on “Calendar events as tasks” above to see your agenda here.")
            msg = {"open": "Nothing outstanding. Add a task above.", "today": "Nothing due today.",
                   "overdue": "No overdue tasks — nicely done.", "done": "No completed tasks yet.",
                   "agenda": agenda_msg}.get(key, "No tasks yet.")
            self.items.addWidget(EmptyState("tasks", "No tasks here", msg if not q else "No tasks match your search."))
            return
        last_day = None
        for t in tasks:
            if key == "agenda" and t.due_date != last_day:  # day headers in the agenda view
                last_day = t.due_date
                hdr = label(relative_day(t.due_date, today).upper() if t.due_date else "", "dayHeader")
                hdr.setContentsMargins(10, 10, 0, 2)
                self.items.addWidget(hdr)
            self.items.addWidget(TaskRow(t, self.ctx, self.hub))
        count = label(f"{len(tasks)} task{'s' if len(tasks) != 1 else ''}", "faint")
        count.setAlignment(Qt.AlignmentFlag.AlignRight)
        count.setContentsMargins(0, 6, 8, 0)
        self.items.addWidget(count)
