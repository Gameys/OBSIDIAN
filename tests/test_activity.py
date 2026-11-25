"""Contribution heatmap: scoring, streaks and the widget."""
from datetime import timedelta

import pytest

from obsidian.core.timeutil import local_today, now_utc
from obsidian.services.analytics import activity_level
from obsidian.storage.repositories import FocusRepository


def add_focus(ctx, day, minutes):
    now = now_utc()
    FocusRepository(ctx.db).add("focus", now, now, 1500, int(minutes * 60), True, day)


def test_activity_levels():
    assert [activity_level(s) for s in (0, 0.1, 0.3, 0.6, 0.9, 1.0)] == [0, 1, 2, 3, 4, 4]


def test_activity_covers_whole_weeks_ending_today(ctx):
    s = ctx.analytics.activity(52)
    today = local_today()
    assert s.days[0].day.weekday() == 0  # starts on a Monday
    assert s.days[-1].day == today
    assert len(s.days) == 52 * 7 + today.weekday() + 1


def test_scores_and_streaks(ctx):
    today = local_today()
    ctx.settings.set("daily_focus_target_minutes", 120)
    add_focus(ctx, today - timedelta(days=3), 60)         # focus only: 0.5
    add_focus(ctx, today - timedelta(days=2), 240)        # capped at 1.0
    g = ctx.goals.add("Write", day=today - timedelta(days=1))
    ctx.goals.set_completed(g.id, True)                    # goals only
    ctx.goals.add("Pending", day=today - timedelta(days=1))
    s = ctx.analytics.activity(4)
    by_day = {d.day: d for d in s.days}
    d3, d2, d1, d0 = (by_day[today - timedelta(days=i)] for i in (3, 2, 1, 0))
    # overall = mean(focus, tasks[, objectives if any were set])
    assert d3.focus_score == pytest.approx(0.5) and d3.combined_score == pytest.approx(0.25)
    assert d2.focus_score == 1.0 and d2.goals_score == 0
    assert d1.goals_score == pytest.approx(0.5) and d1.focus_score == 0
    assert d1.combined_score == pytest.approx(0.5 / 3)  # mean of focus 0, tasks 0 and goals 0.5
    assert d0.combined_score == 0
    assert s.active_days == 3 and s.current_streak == 3 and s.longest_streak == 3
    assert s.goals_completed == 1 and s.focus_minutes == pytest.approx(300)
    focus_only = ctx.analytics.activity(4, metric="focus")
    assert focus_only.active_days == 2 and focus_only.current_streak == 0  # yesterday had no focus
    goals_only = ctx.analytics.activity(4, metric="goals")
    assert goals_only.active_days == 1 and goals_only.current_streak == 1


def test_unfinished_goals_alone_are_not_activity(ctx):
    ctx.goals.add("Not done yet")
    s = ctx.analytics.activity(1)
    assert s.days[-1].combined_score == 0 and s.active_days == 0


def test_activity_card_renders_and_reacts(ctx, qapp):
    app = qapp
    from obsidian.ui.activity import ActivityCard, describe
    from obsidian.ui.hub import Hub
    hub = Hub(ctx)
    card = ActivityCard(ctx, hub, "combined", True)
    card.resize(900, 240)
    card.show()
    app.processEvents()
    assert card.stats.text().startswith("0 active days")
    add_focus(ctx, local_today(), 50)
    hub.focus_sessions_changed.emit()
    assert card.stats.text().startswith("1 active days")
    card.switch.select("goals")
    assert "objectives completed" in card.stats.text()
    # click today's cell -> detail line
    card.graph.repaint()
    rect = card.graph._cells[local_today()]
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtCore import QEvent
    ev = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(rect.center()), QPointF(rect.center()),
                     Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    card.graph.mousePressEvent(ev)
    assert card.graph.selected == local_today() and not card.detail.isHidden()
    assert "focus" in card.detail.text()
    assert "no objectives" in describe(card.summary.days[0])
    card.close()
    card.deleteLater()
