"""Task management with validation."""
from __future__ import annotations

from datetime import date, timedelta

from obsidian.core.models import Task
from obsidian.core.observable import Observable
from obsidian.core.timeutil import local_day_bounds_utc, local_midnight, local_today
from obsidian.core.validation import ValidationError, clean_date, clean_int, clean_notes, clean_title
from obsidian.storage.repositories import TaskRepository


class TaskService:
    def __init__(self, repo: TaskRepository) -> None:
        self.repo = repo
        self.changed = Observable()

    def create(self, title: str, notes: str = "", priority: int = 1, due: date | str | None = None) -> Task:
        task = self.repo.add(
            clean_title(title),
            clean_notes(notes),
            clean_int(priority, field="Priority", minimum=0, maximum=3),
            clean_date(due, "Deadline"),
        )
        self.changed.emit()
        return task

    def update(self, task_id: int, title: str, notes: str = "", priority: int = 1,
               due: date | str | None = None) -> Task:
        if self.repo.get(task_id) is None:
            raise ValidationError("That task no longer exists.")
        self.repo.update(task_id, clean_title(title), clean_notes(notes),
                         clean_int(priority, field="Priority", minimum=0, maximum=3),
                         clean_date(due, "Deadline"))
        self.changed.emit()
        return self.repo.get(task_id)  # type: ignore[return-value]

    def set_completed(self, task_id: int, completed: bool) -> None:
        when = None
        task = self.repo.get(task_id)
        if completed and task and task.from_calendar and task.due_date and task.due_date < local_today():
            # Ticking off a past event: record it on that event's day so graphs and streaks stay true.
            when = local_midnight(task.due_date + timedelta(days=1)) - timedelta(minutes=1)
        self.repo.set_completed(task_id, completed, when)
        self.changed.emit()

    def toggle(self, task_id: int) -> None:
        task = self.repo.get(task_id)
        if task:
            self.set_completed(task_id, not task.completed)

    def delete(self, task_id: int) -> None:
        self.repo.delete(task_id)
        self.changed.emit()

    def get(self, task_id: int) -> Task | None:
        return self.repo.get(task_id)

    def all(self) -> list[Task]:
        return self.repo.list(include_completed=True)

    def outstanding(self) -> list[Task]:
        """Open tasks. Calendar events only count once their day has arrived."""
        today = local_today()
        return [t for t in self.repo.list(include_completed=False)
                if not (t.from_calendar and t.due_date and t.due_date > today)]

    def completed_on(self, day: date) -> list[Task]:
        return self.repo.completed_between(*local_day_bounds_utc(day))

    def today_summary(self) -> dict[str, int]:
        today = local_today()
        open_tasks = self.outstanding()
        return {
            "completed_today": len(self.completed_on(today)),
            "outstanding": len(open_tasks),
            "due_today": sum(1 for t in open_tasks if t.due_date == today),
            "overdue": sum(1 for t in open_tasks if t.is_overdue(today)),
        }
