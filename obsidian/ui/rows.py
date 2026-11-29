"""List row widgets and the task editor dialog."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox, QDateEdit, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit,
    QVBoxLayout, QWidget,
)

from obsidian.core.models import CalendarEvent, Goal, PRIORITY_LABELS, Task
from obsidian.core.timeutil import format_duration, local_today, now_utc
from obsidian.core.validation import ValidationError
from obsidian.ui import icons, theme
from obsidian.ui import privacy
from obsidian.ui.widgets import ColorBar, Dot, RoundCheck, SegmentBar, button, icon_button, label


def due_text(d: date | None, today: date | None = None) -> tuple[str, str]:
    """(text, color) for a deadline."""
    if d is None:
        return "", theme.TEXT_3
    today = today or local_today()
    delta = (d - today).days
    if delta < 0:
        return f"Overdue · {d.strftime('%b %d').replace(' 0', ' ')}", theme.DANGER
    if delta == 0:
        return "Due today", theme.WARNING
    if delta == 1:
        return "Due tomorrow", theme.SILVER
    if delta < 7:
        return f"Due {d.strftime('%A')}", theme.TEXT_2
    return f"Due {d.strftime('%b %d').replace(' 0', ' ')}", theme.TEXT_2


def confirm(parent: QWidget, title: str, text: str, ok_text: str = "Delete") -> bool:
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(text)
    box.setIcon(QMessageBox.Icon.NoIcon)
    ok = box.addButton(ok_text, QMessageBox.ButtonRole.AcceptRole)
    ok.setObjectName("danger")
    cancel = box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(cancel)
    theme.title_bar(int(box.winId()))
    box.exec()
    return box.clickedButton() is ok


class TaskRow(QFrame):
    def __init__(self, task: Task, ctx, hub, compact: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("row")
        self.task = task
        self.ctx = ctx
        self.hub = hub
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 8, 8)
        lay.setSpacing(12)
        check = RoundCheck(task.completed)
        check.setToolTip("Mark as done" if not task.completed else "Mark as not done")
        check.clicked.connect(lambda: ctx.tasks.toggle(task.id))
        lay.addWidget(check, 0, Qt.AlignmentFlag.AlignTop if task.notes and not compact else Qt.AlignmentFlag.AlignVCenter)

        col = QVBoxLayout()
        col.setSpacing(3)
        title = QLabel(privacy.mask(task.title))
        f = theme.font(13, QFont.Weight.Medium)
        if task.completed:
            f.setStrikeOut(True)
            title.setStyleSheet(f"color: {theme.TEXT_3};")
        title.setFont(f)
        title.setWordWrap(True)
        col.addWidget(title)
        meta = QHBoxLayout()
        meta.setSpacing(10)
        if task.from_calendar:
            # Calendar event: show its time/calendar instead of a priority
            ic = QLabel()
            ic.setPixmap(icons.pixmap("calendar", 12, theme.ACCENT, 2.0))
            meta.addWidget(ic)
            meta.addWidget(label(privacy.mask(task.notes.splitlines()[0][:80]) if task.notes else "Calendar", "faint"))
        else:
            pcolor = theme.PRIORITY_COLORS.get(task.priority, theme.ACCENT)
            meta.addWidget(Dot(pcolor, 7))
            meta.addWidget(label(PRIORITY_LABELS.get(task.priority, "Medium"), "faint"))
        text, color = due_text(task.due_date)
        if task.from_calendar and not task.completed and task.due_date and task.due_date < local_today():
            text = "Missed? " + text  # past event not ticked off
        if task.completed and task.completed_at:
            text, color = "Done " + task.completed_at.astimezone().strftime("%b %d, %H:%M").replace(" 0", " "), theme.TEXT_3
        if text:
            d = label(text, "faint")
            d.setStyleSheet(f"color: {color};")
            meta.addWidget(d)
        meta.addStretch(1)
        col.addLayout(meta)
        if task.notes and not compact and not task.from_calendar:
            n = label(privacy.mask(task.notes.splitlines()[0][:160]), "muted")
            col.addWidget(n)
        lay.addLayout(col, 1)
        if task.from_calendar:
            self.setToolTip("From your calendar — tick it off if you did it")

        if not compact and not task.from_calendar:
            edit = icon_button("edit", "Edit task")
            edit.clicked.connect(self._edit)
            lay.addWidget(edit)
        delete = icon_button("trash", "Delete task", hover=theme.DANGER)
        delete.clicked.connect(self._delete)
        lay.addWidget(delete)

    def mouseDoubleClickEvent(self, _e) -> None:
        if not self.task.from_calendar:  # event tasks follow the calendar; edit the event there
            self._edit()

    def _edit(self) -> None:
        TaskDialog(self.ctx, self.window(), self.task).exec()

    def _delete(self) -> None:
        if confirm(self.window(), "Delete task", f"Delete “{self.task.title}”? This can't be undone."):
            self.ctx.tasks.delete(self.task.id)
            self.hub.toast("Task deleted")


class EventRow(QFrame):
    def __init__(self, event: CalendarEvent, show_relative: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("row")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 8, 10, 8)
        lay.setSpacing(12)
        lay.addWidget(ColorBar(event.color or theme.ACCENT))
        timecol = QVBoxLayout()
        timecol.setSpacing(1)
        start = event.start.astimezone()
        end = event.end.astimezone()
        if event.all_day:
            timecol.addWidget(label("All day", "body"))
            days = (end.date() - start.date()).days
            timecol.addWidget(label(f"{days} days" if days > 1 else "", "faint"))
        else:
            timecol.addWidget(label(start.strftime("%H:%M"), "body"))
            timecol.addWidget(label(end.strftime("%H:%M"), "faint"))
        tw = QWidget()
        tw.setLayout(timecol)
        tw.setFixedWidth(58)
        lay.addWidget(tw)
        col = QVBoxLayout()
        col.setSpacing(2)
        t = label(privacy.mask(event.title), "body")
        t.setFont(theme.font(13, QFont.Weight.Medium))
        t.setWordWrap(True)
        col.addWidget(t)
        meta = privacy.mask(event.calendar_name + (f"  ·  {event.location}" if event.location else ""))
        col.addWidget(label(meta, "faint"))
        lay.addLayout(col, 1)
        if show_relative and not event.all_day:
            now = now_utc()
            if event.start <= now < event.end:
                rel, color = "Now", theme.SUCCESS
            elif event.start > now:
                rel, color = "in " + format_duration((event.start - now).total_seconds()), theme.TEXT_2
            else:
                rel, color = "Ended", theme.TEXT_3
            r = label(rel, "faint")
            r.setStyleSheet(f"color: {color};")
            lay.addWidget(r, 0, Qt.AlignmentFlag.AlignTop)
        if event.link:
            self.setToolTip("Double-click to open in Google Calendar")
            self._link = event.link
        else:
            self._link = ""

    def mouseDoubleClickEvent(self, _e) -> None:
        if self._link:
            from obsidian.integrations.windows import open_url
            open_url(self._link)


class GoalRow(QFrame):
    def __init__(self, goal: Goal, ctx, hub, editable: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("row")
        self.goal = goal
        self.ctx = ctx
        self.hub = hub
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 8, 6)
        lay.setSpacing(10)
        check = RoundCheck(goal.completed)
        check.clicked.connect(lambda: ctx.goals.toggle(goal.id))
        lay.addWidget(check)
        self.edit = QLineEdit(goal.title)
        self.edit.setObjectName("inlineEdit")
        self.edit.setMaxLength(200)
        self.edit.setReadOnly(not editable)
        if goal.completed:
            f = self.edit.font()
            f.setStrikeOut(True)
            self.edit.setFont(f)
            self.edit.setStyleSheet(f"color: {theme.TEXT_3};")
        self.edit.editingFinished.connect(self._rename)
        lay.addWidget(self.edit, 1)
        if editable:
            star = icon_button("star-fill" if goal.is_primary else "star",
                               "Primary objective" if goal.is_primary else "Make primary objective",
                               color=theme.ACCENT if goal.is_primary else theme.TEXT_3, hover=theme.ACCENT)
            star.clicked.connect(lambda: ctx.goals.make_primary(goal.id))
            lay.addWidget(star)
            delete = icon_button("trash", "Delete objective", hover=theme.DANGER)
            delete.clicked.connect(lambda: ctx.goals.delete(goal.id))
            lay.addWidget(delete)

    def _rename(self) -> None:
        text = self.edit.text()
        if text.strip() == self.goal.title:
            return
        try:
            self.ctx.goals.rename(self.goal.id, text)
        except ValidationError as exc:
            self.hub.toast(str(exc), "error")
            self.edit.setText(self.goal.title)


class TaskDialog(QDialog):
    """Create or edit a task."""

    def __init__(self, ctx, parent: QWidget | None = None, task: Task | None = None,
                 default_due: date | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.task = task
        self.setWindowTitle("Edit task" if task else "New task")
        self.setModal(True)
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 22)
        lay.setSpacing(12)
        lay.addWidget(label("Edit task" if task else "New task", "sectionLabel"))

        lay.addWidget(label("TITLE", "cardTitle"))
        self.title = QLineEdit(task.title if task else "")
        self.title.setPlaceholderText("What needs to be done?")
        self.title.setMaxLength(200)
        lay.addWidget(self.title)

        lay.addWidget(label("NOTES", "cardTitle"))
        self.notes = QPlainTextEdit(task.notes if task else "")
        self.notes.setPlaceholderText("Optional details")
        self.notes.setFixedHeight(90)
        lay.addWidget(self.notes)

        lay.addWidget(label("PRIORITY", "cardTitle"))
        self.priority = SegmentBar([(str(k), v) for k, v in PRIORITY_LABELS.items()],
                                   str(task.priority if task else 1))
        prow = QHBoxLayout()
        prow.addWidget(self.priority)
        prow.addStretch(1)
        lay.addLayout(prow)

        lay.addWidget(label("DEADLINE", "cardTitle"))
        drow = QHBoxLayout()
        self.has_due = QCheckBox("Set a deadline")
        due = task.due_date if task else default_due
        self.has_due.setChecked(due is not None)
        self.due = QDateEdit()
        self.due.setCalendarPopup(True)
        self.due.setDisplayFormat("ddd, d MMM yyyy")
        d = due or local_today()
        self.due.setDate(QDate(d.year, d.month, d.day))
        self.due.setEnabled(due is not None)
        self.due.setMinimumWidth(180)
        self.has_due.toggled.connect(self.due.setEnabled)
        drow.addWidget(self.has_due)
        drow.addSpacing(10)
        drow.addWidget(self.due)
        drow.addStretch(1)
        lay.addLayout(drow)

        self.error = label("", "errorText")
        self.error.hide()
        lay.addWidget(self.error)
        lay.addSpacing(6)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = button("Cancel", "ghost")
        cancel.clicked.connect(self.reject)
        save = button("Save task" if task else "Add task", "primary")
        save.setDefault(True)
        save.clicked.connect(self._save)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        lay.addLayout(buttons)
        self.title.setFocus()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        theme.title_bar(int(self.winId()))

    def _save(self) -> None:
        due = self.due.date().toPython() if self.has_due.isChecked() else None
        try:
            if self.task:
                self.ctx.tasks.update(self.task.id, self.title.text(), self.notes.toPlainText(),
                                      int(self.priority.current), due)
            else:
                self.ctx.tasks.create(self.title.text(), self.notes.toPlainText(), int(self.priority.current), due)
        except ValidationError as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        self.accept()


def relative_day(d: date, today: date | None = None) -> str:
    today = today or local_today()
    if d == today:
        return "Today"
    if d == today + timedelta(days=1):
        return "Tomorrow"
    if d == today - timedelta(days=1):
        return "Yesterday"
    return d.strftime("%A, %b %d").replace(" 0", " ")

