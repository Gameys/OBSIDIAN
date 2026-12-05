"""Pomodoro engine. Pure Python with an injectable clock; the UI drives ``tick()`` from a timer.

Time is measured with a monotonic clock, so changing the system clock never corrupts a session.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Callable

from obsidian.core.observable import Observable
from obsidian.core.timeutil import local_today, now_utc
from obsidian.services.settings import SECONDS_KEYS, SettingsService
from obsidian.storage.repositories import FocusRepository

MIN_RECORDED_SECONDS = 60  # partial focus shorter than this is not worth recording


class Phase(str, Enum):
    FOCUS = "focus"
    SHORT_BREAK = "short_break"
    LONG_BREAK = "long_break"

    @property
    def label(self) -> str:
        return {"focus": "Focus", "short_break": "Short break", "long_break": "Long break"}[self.value]


@dataclass
class FocusSnapshot:
    phase: Phase
    running: bool
    remaining: float
    duration: int
    cycle_position: int  # focus sessions completed in the current cycle
    cycle_length: int

    @property
    def progress(self) -> float:
        return 1 - self.remaining / self.duration if self.duration else 0.0

    @property
    def started(self) -> bool:
        return self.remaining < self.duration


PHASE_SECONDS_KEYS = {"focus": "focus_seconds", "short_break": "short_break_seconds",
                      "long_break": "long_break_seconds"}


def phase_seconds(settings: SettingsService, phase: "Phase") -> int:
    """Configured length of a phase, in seconds."""
    return int(settings.get(PHASE_SECONDS_KEYS[Phase(phase).value]))


class PomodoroEngine:
    def __init__(self, repo: FocusRepository, settings: SettingsService,
                 clock: Callable[[], float] = time.monotonic,
                 wall_clock: Callable[[], datetime] = now_utc,
                 label: Callable[[], int | None] | None = None) -> None:
        self.repo = repo
        self._label = label or (lambda: None)  # which focus label to log the session under
        self.settings = settings
        self._clock = clock
        self._wall = wall_clock
        self.changed = Observable()          # emits FocusSnapshot
        self.phase_completed = Observable()  # emits (finished: Phase, next: Phase)
        self.session_recorded = Observable()
        self.phase = Phase.FOCUS
        self.running = False
        self.cycle_position = 0
        self._duration = self._duration_for(self.phase)
        self._accumulated = 0.0
        self._run_started: float | None = None
        self._phase_started_wall: datetime | None = None
        settings.changed.connect(self._on_setting)

    # ---- configuration ----------------------------------------------------
    def _duration_for(self, phase: Phase) -> int:
        return phase_seconds(self.settings, phase)

    @property
    def cycle_length(self) -> int:
        return int(self.settings.get("sessions_before_long_break"))

    def _on_setting(self, key: str, _value) -> None:
        # New durations apply immediately to a phase that hasn't started yet.
        if key in SECONDS_KEYS and not self.running and self.elapsed() == 0:
            self._duration = self._duration_for(self.phase)
            self._emit()

    # ---- state ------------------------------------------------------------
    def elapsed(self) -> float:
        extra = self._clock() - self._run_started if self.running and self._run_started is not None else 0
        return self._accumulated + extra

    def remaining(self) -> float:
        return max(0.0, self._duration - self.elapsed())

    def snapshot(self) -> FocusSnapshot:
        return FocusSnapshot(self.phase, self.running, self.remaining(), self._duration,
                             self.cycle_position, self.cycle_length)

    def _emit(self) -> None:
        self.changed.emit(self.snapshot())

    # ---- controls ---------------------------------------------------------
    def start(self) -> None:
        if self.running:
            return
        if self._phase_started_wall is None:
            self._phase_started_wall = self._wall()
        self._run_started = self._clock()
        self.running = True
        self._emit()

    def pause(self) -> None:
        if not self.running:
            return
        self._accumulated = self.elapsed()
        self._run_started = None
        self.running = False
        self._emit()

    def toggle(self) -> None:
        self.pause() if self.running else self.start()

    def reset(self) -> None:
        """Stop and rewind the current phase. Partial focus time is recorded as interrupted."""
        self._record_partial()
        self._restart_phase(self.phase, autostart=False)

    def skip(self) -> None:
        """End the current phase early and move on to the next one."""
        self._record_partial()
        self._advance(completed=False)

    def select_phase(self, phase: Phase) -> None:
        if phase == self.phase and self.elapsed() == 0:
            return
        self._record_partial()
        self._restart_phase(phase, autostart=False)

    def tick(self) -> Phase | None:
        """Call periodically. Returns the phase that just finished, if any."""
        if self.running and self.remaining() <= 0:
            finished = self.phase
            self._record(completed=True, actual=self._duration)
            self._advance(completed=True)
            return finished
        return None

    # ---- internals ----------------------------------------------------------
    def _restart_phase(self, phase: Phase, autostart: bool) -> None:
        self.phase = phase
        self._duration = self._duration_for(phase)
        self._accumulated = 0.0
        self._run_started = None
        self.running = False
        self._phase_started_wall = None
        if autostart:
            self.start()
        else:
            self._emit()

    def _advance(self, completed: bool) -> None:
        finished = self.phase
        if finished == Phase.FOCUS:
            if completed:
                self.cycle_position += 1
            if completed and self.cycle_position >= self.cycle_length:
                nxt = Phase.LONG_BREAK
            else:
                nxt = Phase.SHORT_BREAK
            autostart = completed and bool(self.settings.get("auto_start_breaks"))
        else:
            if finished == Phase.LONG_BREAK:
                self.cycle_position = 0
            nxt = Phase.FOCUS
            autostart = completed and bool(self.settings.get("auto_start_focus"))
        self._restart_phase(nxt, autostart)
        if completed:
            self.phase_completed.emit(finished, nxt)

    def _record_partial(self) -> None:
        elapsed = int(self.elapsed())
        if self.phase == Phase.FOCUS and elapsed >= MIN_RECORDED_SECONDS:
            self._record(completed=False, actual=elapsed)

    def _record(self, completed: bool, actual: int) -> None:
        ended = self._wall()
        started = self._phase_started_wall or ended
        label_id = self._label() if self.phase == Phase.FOCUS else None
        self.repo.add(self.phase.value, started, ended, self._duration, int(actual), completed,
                      local_today(), label_id)
        self.session_recorded.emit()
