"""Productivity analytics computed from tasks, goals and focus sessions."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from obsidian.core.timeutil import local_midnight, local_today, to_utc_str
from obsidian.services.goals import GoalService
from obsidian.services.settings import SettingsService
from obsidian.storage.repositories import FocusRepository, TaskRepository


@dataclass
class DayStats:
    day: date
    focus_minutes: float
    sessions: int
    tasks_completed: int
    goals_total: int
    goals_completed: int


@dataclass
class FocusStats:
    total_sessions: int
    completed_sessions: int
    total_minutes: float
    average_minutes: float
    longest_minutes: float
    completion_rate: float
    focus_day_streak: int
    best_day: date | None
    best_day_minutes: float


class AnalyticsService:
    def __init__(self, focus: FocusRepository, tasks: TaskRepository, goals: GoalService,
                 settings: SettingsService) -> None:
        self.focus = focus
        self.tasks = tasks
        self.goals = goals
        self.settings = settings

    def history(self, days: int = 14, end: date | None = None) -> list[DayStats]:
        """Per-day stats, oldest first, including empty days."""
        end = end or local_today()
        start = end - timedelta(days=days - 1)
        minutes: dict[date, float] = {}
        sessions: dict[date, int] = {}
        for s in self.focus.between(start, end, kind="focus"):
            minutes[s.local_day] = minutes.get(s.local_day, 0) + s.actual_seconds / 60
            sessions[s.local_day] = sessions.get(s.local_day, 0) + 1
        done: dict[date, int] = {}
        window = (to_utc_str(local_midnight(start)), to_utc_str(local_midnight(end + timedelta(days=1))))
        for t in self.tasks.completed_between(*window):
            if t.completed_at:
                d = t.completed_at.astimezone().date()
                done[d] = done.get(d, 0) + 1
        goal_hist = {g.day: g for g in self.goals.history(days, end)}
        out = []
        for i in range(days):
            d = start + timedelta(days=i)
            g = goal_hist.get(d)
            out.append(DayStats(d, round(minutes.get(d, 0.0), 1), sessions.get(d, 0), done.get(d, 0),
                                g.total if g else 0, g.completed if g else 0))
        return out

    def focus_minutes_on(self, day: date) -> float:
        return sum(s.actual_seconds for s in self.focus.between(day, day, kind="focus")) / 60

    def focus_minutes_this_week(self, today: date | None = None) -> float:
        today = today or local_today()
        monday = today - timedelta(days=today.weekday())
        return sum(s.actual_seconds for s in self.focus.between(monday, today, kind="focus")) / 60

    def tasks_completed_this_week(self, today: date | None = None) -> int:
        today = today or local_today()
        monday = today - timedelta(days=today.weekday())
        return len(self.tasks.completed_between(
            to_utc_str(local_midnight(monday)), to_utc_str(local_midnight(today + timedelta(days=1)))))

    def focus_stats(self, today: date | None = None) -> FocusStats:
        today = today or local_today()
        sessions = self.focus.all_focus()
        total = len(sessions)
        completed = sum(1 for s in sessions if s.completed)
        minutes = [s.actual_seconds / 60 for s in sessions]
        per_day: dict[date, float] = {}
        for s in sessions:
            per_day[s.local_day] = per_day.get(s.local_day, 0) + s.actual_seconds / 60
        best_day = max(per_day, key=per_day.get) if per_day else None  # type: ignore[arg-type]
        streak = 0
        d = today if per_day.get(today) else today - timedelta(days=1)
        while per_day.get(d):
            streak += 1
            d -= timedelta(days=1)
        return FocusStats(
            total_sessions=total,
            completed_sessions=completed,
            total_minutes=sum(minutes),
            average_minutes=sum(minutes) / total if total else 0.0,
            longest_minutes=max(minutes) if minutes else 0.0,
            completion_rate=completed / total if total else 0.0,
            focus_day_streak=streak,
            best_day=best_day,
            best_day_minutes=per_day.get(best_day, 0.0) if best_day else 0.0,
        )

    def daily_progress(self, today: date | None = None) -> dict[str, float]:
        """Blend of today's objectives, focus target and task target, each capped at 100 %."""
        today = today or local_today()
        goals = self.goals.for_day(today)
        goal_ratio = (sum(g.completed for g in goals) / len(goals)) if goals else None
        focus_target = float(self.settings.get("daily_focus_target_minutes"))
        focus_ratio = min(1.0, self.focus_minutes_on(today) / focus_target) if focus_target else 0.0
        task_target = int(self.settings.get("daily_task_target"))
        done_today = len(self.tasks.completed_between(
            to_utc_str(local_midnight(today)), to_utc_str(local_midnight(today + timedelta(days=1)))))
        task_ratio = min(1.0, done_today / task_target) if task_target else 0.0
        parts = [focus_ratio, task_ratio] + ([goal_ratio] if goal_ratio is not None else [])
        return {
            "overall": sum(parts) / len(parts),
            "goals": goal_ratio or 0.0,
            "focus": focus_ratio,
            "tasks": task_ratio,
        }
