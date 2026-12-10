"""Responsive layout: wide / medium / compact."""
import pytest

from tests.test_ui import window  # noqa: F401  (fixture)


def _ready(window, ctx, qapp):
    ctx.settings.set("onboarded", True)
    window._onboarding_done()
    qapp.processEvents()


def _resize(window, qapp, w, h=760):
    window.resize(w, h)
    qapp.processEvents()


def test_mode_breakpoints(window):
    assert window.mode_for_width(1400) == "wide"
    assert window.mode_for_width(1000) == "medium"
    assert window.mode_for_width(500) == "compact"
    assert window.minimumWidth() <= 400 and window.minimumHeight() <= 480


def test_window_shrinks_and_hides_detail(window, ctx, qapp):
    _ready(window, ctx, qapp)
    dash = window.page_widgets["dashboard"]

    _resize(window, qapp, 1360, 860)
    assert window.hub.mode == "wide" and window.side.width() == 236
    assert window.nav_buttons["tasks"].text().strip() == "Tasks"
    assert dash.t_focus.isVisible()

    _resize(window, qapp, 1000)
    assert window.hub.mode == "medium" and window.side.width() == 64
    assert window.nav_buttons["tasks"].text() == ""  # icon rail
    assert dash.t_focus.isVisible()

    _resize(window, qapp, 440)
    assert window.hub.mode == "compact"
    assert not dash.t_focus.isVisible()             # stat tiles hidden
    assert dash.clock_card.isVisible() and dash.obj_card.isVisible() and dash.task_card.isVisible()
    assert not dash.week_lbl.isVisible()
    assert window.width() <= 460

    for key in ("calendar", "tasks", "goals", "focus", "analytics", "settings"):
        window.navigate(key)
        qapp.processEvents()
    tasks = window.page_widgets["tasks"]
    assert tasks.priority.isHidden() and tasks.search.isHidden()
    assert window.page_widgets["focus"].cfg_card.isHidden()
    assert window.page_widgets["goals"].chart_card.isHidden()
    assert window.page_widgets["analytics"].hist_card.isHidden()

    _resize(window, qapp, 1360, 860)  # and back
    assert window.hub.mode == "wide" and window.side.width() == 236
    assert not tasks.priority.isHidden() and not window.page_widgets["focus"].cfg_card.isHidden()


def test_heatmap_trims_to_recent_weeks_when_narrow(qapp, ctx):
    from obsidian.ui.activity import ContributionGraph
    g = ContributionGraph()
    g.set_data(ctx.analytics.activity(52).days, "combined")
    g.resize(1000, 150)
    assert len(g._visible()) == len(g.days)
    g.resize(300, 150)
    vis = g._visible()
    assert len(vis) < len(g.days) and vis[0].day.weekday() == 0 and vis[-1].day == g.days[-1].day


@pytest.mark.parametrize("mode", ["wide", "medium", "compact"])
def test_every_page_renders_in_every_mode(window, ctx, qapp, mode):
    _ready(window, ctx, qapp)
    window.apply_layout_mode(mode, force=True)
    for key in window.page_widgets:  # every page (builds any that aren't built yet)
        page = window.page_widgets[key]
        window.navigate(key)
        qapp.processEvents()
        assert page.grab().width() > 0
