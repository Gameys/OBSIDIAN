"""Day ratings: how was the day, from 0 to 10."""
from __future__ import annotations

from datetime import date, timedelta

from obsidian.core.observable import Observable
from obsidian.core.timeutil import local_today
from obsidian.core.validation import ValidationError, clean_int
from obsidian.storage.repositories import DayRatingRepository

MAX_SCORE = 10
WORDS = ("Rough one", "Very bad", "Bad", "Not great", "Meh", "Okay", "Decent", "Good", "Great", "Amazing", "Perfect day")


class DayRatingService:
    def __init__(self, repo: DayRatingRepository) -> None:
        self.repo = repo
        self.changed = Observable()

    def get(self, day: date) -> int | None:
        """The day's score, or None if it hasn't been rated (0 is a real score)."""
        return self.repo.get(day)

    def rate(self, day: date, score: int | None) -> None:
        if day > local_today():
            raise ValidationError("You can't rate a day that hasn't happened yet.")
        if score is not None:
            score = clean_int(score, field="Rating", minimum=0, maximum=MAX_SCORE)
        self.repo.set(day, score)
        self.changed.emit()

    def average(self, end: date, days: int = 7) -> float | None:
        """Mean of the rated days among the last ``days`` (unrated days don't count)."""
        scores = list(self.repo.between(end - timedelta(days=days - 1), end).values())
        return sum(scores) / len(scores) if scores else None
