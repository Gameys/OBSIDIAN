"""UI integration tests (offscreen Qt)."""
from datetime import timedelta

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture
def window(qapp, ctx, monkeypatch):
    import obsidian.ui.onboarding as onboarding
    monkeypatch.setattr(onboarding, "create_desktop_shortcut", lambda: None)
    from obsidian.ui.hub import Hub
    from obsidian.ui.main_window import MainWindow
    hub = Hub(ctx)
    win = MainWindow(ctx, hub)
    win.show()
    qapp.processEvents()
    yield win
    win._quitting = True
    win.close()
    if win.tray:
        win.tray.hide()
    # Destroy the window (and its timers) before the test database is closed.
    from PySide6.QtCore import QCoreApplication, QEvent
    win.widget.deleteLater()
    win.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_first_run_onboarding_flow(window, ctx, qapp):
    assert window.onboarding is not None
    ob = window.onboarding
    ob._go(2)
    ob.objective.setText("Launch OBSIDIAN")
    ob.focus_target.setValue(180)
    ob.opt_startup.setChecked(True)
    ob._finish()
    qapp.processEvents()
    assert ctx.settings.get("onboarded") is True
    assert ctx.settings.get("daily_focus_target_minutes") == 180
    assert ctx.startup.is_enabled()
    assert ctx.goals.primary().title == "Launch OBSIDIAN"
    assert window.onboarding is None and window.current_page() == "dashboard"


def _skip_onboarding(window, ctx, qapp):
    ctx.settings.set("onboarded", True)
    window._onboarding_done()
    qapp.processEvents()


def test_all_pages_render(window, ctx, qapp):
    _skip_onboarding(window, ctx, qapp)
    for key in window.page_widgets:
        window.navigate(key)
        qapp.processEvents()
        assert window.current_page() == key
        assert not window.page_widgets[key]._dirty


def test_dashboard_quick_add_and_objective(window, ctx, qapp):
    _skip_onboarding(window, ctx, qapp)
    dash = window.page_widgets["dashboard"]
    dash.quick.setText("Call the bank")
    dash.quick.returnPressed.emit()
    qapp.processEvents()
    assert [t.title for t in ctx.tasks.outstanding()] == ["Call the bank"]
    assert ctx.tasks.outstanding()[0].due_date is not None
    dash.quick.setText("   ")
    dash.quick.returnPressed.emit()  # rejected with a toast, no crash
    assert len(ctx.tasks.all()) == 1

    dash.obj_edit.setText("Finish the report")
    dash.obj_edit.editingFinished.emit()
    assert ctx.goals.primary().title == "Finish the report"
    dash.obj_check.click()
    assert ctx.goals.primary().completed
    qapp.processEvents()
    assert "100%" in dash.ring.text or dash.ring._value > 0


def test_tasks_page_filters_and_add(window, ctx, qapp):
    _skip_onboarding(window, ctx, qapp)
    window.navigate("tasks")
    page = window.page_widgets["tasks"]
    page.title.setText("Write tests")
    page.due_mode.setCurrentIndex(1)  # Today
    page._add()
    from obsidian.core.timeutil import local_today
    ctx.tasks.create("Old", due=local_today() - timedelta(days=3))
    qapp.processEvents()
    page.filter.select("overdue")
    qapp.processEvents()
    from obsidian.ui.rows import TaskRow
    rows = [page.items.itemAt(i).widget() for i in range(page.items.count())]
    assert [r.task.title for r in rows if isinstance(r, TaskRow)] == ["Old"]
    page.search.setText("write")
    page.filter.select("all")
    qapp.processEvents()
    rows = [page.items.itemAt(i).widget() for i in range(page.items.count())]
    assert [r.task.title for r in rows if isinstance(r, TaskRow)] == ["Write tests"]


def test_task_dialog_validation(qapp, ctx):
    from obsidian.ui.rows import TaskDialog
    dlg = TaskDialog(ctx)
    dlg.title.setText("")
    dlg._save()
    assert not dlg.error.isHidden() and ctx.tasks.all() == []
    dlg.title.setText("Valid")
    dlg.has_due.setChecked(True)
    dlg.priority.select("3")
    dlg._save()
    task = ctx.tasks.all()[0]
    assert task.title == "Valid" and task.priority == 3 and task.due_date is not None
    edit = TaskDialog(ctx, task=task)
    edit.title.setText("Renamed")
    edit.has_due.setChecked(False)
    edit._save()
    assert ctx.tasks.get(task.id).title == "Renamed" and ctx.tasks.get(task.id).due_date is None


