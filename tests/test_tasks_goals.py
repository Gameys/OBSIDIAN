from datetime import timedelta

import pytest

from obsidian.core.timeutil import local_today
from obsidian.core.validation import ValidationError


def test_task_crud(ctx):
    calls = []
    ctx.tasks.changed.connect(lambda: calls.append(1))
    task = ctx.tasks.create("  Draft   proposal ", notes="n", priority=3, due="2030-01-15")
    assert task.title == "Draft proposal"
    assert task.due_date.isoformat() == "2030-01-15"
    ctx.tasks.update(task.id, "Final proposal", "", 1, None)
    updated = ctx.tasks.get(task.id)
    assert updated.title == "Final proposal" and updated.due_date is None and updated.priority == 1
    ctx.tasks.toggle(task.id)
    assert ctx.tasks.get(task.id).completed
    assert ctx.tasks.get(task.id).completed_at is not None
    assert ctx.tasks.today_summary()["completed_today"] == 1
    ctx.tasks.toggle(task.id)
    assert not ctx.tasks.get(task.id).completed
    ctx.tasks.delete(task.id)
    assert ctx.tasks.get(task.id) is None
    assert len(calls) == 5


@pytest.mark.parametrize("kwargs", [
    {"title": ""},
    {"title": "   "},
    {"title": "x" * 201},
    {"title": "ok", "priority": 9},
    {"title": "ok", "priority": "high"},
    {"title": "ok", "due": "31/12/2030"},
    {"title": 123},
])
def test_task_validation(ctx, kwargs):
    with pytest.raises(ValidationError):
        ctx.tasks.create(**kwargs)


def test_control_characters_stripped(ctx):
    assert ctx.tasks.create("Hello\x00\x07 world").title == "Hello world"


def test_overdue_summary(ctx):
    ctx.tasks.create("late", due=local_today() - timedelta(days=2))
    ctx.tasks.create("today", due=local_today())
    s = ctx.tasks.today_summary()
    assert s["overdue"] == 1 and s["due_today"] == 1 and s["outstanding"] == 2


def test_goals_primary_and_history(ctx):
    g1 = ctx.goals.add("First")
    g2 = ctx.goals.add("Second")
    assert ctx.goals.primary().id == g1.id  # first objective becomes primary
    ctx.goals.make_primary(g2.id)
    assert ctx.goals.primary().id == g2.id
    ctx.goals.toggle(g2.id)
    hist = ctx.goals.history(7)
    assert len(hist) == 7 and hist[-1].day == local_today()
    assert hist[-1].total == 2 and hist[-1].completed == 1 and hist[-1].primary_done
    assert ctx.goals.streak() == 1
    ctx.goals.delete(g2.id)
    assert ctx.goals.primary().id == g1.id  # primary promoted after deletion


def test_set_primary_objective_replaces_text(ctx):
    ctx.goals.set_primary_objective("Old")
    ctx.goals.set_primary_objective("New")
    goals = ctx.goals.for_day()
    assert [g.title for g in goals] == ["New"] and goals[0].is_primary


def test_streak_and_carry_over(ctx):
    today = local_today()
    for i in range(1, 4):
        g = ctx.goals.add(f"day{i}", day=today - timedelta(days=i))
        ctx.goals.set_completed(g.id, True)
    ctx.goals.add("unfinished", day=today - timedelta(days=1))
    assert ctx.goals.streak() == 3  # today not yet done doesn't break the streak
    assert ctx.goals.carry_over_unfinished(today - timedelta(days=1)) == 1
    assert ctx.goals.primary().title == "unfinished"


def test_goal_limit(ctx):
    for i in range(20):
        ctx.goals.add(f"g{i}")
    with pytest.raises(ValidationError):
        ctx.goals.add("one too many")


def test_settings_validation(ctx):
    with pytest.raises(ValidationError):
        ctx.settings.set("focus_minutes", 0)
    with pytest.raises(ValidationError):
        ctx.settings.set("focus_minutes", "abc")
    ctx.settings.set("focus_minutes", "45")
    assert ctx.settings.get("focus_minutes") == 45
