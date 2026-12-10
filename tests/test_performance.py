"""Startup performance guards: no accidental windows, lazy pages, timing summary."""
from __future__ import annotations

import time

from PySide6.QtWidgets import QApplication, QLabel

from obsidian import startup_timing
from obsidian.ui.widgets import SettingRow
from tests.test_ui import window  # noqa: F401  (fixture)


def _stray_windows(qapp, allowed=()) -> list:
    return [w for w in qapp.topLevelWidgets()
            if w.isVisible() and w not in allowed and type(w).__name__ not in ("MainWindow", "DesktopWidget", "Toast")]


def test_setting_rows_never_open_their_own_windows(qapp):
    before = set(_stray_windows(qapp))
    rows = [SettingRow("Title", "A description", QLabel("x")), SettingRow("Title", "", QLabel("y"))]
    qapp.processEvents()
    assert set(_stray_windows(qapp)) - before == set()  # used to open one OS window per description
    assert rows[1].description_label.isHidden() and not rows[0].description_label.isHidden()


def test_building_the_window_opens_no_stray_windows(window, qapp):
    qapp.processEvents()
    assert _stray_windows(qapp) == []


def test_pages_are_built_lazily_then_in_the_background(window, ctx, qapp):
    ctx.settings.set("onboarded", True)
    window._onboarding_done()  # navigation is disabled while the welcome screen shows
    pages = window.page_widgets
    assert pages.is_built("dashboard")
    assert len(pages) == 7 and "settings" in pages and set(pages) >= {"focus", "analytics"}
    if not pages.is_built("focus"):
        window.navigate("focus")             # opening a page builds it on the spot
        assert pages.is_built("focus") and window.current_page() == "focus"
    deadline = time.monotonic() + 10
    while pages.missing() and time.monotonic() < deadline:
        qapp.processEvents()                 # the rest are built during idle time
        time.sleep(0.01)
    assert pages.missing() == []
    assert window.pages.count() == 7


def test_startup_timing_summary():
    startup_timing._marks.clear()
    startup_timing.mark("python")
    startup_timing.mark("shown")
    text = startup_timing.summary()
    assert text.startswith("python ") and "shown " in text and text.endswith("s")
    startup_timing._marks.clear()


def test_focus_timer_only_runs_during_a_session(window, ctx, qapp):
    controller = window.hub.focus
    assert not controller.timer.isActive()   # idle: no 4-times-a-second polling
    ctx.focus.start()
    assert controller.timer.isActive()
    ctx.focus.pause()
    assert not controller.timer.isActive()
