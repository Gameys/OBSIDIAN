"""Separate focus/goals graphs, the daily focus goal editor, and the session length control."""
from PySide6.QtCore import Qt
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
    from PySide6.QtTest import QTest
    from obsidian.services.focus import Phase
    _ready(window, ctx, qapp)
    window.navigate("focus")
    page = window.page_widgets["focus"]
    assert page.face.currentIndex() == 0  # idle: the big H:M:S editor is shown
    assert [f.value() for f in page.editor.fields] == [0, 25, 0]
    hours, minutes, secs = page.editor.fields
    for field, text in ((hours, "2"), (minutes, "15"), (secs, "30")):
        field.setFocus()
        field.selectAll()
        QTest.keyClicks(field, text)
    assert ctx.settings.get("focus_seconds") == 2 * 3600 + 15 * 60 + 30  # any length, to the second
    assert ctx.focus.remaining() == 8130  # idle timer picks it up immediately
    assert page.durations[Phase.FOCUS].seconds() == 8130  # timer settings card stays in sync
    QTest.keyClick(hours, Qt.Key.Key_Up)
    assert ctx.settings.get("focus_seconds") == 3 * 3600 + 15 * 60 + 30
    preset = next(b for b in page.preset_buttons if b.property("seconds") == 45 * 60)
    preset.click()
    assert ctx.settings.get("focus_seconds") == 2700 and page.editor.seconds() == 2700
    assert preset.isChecked() and preset.text() == "45m"
    assert any(b.text() == "2h" for b in page.preset_buttons)

    page.phases.select("short_break")  # the editor now edits the selected phase
    qapp.processEvents()
    assert page.editor.seconds() == ctx.settings.get("short_break_seconds") == 300
    secs.setFocus()
    secs.selectAll()
    QTest.keyClicks(secs, "45")
    assert ctx.settings.get("short_break_seconds") == 345 and ctx.settings.get("focus_seconds") == 2700


def test_zero_duration_is_not_saved(window, ctx, qapp):
    from PySide6.QtTest import QTest
    _ready(window, ctx, qapp)
    page = window.page_widgets["focus"]
    minutes = page.editor.minutes
    minutes.setFocus()
    minutes.selectAll()
    QTest.keyClicks(minutes, "0")
    assert page.editor.seconds() == 0
    assert ctx.settings.get("focus_seconds") == 25 * 60  # last good length kept
    assert not page.start_btn.isEnabled()
    page._toggle()
    assert not ctx.focus.running


def test_running_shows_ring_with_hours(window, ctx, qapp):
    _ready(window, ctx, qapp)
    page = window.page_widgets["focus"]
    ctx.settings.set("focus_seconds", 3 * 3600 + 5)
    page.start_btn.click()
    qapp.processEvents()
    assert page.face.currentIndex() == 1 and not page.preset_row.isVisible()
    h, m, s = (f.value() for f in page.countdown.fields)  # the big digits count down
    assert (h, m) == (3, 0) and s in (4, 5)
    assert page.run_caption.text() == "Focus"
    page.start_btn.click()  # pause
    qapp.processEvents()
    assert page.run_caption.text() == "Focus · paused" and page.face.currentIndex() == 1
    ctx.focus.reset()
    qapp.processEvents()
    assert page.face.currentIndex() == 0


def test_length_change_while_running_applies_next_session(window, ctx, qapp):
    from obsidian.services.focus import Phase
    _ready(window, ctx, qapp)
    page = window.page_widgets["focus"]
    ctx.focus.start()
    page.durations[Phase.FOCUS].spins[1].setValue(50)
    assert ctx.settings.get("focus_seconds") == 50 * 60
    assert ctx.focus.snapshot().duration == 25 * 60  # current session unchanged
    ctx.focus.reset()
    assert ctx.focus.snapshot().duration == 50 * 60
