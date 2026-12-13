"""Focus clock ticking sound: on time, only while focusing, and switchable."""
from __future__ import annotations

import wave

from obsidian.config import resource_path
from obsidian.services.focus import Phase
from obsidian.ui import sounds
from obsidian.ui.controllers import TickPlayer


def _player(ctx):
    played = []
    p = TickPlayer(ctx, play=lambda: played.append(1) or True)
    return p, played


def test_tick_asset_is_a_short_wav():
    path = resource_path("assets", "tick.wav")
    with wave.open(str(path)) as w:
        seconds = w.getnframes() / w.getframerate()
    assert 0.05 < seconds < 0.4 and path.stat().st_size < 64 * 1024


def test_ticks_only_while_a_focus_session_runs(qapp, ctx):
    p, _ = _player(ctx)
    assert not p.timer.isActive()            # idle
    ctx.focus.start()
    assert p.timer.isActive()
    assert 0 < p.timer.interval() <= 1000    # aimed at the next whole second of the countdown
    ctx.focus.pause()
    assert not p.timer.isActive()
    ctx.focus.select_phase(Phase.SHORT_BREAK)
    ctx.focus.start()
    assert not p.timer.isActive()            # breaks are quiet


def test_setting_switches_it_off_and_on(qapp, ctx):
    p, played = _player(ctx)
    ctx.focus.start()
    ctx.settings.set("tick_sound", False)
    assert not p.timer.isActive()
    p._fire()
    assert played == []
    ctx.settings.set("tick_sound", True)
    assert p.timer.isActive()
    p._fire()
    assert played == [1] and p.timer.isActive()  # plays, then re-aims at the next second


def test_no_tick_over_the_chime(monkeypatch):
    calls = []
    monkeypatch.setattr(sounds, "_play", lambda name, beep_if_missing: calls.append(name) or True)
    sounds.play_chime()
    assert sounds.play_tick() is False       # would cut the chime off
    monkeypatch.setattr(sounds, "_last_chime", 0.0)
    assert sounds.play_tick() is True
    assert calls == ["chime.wav", "tick.wav"]
