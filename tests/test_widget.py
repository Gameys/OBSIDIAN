"""Desktop widget tests."""
import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402

from tests.test_ui import qapp, window  # noqa: E402,F401  (fixtures)


def _ready(window, ctx, qapp):
    ctx.settings.set("onboarded", True)
    window._onboarding_done()
    qapp.processEvents()


def test_widget_toggle_via_setting_and_tray(window, ctx, qapp):
    _ready(window, ctx, qapp)
    w = window.widget
    assert not w.isVisible()
    ctx.settings.set("widget_enabled", True)
    qapp.processEvents()
    assert w.isVisible()
    if window.tray:
        assert window.tray_widget.isChecked()
        window.tray_widget.setChecked(False)
        assert ctx.settings.get("widget_enabled") is False and not w.isVisible()
    ctx.settings.set("widget_enabled", False)
    assert not w.isVisible()


def test_widget_shows_objective_focus_and_event(window, ctx, qapp):
    _ready(window, ctx, qapp)
    from datetime import timedelta
    from obsidian.core.models import CalendarEvent, CalendarInfo
    from obsidian.core.timeutil import now_utc
    from obsidian.storage.repositories import CalendarRepository
    repo = CalendarRepository(ctx.db)
    repo.upsert_calendars("google", [CalendarInfo("google", "c", "Work", "#8FA6C8")])
    start = now_utc() + timedelta(minutes=40)
    repo.replace_events("google", "c", "2000-01-01T00:00:00Z", "2100-01-01T00:00:00Z",
                        [CalendarEvent("google", "c", "e", "Design review", start, start + timedelta(hours=1))])
    ctx.goals.set_primary_objective("Ship the widget")
    ctx.settings.set("widget_enabled", True)
    w = window.widget
    w.refresh()
    assert w.obj_text.text() == "Ship the widget"
    assert w.event_title.text() == "Design review" and w.event_count.text().startswith("in ")

    w.obj_check.click()
    assert ctx.goals.primary().completed
    w.focus_btn.click()
    assert ctx.focus.running
    qapp.processEvents()
    w.focus_btn.click()
    assert not ctx.focus.running
    assert "paused" in w.focus_phase.text() or w.focus_phase.text() == "Focus"
    ctx.settings.set("widget_enabled", False)


def test_widget_position_and_layer(window, ctx, qapp):
    _ready(window, ctx, qapp)
    w = window.widget
    ctx.settings.set("widget_enabled", True)
    w.move(200, 150)
    w._save_position()
    assert ctx.settings.get("widget_position") == [200, 150]
    ctx.settings.set("widget_enabled", False)
    ctx.settings.set("widget_enabled", True)
    assert (w.x(), w.y()) == (200, 150)  # restored
    assert w.windowFlags() & Qt.WindowType.WindowStaysOnBottomHint
    ctx.settings.set("widget_on_top", True)
    assert w.windowFlags() & Qt.WindowType.WindowStaysOnTopHint and w.isVisible()
    assert w.windowFlags() & Qt.WindowType.Tool  # no taskbar button
    w.reset_position()
    assert ctx.settings.get("widget_position") != [200, 150]
    ctx.settings.set("widget_enabled", False)


def test_widget_ignores_offscreen_saved_position(window, ctx, qapp):
    _ready(window, ctx, qapp)
    ctx.settings.set("widget_position", [-50000, -50000])  # monitor that no longer exists
    ctx.settings.set("widget_enabled", True)
    w = window.widget
    assert w.x() > -10000 and w.y() > -10000
    ctx.settings.set("widget_enabled", False)
