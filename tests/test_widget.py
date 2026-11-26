"""Desktop widgets: multiple, resizable, customisable."""
from datetime import timedelta

import pytest
from PySide6.QtCore import Qt

from obsidian.ui import widget as W
from tests.test_ui import window  # noqa: E402,F401  (fixture)


def _ready(window, ctx, qapp):
    ctx.settings.set("onboarded", True)
    window._onboarding_done()
    qapp.processEvents()


def test_config_validation():
    c = W.clean_config({"sections": ["clock", "bogus", "clock", "pep"], "w": 99999, "x": "1", "y": 2,
                        "on_top": 1})
    assert c["sections"] == ["clock", "pep"] and c["w"] == W.MAX_WIDTH
    assert c["x"] is None and c["on_top"] is True and c["id"]
    assert W.clean_config("garbage")["sections"] == W.DEFAULT_SECTIONS
    assert W.clean_config({"sections": []})["sections"] == W.DEFAULT_SECTIONS


def test_migrates_old_single_widget(qapp, ctx):
    from obsidian.ui.hub import Hub
    ctx.settings.set("widget_position", [300, 200])
    ctx.settings.set("widget_on_top", True)
    m = W.WidgetManager(ctx, Hub(ctx), lambda: None)
    assert len(m.widgets) == 1
    cfg = m.first.config
    assert (cfg["x"], cfg["y"], cfg["on_top"]) == (300, 200, True)
    assert cfg["sections"] == W.DEFAULT_SECTIONS


def test_show_hide_add_duplicate_remove(window, ctx, qapp):
    _ready(window, ctx, qapp)
    m = window.widgets
    assert len(m.widgets) == 1 and not m.any_visible()
    ctx.settings.set("widget_enabled", True)
    assert m.first.isVisible()
    second = m.add()
    assert len(m.widgets) == 2 and second.isVisible()
    assert len(ctx.settings.get("desktop_widgets")) == 2  # persisted
    third = m.duplicate(second)
    assert third.config["sections"] == second.config["sections"] and third.config["id"] != second.config["id"]
    m.close_widget(third)
    assert len(m.widgets) == 2 and len(ctx.settings.get("desktop_widgets")) == 2
    m.close_widget(second)
    m.close_widget(m.first)  # the last one is hidden, not deleted
    assert len(m.widgets) == 1 and ctx.settings.get("widget_enabled") is False and not m.any_visible()


def test_sections_follow_config_and_order(window, ctx, qapp):
    _ready(window, ctx, qapp)
    ctx.settings.set("widget_enabled", True)
    w = window.widgets.first
    w.apply_config({"sections": ["pep", "tasks", "clock", "upcoming", "stats"]})
    assert list(w.sections) == ["pep", "tasks", "clock", "upcoming", "stats"]
    order = [w.body.itemAt(i).widget() for i in range(w.body.count()) if w.body.itemAt(i).widget()]
    assert [type(s).__name__ for s in order] == ["PepSection", "TasksSection", "ClockSection",
                                                 "UpcomingSection", "StatsSection"]
    saved = ctx.settings.get("desktop_widgets")[0]
    assert saved["sections"] == ["pep", "tasks", "clock", "upcoming", "stats"]
    assert w.sections["pep"].label.text().startswith("“")


def test_resizing_scales_contents(window, ctx, qapp):
    _ready(window, ctx, qapp)
    ctx.settings.set("widget_enabled", True)
    w = window.widgets.first
    small = w.sections["clock"].time.font().pixelSize()
    w.apply_config({"w": 640})
    qapp.processEvents()
    assert w.width() == 640 and w.scale == pytest.approx(2.0)
    assert w.sections["clock"].time.font().pixelSize() > small * 1.8
    needed = w.layout().totalHeightForWidth(w.width())
    assert abs(w.height() - needed) <= 2  # height fits the content at this width
    assert ctx.settings.get("desktop_widgets")[0]["w"] == 640
    w.reset_size()
    assert w.width() == W.BASE_WIDTH


