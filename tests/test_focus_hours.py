"""'When you focus': weekday x hour distribution of focus time."""
from datetime import datetime, timedelta

import pytest

from obsidian.core.timeutil import local_today
from obsidian.storage.repositories import FocusRepository
from tests.test_ui import window  # noqa: F401  (fixture)


def add(ctx, start_local: datetime, minutes: int):
    end = start_local + timedelta(minutes=minutes)
    FocusRepository(ctx.db).add("focus", start_local, end, minutes * 60, minutes * 60, True, end.date())


def local(day, hour, minute=0):
    return datetime.combine(day, datetime.min.time()).replace(hour=hour, minute=minute).astimezone()


def test_minutes_land_in_the_right_hours(ctx):
    today = local_today()
    add(ctx, local(today, 10, 40), 40)                      # 20 min at 10:00, 20 at 11:00
    add(ctx, local(today, 9), 25)                           # 25 at 09:00
    grid = ctx.analytics.focus_by_hour(30)
    wd = today.weekday()
    assert grid[wd][10] == pytest.approx(20) and grid[wd][11] == pytest.approx(20)
    assert grid[wd][9] == pytest.approx(25)
    assert sum(map(sum, grid)) == pytest.approx(65)


def test_midnight_crossing_splits_across_days(ctx):
    yesterday = local_today() - timedelta(days=1)
    add(ctx, local(yesterday, 23, 30), 60)                  # 30 min late yesterday, 30 min early today
    grid = ctx.analytics.focus_by_hour(30)
    assert grid[yesterday.weekday()][23] == pytest.approx(30)
    assert grid[local_today().weekday()][0] == pytest.approx(30)


def test_range_limits_sessions(ctx):
    old = local_today() - timedelta(days=60)
    add(ctx, local(old, 8), 50)
    assert sum(map(sum, ctx.analytics.focus_by_hour(30))) == 0
    assert sum(map(sum, ctx.analytics.focus_by_hour(90))) == pytest.approx(50)


def test_card_views_and_summary(window, ctx, qapp):
    ctx.settings.set("onboarded", True)
    window._onboarding_done()
    today = local_today()
    for i in range(3):
        add(ctx, local(today - timedelta(days=i), 10), 50)
    add(ctx, local(today, 21), 20)
    window.hub.focus_sessions_changed.emit()
    window.navigate("analytics")
    qapp.processEvents()
    card = window.page_widgets["analytics"].focus_hours
    assert "10:00–11:00" in card.summary.text()
    assert card.stack.currentWidget() is card.heatmap
    card.view.select("graph")
    assert card.stack.currentWidget() is card.chart
    assert card.chart.values[10] == pytest.approx(150) and card.chart.values[21] == pytest.approx(20)
    card.range.select("30")
    card.view.select("heat")
    assert card.heatmap.grid[today.weekday()][10] == pytest.approx(50)
