"""Exact focus/break lengths: hours, minutes and seconds."""
from __future__ import annotations

import pytest

from obsidian.core.timeutil import clock_text, duration_text
from obsidian.core.validation import ValidationError
from obsidian.services.focus import Phase, phase_seconds
from obsidian.services.settings import MAX_DURATION_SECONDS


def test_clock_and_duration_text():
    assert clock_text(25 * 60) == "25:00"
    assert clock_text(59.6) == "01:00"
    assert clock_text(3600) == "1:00:00"
    assert clock_text(12 * 3600 + 34 * 60 + 5) == "12:34:05"
    assert duration_text(1500) == "25 min"
    assert duration_text(5400) == "1 h 30 min"
    assert duration_text(45) == "45 s"
    assert duration_text(7510) == "2 h 5 min 10 s"


def test_seconds_fall_back_to_old_minute_settings(ctx):
    ctx.settings.repo.set("focus_minutes", 50)  # a value saved by an older version
    assert ctx.settings.get("focus_seconds") == 3000
    assert phase_seconds(ctx.settings, Phase.SHORT_BREAK) == 300


def test_minute_setting_also_sets_exact_length(ctx):
    ctx.settings.set("focus_seconds", 1530)
    ctx.settings.set("focus_minutes", 40)
    assert ctx.settings.get("focus_seconds") == 2400


def test_duration_limits(ctx):
    ctx.settings.set("focus_seconds", MAX_DURATION_SECONDS)
    assert ctx.settings.get("focus_seconds") == 99 * 3600 + 59 * 60 + 59
    for bad in (0, -5, MAX_DURATION_SECONDS + 1, "abc"):
        with pytest.raises(ValidationError):
            ctx.settings.set("focus_seconds", bad)


def test_engine_runs_long_exact_sessions(ctx):
    ctx.settings.set("focus_seconds", 5 * 3600 + 30 * 60 + 15)
    assert ctx.focus.snapshot().duration == 19815
    ctx.settings.set("long_break_seconds", 90)
    ctx.focus.select_phase(Phase.LONG_BREAK)
    assert ctx.focus.remaining() == 90
