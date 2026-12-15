"""Domain models."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

PRIORITY_LABELS = {0: "Low", 1: "Medium", 2: "High", 3: "Urgent"}


@dataclass
class Task:
    id: int
    title: str
    notes: str = ""
    priority: int = 1
    due_date: date | None = None
    completed: bool = False
    completed_at: datetime | None = None
    created_at: datetime | None = None
    event_key: str | None = None  # set when the task mirrors a calendar event

    @property
    def from_calendar(self) -> bool:
        return self.event_key is not None

    @property
    def priority_label(self) -> str:
        return PRIORITY_LABELS.get(self.priority, "Medium")

    def is_overdue(self, today: date) -> bool:
        return not self.completed and self.due_date is not None and self.due_date < today


@dataclass
class Goal:
    id: int
    day: date
    title: str
    is_primary: bool = False
    completed: bool = False
    completed_at: datetime | None = None


@dataclass
class DayGoalSummary:
    day: date
    total: int
    completed: int
    primary_title: str | None = None
    primary_done: bool = False

    @property
    def ratio(self) -> float:
        return self.completed / self.total if self.total else 0.0


@dataclass
class FocusSession:
    id: int
    kind: str  # focus | short_break | long_break
    started_at: datetime
    ended_at: datetime
    planned_seconds: int
    actual_seconds: int
    completed: bool
    local_day: date
    label_id: int | None = None


@dataclass
class FocusLabel:
    id: int
    name: str
    color: str


@dataclass
class Note:
    id: int
    title: str
    body: str
    pinned: bool
    created_at: datetime
    updated_at: datetime
    # Coloured stretches of ``body``: (start, length, "#RRGGBB"), counted in UTF-16 units like Qt.
    colors: list[tuple[int, int, str]] = field(default_factory=list)
    stars: int = 0        # rating, 0-5
    star_color: str = ""  # "#RRGGBB", or "" for the theme's gold

    @property
    def blank(self) -> bool:
        return not self.title.strip() and not self.body.strip()

    @property
    def heading(self) -> str:
        """The title, or the first line of text when there isn't one."""
        if self.title.strip():
            return self.title.strip()
        first = next((ln.strip() for ln in self.body.splitlines() if ln.strip()), "")
        return first[:120] or "Untitled note"


@dataclass
class CalendarInfo:
    source: str  # "google" | "icloud"
    calendar_id: str
    name: str
    color: str = "#7C9CBF"
    enabled: bool = True
    account: str = ""


@dataclass
class CalendarEvent:
    source: str
    calendar_id: str
    event_id: str
    title: str
    start: datetime  # aware
    end: datetime  # aware
    all_day: bool = False
    location: str = ""
    link: str = ""
    calendar_name: str = field(default="", compare=False)
    color: str = field(default="#7C9CBF", compare=False)