def test_edges_resize_and_body_moves(window, ctx, qapp):
    _ready(window, ctx, qapp)
    ctx.settings.set("widget_enabled", True)
    w = window.widgets.first
    from PySide6.QtCore import QPoint
    assert w._edges(QPoint(w.width() - 3, w.height() // 2)) == Qt.Edge.RightEdge
    assert w._edges(QPoint(w.width() - 4, w.height() - 4)) == (Qt.Edge.RightEdge | Qt.Edge.BottomEdge)
    assert not w._edges(QPoint(w.width() // 2, w.height() // 2))  # middle drags the widget


def test_tasks_section_ticks_off(window, ctx, qapp):
    _ready(window, ctx, qapp)
    ctx.settings.set("widget_enabled", True)
    from obsidian.core.timeutil import local_today
    ctx.tasks.create("From the widget", due=local_today())
    w = window.widgets.first
    w.apply_config({"sections": ["tasks"]})
    from obsidian.ui.widgets import RoundCheck
    checks = w.sections["tasks"].findChildren(RoundCheck)
    assert checks
    checks[0].click()
    assert ctx.tasks.all()[0].completed
    qapp.processEvents()
    assert "All clear" in " ".join(l.text() for l in w.sections["tasks"].findChildren(type(w.brand)))


def test_customise_dialog(qapp, ctx):
    d = W.CustomiseDialog(W.new_config(sections=["focus", "clock"], w=400))
    assert d.selected_sections() == ["focus", "clock"]
    d.list.item(0).setCheckState(Qt.CheckState.Unchecked)  # focus off
    d.list.item(2).setCheckState(Qt.CheckState.Checked)    # first unchecked section on
    d.on_top.setChecked(True)
    cfg = d.result_config()
    assert cfg["sections"][0] == "clock" and len(cfg["sections"]) == 2 and cfg["on_top"] and cfg["w"] == 400
    for i in range(d.list.count()):
        d.list.item(i).setCheckState(Qt.CheckState.Unchecked)
    d._save()
    assert not d.error.isHidden()  # at least one section required


def test_on_top_and_position(window, ctx, qapp):
    _ready(window, ctx, qapp)
    ctx.settings.set("widget_enabled", True)
    w = window.widgets.first
    assert w.windowFlags() & Qt.WindowType.WindowStaysOnBottomHint
    w.set_on_top(True)
    assert w.windowFlags() & Qt.WindowType.WindowStaysOnTopHint and w.isVisible()
    assert w.windowFlags() & Qt.WindowType.Tool  # no taskbar button
    w.move(200, 150)
    w._store_geometry()
    saved = ctx.settings.get("desktop_widgets")[0]
    assert (saved["x"], saved["y"]) == (200, 150)
    w.config.update(x=-50000, y=-50000)  # a monitor that no longer exists
    w.restore_position()
    assert w.x() > -10000


def test_lock_position_and_size(window, ctx, qapp):
    from PySide6.QtCore import QEvent, QPoint, QPointF
    from PySide6.QtGui import QMouseEvent
    _ready(window, ctx, qapp)
    ctx.settings.set("widget_enabled", True)
    m = window.widgets
    w = m.first
    second = m.add()
    assert not w.config["locked"] and w.lock_btn.isHidden()
    w.set_locked(True)
    assert w.config["locked"] and not w.lock_btn.isHidden()
    assert ctx.settings.get("desktop_widgets")[0]["locked"] is True  # persisted
    assert not m.all_locked  # the second one is still free

    # a locked widget swallows drag/resize presses (no system move/resize starts)
    started = []
    if w.windowHandle():
        w.windowHandle().startSystemMove = lambda: started.append("move")
        w.windowHandle().startSystemResize = lambda e: started.append("resize")
    edge = QPointF(w.width() - 3, w.height() / 2)
    ev = QMouseEvent(QEvent.Type.MouseButtonPress, edge, edge, Qt.MouseButton.LeftButton,
                     Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    w.mousePressEvent(ev)
    assert started == []
    menu = w.context_menu()
    lock_action = next(a for a in menu.actions() if a.text().startswith("Lock position"))
    assert lock_action.isChecked()
    assert not next(a for a in menu.actions() if a.text() == "Reset size").isEnabled()

    m.lock_all(True)
    assert m.all_locked
    page = window.page_widgets["settings"]
    window.navigate("settings")
    qapp.processEvents()
    assert page.lock_switch.isChecked()
    page.lock_switch.click()  # unlock all from Settings
    assert not m.all_locked and not any(x.config["locked"] for x in m.widgets)
    w.lock_btn.click() if not w.lock_btn.isHidden() else None
    assert not w.config["locked"]
    m.close_widget(second)

    # customise dialog round-trips the lock
    d = W.CustomiseDialog(dict(w.config, locked=True))
    assert d.locked.isChecked() and d.result_config()["locked"] is True
    _ = QPoint


def test_live_focus_render(window, ctx, qapp):
    _ready(window, ctx, qapp)
    ctx.settings.set("widget_enabled", True)
    w = window.widgets.first
    w.sections["focus"].btn.click()
    assert ctx.focus.running
    qapp.processEvents()
    w.sections["focus"].btn.click()
    assert not ctx.focus.running
    _ = timedelta
