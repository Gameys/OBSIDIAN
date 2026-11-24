"""Contribution-graph colour styles (independent of the app theme, applied live)."""
import pytest
from PySide6.QtGui import QColor

from obsidian.ui import activity, theme


@pytest.fixture(autouse=True)
def restore():
    yield
    theme.configure()
    activity.STYLE, activity.CUSTOM = "theme", None


def is_green(hex_value):
    c = QColor(hex_value)
    return c.green() > c.red() and c.green() > c.blue()


def test_classic_is_green_on_dark_and_light_themes():
    theme.configure("obsidian")
    dark = theme.heatmap_levels("classic")
    assert len(dark) == 5 and dark[0] == theme.PANEL_3  # empty squares match the theme
    assert all(is_green(c) for c in dark[1:])
    assert QColor(dark[4]).lightness() > QColor(dark[1]).lightness()  # brighter = more active on dark
    theme.configure("paper")
    light = theme.heatmap_levels("classic")
    assert all(is_green(c) for c in light[1:])
    assert QColor(light[4]).lightness() < QColor(light[1]).lightness()  # darker = more active on light


def test_other_styles_and_custom():
    theme.configure("obsidian")
    assert theme.heatmap_levels("theme") == theme.LEVELS
    assert theme.heatmap_levels("custom", "#FF0000")[4] == "#FF0000"
    assert theme.heatmap_levels("custom", "nonsense") == theme.LEVELS  # invalid custom falls back
    assert theme.heatmap_levels("ocean")[4] != theme.heatmap_levels("sunset")[4]
    assert theme.heatmap_levels("unknown-style") == theme.LEVELS


def test_card_menu_and_live_update(qapp, ctx):
    from obsidian.ui.hub import Hub
    hub = Hub(ctx)
    card = activity.ActivityCard(ctx, hub, "focus", False, "Focus", goal_editor=True)
    assert card.style_btn is not None and card.goal_spin is not None
    menu = activity.style_menu(ctx, card)
    names = [a.text() for a in menu.actions() if a.text()]
    assert "Classic" in names and "Custom colour…" in names
    classic = next(a for a in menu.actions() if a.text() == "Classic")
    classic.trigger()
    assert ctx.settings.get("heatmap_style") == "classic"
    assert activity.STYLE == "classic" and is_green(activity.levels()[4])  # applied live, no restart
    ctx.settings.set("heatmap_color", "#123ABC")
    ctx.settings.set("heatmap_style", "custom")
    assert activity.levels()[4] == "#123ABC"
    card.deleteLater()


def test_personalise_graph_buttons(qapp, ctx):
    from obsidian.ui.personalise import PersonaliseCard
    card = PersonaliseCard(ctx, lambda *a: None, lambda: None)
    assert card.graph_buttons["theme"].isChecked()
    card.graph_buttons["classic"].click()
    assert ctx.settings.get("heatmap_style") == "classic"
    assert card.graph_buttons["classic"].isChecked() and not card.graph_buttons["theme"].isChecked()
    assert not card.apply_btn.isEnabled()  # graph colours don't need Apply & restart
    card.deleteLater()
