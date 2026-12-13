"""Sounds: the end-of-session chime and the focus clock's ticking loop (Windows' built-in player).

Windows' PlaySound plays one sound at a time: starting the chime ends the ticking loop, and
starting the loop would cut the chime off, so the loop waits until the chime has finished.
"""
from __future__ import annotations

import sys
import time

from obsidian.config import resource_path

CHIME_SECONDS = 2.5          # how long the chime needs before anything else may play
TICKING = "focus_ticking.wav"  # one minute of a quartz clock, cut to loop seamlessly
_last_chime = 0.0
_looping = False


def _player():
    if sys.platform != "win32":
        return None
    try:
        import winsound
        return winsound
    except ImportError:
        return None


def _play(name: str, loop: bool = False, beep_if_missing: bool = False) -> bool:
    ws = _player()
    if ws is None:
        return False
    try:
        wav = resource_path("assets", name)
        if wav.exists():
            flags = ws.SND_FILENAME | ws.SND_ASYNC | ws.SND_NODEFAULT | (ws.SND_LOOP if loop else 0)
            ws.PlaySound(str(wav), flags)
            return True
        if beep_if_missing:
            ws.MessageBeep(ws.MB_ICONASTERISK)
    except RuntimeError:  # no sound device
        pass
    return False


def _stop() -> None:
    ws = _player()
    if ws is not None:
        try:
            ws.PlaySound(None, ws.SND_PURGE)
        except RuntimeError:
            pass


def play_chime() -> None:
    global _last_chime, _looping
    _last_chime = time.monotonic()
    _looping = False  # the chime replaces the loop
    _play("chime.wav", beep_if_missing=True)


def chime_left() -> float:
    """Seconds until the chime has finished (0 when it isn't playing)."""
    return max(0.0, CHIME_SECONDS - (time.monotonic() - _last_chime))


def start_ticking() -> bool:
    global _looping
    if _looping:
        return True
    _looping = _play(TICKING, loop=True)
    return _looping


def stop_ticking() -> None:
    global _looping
    if _looping:
        _looping = False
        _stop()


def ticking() -> bool:
    return _looping
