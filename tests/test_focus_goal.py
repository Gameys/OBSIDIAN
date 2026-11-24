"""Separate focus/goals graphs, the daily focus goal editor, and the session length control."""
from tests.test_ui import window  # noqa: F401  (fixture)


def _ready(window, ctx, qapp):
    ctx.settings.set("onboarded", True)
    window._onboarding_done()
    qapp.processEvents()


def test_analytics_has_separate_focus_and_goals_graphs(window, ctx, qapp):
    _ready(window, ctx, qapp)
    page = window.page_widgets["analytics"]
    assert page.focus_activity.metric_key == "focus" and page.focus_activity.switch is None
    assert page.goals_activity.metric_key == "goals" and page.goals_activity.switch is None
    assert page.focus_activity.goal_spin is not None and page.goals_activity.goal_spin is None


def test_daily_goal_editor_sets_target_everywhere(window, ctx, qapp):
    _ready(window, ctx, qapp)
    analytics = window.page_widgets["analytics"].focus_activity
    focus_card = window.page_widgets["focus"].activity
    analytics.goal_spin.setValue(90)
    assert ctx.settings.get("daily_focus_target_minutes") == 90
    assert focus_card.goal_spin.value() == 90  # other editors follow
    assert "goal of 1h 30m met on" in analytics.stats.text()
    # the target drives the heatmap shading
    from obsidian.core.timeutil import local_today, now_utc
    from obsidian.storage.repositories import FocusRepository
    FocusRepository(ctx.db).add("focus", now_utc(), now_utc(), 2700, 2700, True, local_today())
    window.hub.focus_sessions_changed.emit()
    today = analytics.summary.days[-1]
    assert today.focus_score == 0.5  # 45 of 90 minutes


def test_session_length_typed_and_presets(window, ctx, qapp):
    _ready(window, ctx, qapp)
    window.navigate("focus")
    page = window.page_widgets["focus"]
    page.length_spin.setValue(37)  # any custom time
    assert ctx.settings.get("focus_minutes") == 37
    assert ctx.focus.remaining() == 37 * 60  # idle timer picks it up immediately
    assert page.spins["focus_minutes"].value() == 37  # timer settings card stays in sync
    preset = next(b for b in page.preset_buttons if b.property("minutes") == 45)
    preset.click()
    assert ctx.settings.get("focus_minutes") == 45 and page.length_spin.value() == 45
    assert preset.isChecked()

    page.phases.select("short_break")  # length now edits the selected phase
    qapp.processEvents()
    assert page.length_spin.value() == ctx.settings.get("short_break_minutes")
    page.length_spin.setValue(8)
    assert ctx.settings.get("short_break_minutes") == 8 and ctx.settings.get("focus_minutes") == 45


def test_length_change_while_running_applies_next_session(window, ctx, qapp):
    _ready(window, ctx, qapp)
    page = window.page_widgets["focus"]
    ctx.focus.start()
    page.length_spin.setValue(50)
    assert ctx.settings.get("focus_minutes") == 50
    assert ctx.focus.snapshot().duration == 25 * 60  # current session unchanged
    ctx.focus.reset()
    assert ctx.focus.snapshot().duration == 50 * 60
