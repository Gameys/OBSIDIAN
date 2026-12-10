"""Music widget: now playing from Windows' media controls (Apple Music first)."""
from __future__ import annotations

import time

from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QColor, QImage

from obsidian.integrations.media_session import (
    APPLE_MUSIC_AUMID, PAUSED, PLAYING, NowPlaying, SessionInfo, _same, app_display_name, pick_session,
)
from obsidian.ui import widget as W
from tests.test_ui import window  # noqa: F401  (fixture)

APPLE = APPLE_MUSIC_AUMID


def _png() -> bytes:
    img = QImage(40, 40, QImage.Format.Format_RGB32)
    img.fill(QColor("#C2185B"))
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(data)


def _song(**kw) -> NowPlaying:
    base = dict(app_id=APPLE, title="Midnight City", artist="M83", album="Hurry Up, We're Dreaming",
                status=PLAYING, position=60.0, duration=243.0, sampled_at=time.monotonic(),
                can_prev=True, can_next=True, can_toggle=True)
    base.update(kw)
    return NowPlaying(**base)


def test_app_names():
    assert app_display_name(APPLE) == "Apple Music"
    assert app_display_name("MSEdge") == "Edge"
    assert app_display_name("Spotify.exe") == "Spotify"
    assert app_display_name("Chrome") == "Chrome"
    assert app_display_name("") == ""


def test_apple_music_is_preferred():
    edge_playing = SessionInfo("MSEdge", PLAYING)
    apple_paused = SessionInfo(APPLE, PAUSED)
    assert pick_session([edge_playing, apple_paused], "MSEdge") == 1  # Apple Music even when paused
    assert pick_session([edge_playing], "MSEdge") == 0                  # otherwise whatever plays
    assert pick_session([SessionInfo("Spotify.exe", PAUSED), SessionInfo("MSEdge", PAUSED)], "MSEdge") == 1
    assert pick_session([], None) is None


def test_position_moves_only_while_playing():
    t0 = 1000.0
    song = _song(position=10.0, sampled_at=t0)
    assert song.position_now(t0 + 5) == 15.0
    assert song.position_now(t0 + 999) == 243.0  # never past the end
    assert _song(status=PAUSED, position=10.0, sampled_at=t0).position_now(t0 + 5) == 10.0
    assert _same(song, _song(position=15.0, sampled_at=t0 + 5))   # just time passing: no UI update
    assert not _same(song, _song(title="Wait", sampled_at=t0))


def test_hub_starts_on_demand_and_forwards_commands(qapp, music_hub):
    assert not music_hub.watcher.started and not music_hub.watcher.wanted()
    from PySide6.QtWidgets import QWidget
    user = QWidget()
    music_hub.attach(user)
    assert music_hub.watcher.started and music_hub.watcher.wanted()
    music_hub.watcher.on_change(_song())  # arrives from the watcher thread → queued
    qapp.processEvents()
    assert music_hub.state.title == "Midnight City"
    music_hub.command("toggle")
    assert music_hub.state.status == PAUSED  # instant feedback
    music_hub.command("next")
    assert music_hub.watcher.commands == ["toggle", "next"]
    user.deleteLater()
    qapp.processEvents()
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert not music_hub.watcher.wanted()


def _ready(window, ctx, qapp):
    ctx.settings.set("onboarded", True)
    window._onboarding_done()
    qapp.processEvents()


def test_music_widget_shows_track_and_controls(window, ctx, qapp, music_hub):
    _ready(window, ctx, qapp)
    w = window.widgets.add_music()
    qapp.processEvents()
    assert w.config["sections"] == ["music"]
    sec = w.sections["music"]
    assert sec.title.full_text() == "Nothing playing" and sec.open_btn.isVisibleTo(sec)
    assert not sec.play_btn.isVisibleTo(sec)

    music_hub.watcher.on_change(_song(art=_png()))
    qapp.processEvents()
    assert sec.title.full_text() == "Midnight City"
    assert sec.sub.full_text() == "M83 — Hurry Up, We're Dreaming"
    assert sec.source.text() == "Apple Music"
    assert sec.play_btn.isVisibleTo(sec) and not sec.open_btn.isVisibleTo(sec)
    assert sec.times.isVisibleTo(sec) and sec.dur.text() == "4:03" and sec.pos.text() == "1:00"
    assert music_hub.art_image() is not None and not sec.art.pixmap().isNull()

    sec.next_btn.click()
    sec.play_btn.click()
    sec.prev_btn.click()
    assert music_hub.watcher.commands == ["next", "toggle", "prev"]

    music_hub.watcher.on_change(_song(can_next=False, duration=0.0))  # e.g. a radio stream
    qapp.processEvents()
    assert not sec.next_btn.isEnabled() and not sec.times.isVisibleTo(sec)


def test_long_titles_do_not_widen_the_widget(window, ctx, qapp, music_hub):
    _ready(window, ctx, qapp)
    w = window.widgets.add_music()
    width = w.width()
    music_hub.watcher.on_change(_song(title="A really, really long song title " * 6))
    qapp.processEvents()
    assert w.width() == width and w.sections["music"].title.text().endswith("…")


def test_music_section_in_customise_list():
    assert "music" in W.SECTION_NAMES
    assert W.clean_config({"sections": ["music", "clock"]})["sections"] == ["music", "clock"]
