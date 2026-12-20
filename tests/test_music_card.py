"""Dashboard music card: one tap pauses, two skip, three go back."""
from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from tests.test_music import _png, _song
from tests.test_ui import window  # noqa: F401  (fixture)


@pytest.fixture
def card(window, ctx, qapp, music_hub):
    ctx.settings.set("onboarded", True)
    window._onboarding_done()
    c = window.page_widgets["dashboard"].music_card
    music_hub.watcher.on_change(_song(art=_png()))
    qapp.processEvents()
    return c


def _tap(card, times, at=None):
    """Real presses on whatever widget is under the pointer, like a person tapping."""
    win = card.window().windowHandle()
    pos = card.mapTo(card.window(), at or card.rect().center())
    for _ in range(times):
        QTest.mouseClick(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)


@pytest.mark.parametrize("taps, command", [(1, "toggle"), (2, "next"), (3, "prev"), (4, "prev")])
def test_number_of_taps_picks_the_command(card, qapp, music_hub, taps, command):
    card.window().resize(1360, 1400)
    qapp.processEvents()
    _tap(card, taps)
    QTest.qWait(450)
    assert music_hub.watcher.commands == [command]  # exactly one, never a pause on the way to a skip


def test_tapping_the_cover_and_the_title_counts(card, qapp, music_hub):
    card.window().resize(1360, 1400)
    qapp.processEvents()
    for w in (card.art, card.title):
        _tap(card, 1, w.mapTo(card, QPoint(8, 8)))
        QTest.qWait(400)
    assert music_hub.watcher.commands == ["toggle", "toggle"]


def test_shows_the_track_and_respects_what_the_player_allows(card, qapp, music_hub):
    assert card.title.full_text() == "Midnight City" and card.source.text() == "Apple Music"
    assert card.dur.text() == "4:03" and not card.art.pixmap().isNull()
    music_hub.watcher.on_change(_song(can_next=False))
    qapp.processEvents()
    card._taps = 2
    card._act()
    assert music_hub.watcher.commands == []


def test_nothing_playing_opens_apple_music(card, qapp, music_hub, monkeypatch):
    from obsidian.integrations.media_session import NowPlaying
    opened = []
    monkeypatch.setattr(music_hub, "open_player", lambda: opened.append(1))
    music_hub.watcher.on_change(NowPlaying())
    qapp.processEvents()
    assert card.title.full_text() == "Nothing playing" and not card.bar.isVisible()
    card._taps = 1
    card._act()
    assert opened == [1] and music_hub.watcher.commands == []


def test_only_listens_while_the_dashboard_is_visible(card, window, qapp, music_hub):
    assert music_hub.watcher.wanted() and card.clock.isActive()
    window.navigate("goals")
    assert not music_hub.watcher.wanted() and not card.clock.isActive()
    window.navigate("dashboard")
    assert music_hub.watcher.wanted()
    window.hide()
    assert not music_hub.watcher.wanted()
