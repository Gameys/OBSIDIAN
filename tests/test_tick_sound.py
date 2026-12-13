"""Focus clock ticking: the one-minute recording loops while focusing, and is switchable."""
from __future__ import annotations

import wave

from obsidian.config import resource_path
from obsidian.services.focus import Phase
from obsidian.ui import sounds
from obsidian.ui.controllers import TickPlayer


class FakeSound:
    def __init__(self):
        self.on = False
        self.starts = 0
        self.chime = 0.0

    def start(self):
        self.on = True
        self.starts += 1
        return True

    def stop(self):
        self.on = False


def _player(ctx, snd=None):
    snd = snd or FakeSound()
    p = TickPlayer(ctx, start=snd.start, stop=snd.stop, chime_left=lambda: snd.chime, is_playing=lambda: snd.on)
    return p, snd


def test_ticking_asset_is_one_seamless_minute():
    path = resource_path("assets", sounds.TICKING)
    with wave.open(str(path)) as w:
        seconds = w.getnframes() / w.getframerate()
    assert abs(seconds - 60.0) < 0.01  # whole seconds, so the 1 s rhythm carries across the loop
    assert path.stat().st_size < 6 * 1024 * 1024


def test_loops_only_while_a_focus_session_runs(qapp, ctx):
    p, snd = _player(ctx)
    assert not snd.on                        # idle
    ctx.focus.start()
    assert snd.on and snd.starts == 1
    ctx.focus.pause()
    assert not snd.on
    ctx.focus.start()
    assert snd.on and snd.starts == 2        # resumes
    ctx.focus.reset()
    assert not snd.on
    ctx.focus.select_phase(Phase.SHORT_BREAK)
    ctx.focus.start()
    assert not snd.on                        # breaks are quiet


def test_setting_switches_it_off_and_on(qapp, ctx):
    p, snd = _player(ctx)
    ctx.focus.start()
    ctx.settings.set("tick_sound", False)
    assert not snd.on
    ctx.settings.set("tick_sound", True)
    assert snd.on


def test_waits_for_the_chime_then_resumes(qapp, ctx):
    p, snd = _player(ctx)
    snd.chime = 1.0                          # chime still playing
    ctx.focus.start()
    assert not snd.on and p.later.isActive()
    snd.chime = 0.0
    p.later.timeout.emit()
    assert snd.on
    snd.on = False                           # the chime took over the sound device
    p.sync()
    assert snd.on and snd.starts == 2        # loop comes back


def test_chime_marks_the_loop_as_stopped(monkeypatch):
    monkeypatch.setattr(sounds, "_play", lambda name, loop=False, beep_if_missing=False: True)
    monkeypatch.setattr(sounds, "_stop", lambda: None)
    assert sounds.start_ticking() and sounds.ticking()
    sounds.play_chime()
    assert not sounds.ticking() and sounds.chime_left() > 0
    sounds.stop_ticking()
