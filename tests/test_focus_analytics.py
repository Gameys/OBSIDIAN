from datetime import timedelta

import pytest

from obsidian.core.timeutil import local_today, now_utc
from obsidian.services.focus import Phase, PomodoroEngine
from obsidian.storage.repositories import FocusRepository


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def advance(self, seconds):
        self.t += seconds


@pytest.fixture
def engine(ctx):
    clock = Clock()
    ctx.settings.set("focus_minutes", 25)
    ctx.settings.set("short_break_minutes", 5)
    ctx.settings.set("long_break_minutes", 15)
    ctx.settings.set("sessions_before_long_break", 2)
    eng = PomodoroEngine(FocusRepository(ctx.db), ctx.settings, clock=clock)
    eng.clock = clock
    return eng


def test_start_pause_resume(engine):
    engine.start()
    engine.clock.advance(60)
    assert engine.remaining() == pytest.approx(24 * 60)
    engine.pause()
    engine.clock.advance(600)  # paused time doesn't count
    assert engine.remaining() == pytest.approx(24 * 60)
    engine.start()
    engine.clock.advance(30)
    assert engine.remaining() == pytest.approx(24 * 60 - 30)


def test_full_cycle_records_sessions_and_notifies(engine, ctx):
    finished = []
    engine.phase_completed.connect(lambda a, b: finished.append((a, b)))
    engine.start()
    engine.clock.advance(25 * 60)
    assert engine.tick() == Phase.FOCUS
    assert engine.phase == Phase.SHORT_BREAK and engine.running  # auto_start_breaks default
    engine.clock.advance(5 * 60)
    assert engine.tick() == Phase.SHORT_BREAK
    assert engine.phase == Phase.FOCUS and not engine.running  # auto_start_focus default off
    engine.start()
    engine.clock.advance(25 * 60)
    engine.tick()
    assert engine.phase == Phase.LONG_BREAK  # after 2 sessions
    engine.clock.advance(15 * 60)
    engine.tick()
    assert engine.phase == Phase.FOCUS and engine.cycle_position == 0
    assert [f[0] for f in finished] == [Phase.FOCUS, Phase.SHORT_BREAK, Phase.FOCUS, Phase.LONG_BREAK]
    today = local_today()
    focus = FocusRepository(ctx.db).between(today, today)
    assert len(focus) == 2 and all(s.completed for s in focus)
    assert sum(s.actual_seconds for s in focus) == 50 * 60


def test_reset_records_partial_focus(engine, ctx):
    engine.start()
    engine.clock.advance(10 * 60)
    engine.reset()
    assert not engine.running and engine.remaining() == 25 * 60
    sessions = FocusRepository(ctx.db).all_focus()
    assert len(sessions) == 1 and not sessions[0].completed and sessions[0].actual_seconds == 600
    engine.start()
    engine.clock.advance(20)  # under a minute: not recorded
    engine.reset()
    assert len(FocusRepository(ctx.db).all_focus()) == 1


def test_custom_duration_applies_when_idle(engine, ctx):
    ctx.settings.set("focus_minutes", 50)
    assert engine.remaining() == 50 * 60
    engine.start()
    ctx.settings.set("focus_minutes", 10)  # running: unchanged
    assert engine.snapshot().duration == 50 * 60


def test_skip_moves_to_break_without_counting(engine):
    engine.start()
    engine.clock.advance(120)
    engine.skip()
    assert engine.phase == Phase.SHORT_BREAK and engine.cycle_position == 0 and not engine.running


def test_analytics(ctx):
    repo = FocusRepository(ctx.db)
    today = local_today()
    now = now_utc()
    repo.add("focus", now, now, 1500, 1500, True, today)
    repo.add("focus", now, now, 1500, 600, False, today)
    repo.add("focus", now, now, 1500, 1500, True, today - timedelta(days=1))
    repo.add("short_break", now, now, 300, 300, True, today)
    t = ctx.tasks.create("a")
    ctx.tasks.set_completed(t.id, True)
    hist = ctx.analytics.history(7)
    assert hist[-1].focus_minutes == 35 and hist[-1].sessions == 2 and hist[-1].tasks_completed == 1
    assert hist[-2].focus_minutes == 25
    stats = ctx.analytics.focus_stats()
    assert stats.total_sessions == 3 and stats.completed_sessions == 2
    assert stats.focus_day_streak == 2 and stats.longest_minutes == 25
    assert stats.completion_rate == pytest.approx(2 / 3)
    assert ctx.analytics.focus_minutes_on(today) == 35
    ctx.settings.set("daily_focus_target_minutes", 70)
    ctx.settings.set("daily_task_target", 2)
    p = ctx.analytics.daily_progress()
    assert p["focus"] == pytest.approx(0.5) and p["tasks"] == pytest.approx(0.5)
    assert p["overall"] == pytest.approx(0.5)  # no goals today -> average of two parts
    g = ctx.goals.add("goal")
    ctx.goals.set_completed(g.id, True)
    assert ctx.analytics.daily_progress()["overall"] == pytest.approx(2 / 3)