def test_focus_controls(window, ctx, qapp):
    _skip_onboarding(window, ctx, qapp)
    window.navigate("focus")
    page = window.page_widgets["focus"]
    page.start_btn.click()
    assert ctx.focus.running and page.start_btn.text() == "Pause"
    page.start_btn.click()
    assert not ctx.focus.running and page.start_btn.text() in ("Resume", "Start")
    page.durations[page.engine.phase].spins[1].setValue(50)
    assert ctx.settings.get("focus_seconds") == 50 * 60
    page.phases.select("short_break")
    assert ctx.focus.phase.value == "short_break"


def test_focus_ticking_sound_tracks_focus_session(window, ctx, qapp):
    from PySide6.QtMultimedia import QMediaPlayer
    from obsidian.services.focus import Phase

    sounds = []

    class FakePlayer:
        state = QMediaPlayer.PlaybackState.StoppedState

        def playbackState(self):
            return self.state

        def play(self):
            sounds.append("play")
            self.state = QMediaPlayer.PlaybackState.PlayingState

        def pause(self):
            sounds.append("pause")
            self.state = QMediaPlayer.PlaybackState.PausedState

        def stop(self):
            sounds.append("stop")
            self.state = QMediaPlayer.PlaybackState.StoppedState

    window.hub.focus._tick_player = FakePlayer()
    ctx.focus.start()
    ctx.focus.pause()
    ctx.focus.start()
    ctx.focus.reset()
    ctx.focus.select_phase(Phase.SHORT_BREAK)
    ctx.focus.start()

    assert sounds == ["play", "pause", "play", "stop", "stop", "stop"]


def test_close_hides_to_tray_and_window_prefs(window, ctx, qapp):
    _skip_onboarding(window, ctx, qapp)
    if window.tray is None:
        pytest.skip("no system tray on this platform")
    window.close()
    qapp.processEvents()
    assert not window.isVisible()
    assert QApplication.instance() is not None
    window.show_and_raise()
    ctx.settings.set("always_on_top", True)
    assert window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    ctx.settings.set("always_on_top", False)
    assert not window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    window.move(120, 90)
    window._save_geometry()
    assert ctx.settings.get("window_geometry")


def test_sync_controller_backoff(qapp, ctx):
    from obsidian.services.calendar_sync import ProviderResult, SyncReport
    from obsidian.ui.controllers import SyncController
    sc = SyncController(ctx)
    states = []
    sc.status_changed.connect(lambda s, t: states.append(s))
    sc._done(SyncReport({"google": ProviderResult("offline", "x")}))
    assert sc.state == "offline" and sc.timer.interval() == 30_000
    sc._done(SyncReport({"google": ProviderResult("offline", "x")}))
    assert sc.timer.interval() == 60_000
    sc._done(SyncReport({"google": ProviderResult("ok")}))
    assert sc.state == "ok" and sc.timer.interval() == 300_000
    sc._done(SyncReport({"google": ProviderResult("auth", "Please reconnect")}))
    assert sc.state == "auth" and sc.timer.interval() == 300_000
    sc.timer.stop()


def test_sync_runs_in_background_and_updates_cache(qapp, ctx):
    """End-to-end: SyncController → worker thread → CalendarSyncService → cache → signal on UI thread."""
    import time
    from tests.test_calendar import FakeProvider
    from obsidian.services.calendar_sync import CalendarSyncService
    from obsidian.storage.repositories import CalendarRepository
    from obsidian.ui.controllers import SyncController
    provider = FakeProvider()
    ctx.calendar = CalendarSyncService(CalendarRepository(ctx.db), [provider])
    ctx.google.is_connected = lambda: True
    sc = SyncController(ctx)
    reports = []
    sc.finished.connect(reports.append)
    sc.sync_now()
    deadline = time.time() + 10
    while not reports and time.time() < deadline:
        qapp.processEvents()
        time.sleep(0.02)
    assert reports and reports[0].ok
    assert len(ctx.calendar.upcoming()) == 2
    sc.timer.stop()
