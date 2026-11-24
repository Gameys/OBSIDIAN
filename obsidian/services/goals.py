"""Daily objectives: one optional primary objective plus supporting goals per day."""
from __future__ import annotations

from datetime import date, timedelta

from obsidian.core.models import DayGoalSummary, Goal
from obsidian.core.observable import Observable
from obsidian.core.timeutil import local_today
from obsidian.core.validation import ValidationError, clean_title
from obsidian.storage.repositories import GoalRepository

MAX_GOALS_PER_DAY = 20


class GoalService:
    def __init__(self, repo: GoalRepository) -> None:
        self.repo = repo
        self.changed = Observable()

    def add(self, title: str, primary: bool = False, day: date | None = None) -> Goal:
        day = day or local_today()
        existing = self.repo.for_day(day)
        if len(existing) >= MAX_GOALS_PER_DAY:
            raise ValidationError(f"You can set at most {MAX_GOALS_PER_DAY} objectives per day.")
        # The first objective of a day becomes the primary one automatically.
        goal = self.repo.add(day, clean_title(title, "Objective"), primary or not existing)
        self.changed.emit()
        return goal

    def set_primary_objective(self, title: str, day: date | None = None) -> Goal:
        """Set (or replace the text of) the day's primary objective."""
        day = day or local_today()
        title = clean_title(title, "Objective")
        current = self.primary(day)
        if current:
            self.repo.rename(current.id, title)
            self.changed.emit()
            return self.repo.get(current.id)  # type: ignore[return-value]
        return self.add(title, primary=True, day=day)

    def rename(self, goal_id: int, title: str) -> None:
        self.repo.rename(goal_id, clean_title(title, "Objective"))
        self.changed.emit()

    def set_completed(self, goal_id: int, completed: bool) -> None:
        self.repo.set_completed(goal_id, completed)
        self.changed.emit()

    def toggle(self, goal_id: int) -> None:
        goal = self.repo.get(goal_id)
        if goal:
            self.set_completed(goal_id, not goal.completed)

    def make_primary(self, goal_id: int) -> None:
        self.repo.set_primary(goal_id)
        self.changed.emit()

    def delete(self, goal_id: int) -> None:
        goal = self.repo.get(goal_id)
        self.repo.delete(goal_id)
        if goal and goal.is_primary:  # promote the next one so the day keeps a primary objective
            remaining = self.repo.for_day(goal.day)
            if remaining:
                self.repo.set_primary(remaining[0].id)
        self.changed.emit()

    def for_day(self, day: date | None = None) -> list[Goal]:
        return self.repo.for_day(day or local_today())

    def primary(self, day: date | None = None) -> Goal | None:
        return next((g for g in self.for_day(day) if g.is_primary), None)

    def carry_over_unfinished(self, from_day: date, to_day: date | None = None) -> int:
        """Copy unfinished objectives from a past day into today. Returns the count copied."""
        to_day = to_day or local_today()
        titles_today = {g.title for g in self.repo.for_day(to_day)}
        count = 0
        for g in self.repo.for_day(from_day):
            if not g.completed and g.title not in titles_today:
                self.repo.add(to_day, g.title, False)
                count += 1
        if count:
            if not any(g.is_primary for g in self.repo.for_day(to_day)):
                self.repo.set_primary(self.repo.for_day(to_day)[0].id)
            self.changed.emit()
        return count

    def history(self, days: int = 30, end: date | None = None) -> list[DayGoalSummary]:
        """One summary per calendar day (oldest first), including days without objectives."""
        end = end or local_today()
        start = end - timedelta(days=days - 1)
        by_day: dict[date, list[Goal]] = {}
        for g in self.repo.between(start, end):
            by_day.setdefault(g.day, []).append(g)
        result = []
        for i in range(days):
            d = start + timedelta(days=i)
            goals = by_day.get(d, [])
            primary = next((g for g in goals if g.is_primary), None)
            result.append(DayGoalSummary(
                day=d, total=len(goals), completed=sum(g.completed for g in goals),
                primary_title=primary.title if primary else None,
                primary_done=bool(primary and primary.completed),
            ))
        return result

    def streak(self, end: date | None = None) -> int:
        """Consecutive days (ending today, or yesterday if today isn't done yet) with the primary done."""
        end = end or local_today()
        hist = self.history(366, end)
        days = list(reversed(hist))
        if days and not days[0].primary_done:
            days = days[1:]
        count = 0
        for s in days:
            if s.primary_done:
                count += 1
            else:
                break
        return count
