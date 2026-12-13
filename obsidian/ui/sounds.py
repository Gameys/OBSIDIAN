"""Short sounds: the end-of-session chime and the focus clock's tick (Windows' built-in player)."""
from __future__ import annotations

import sys
import time

from obsidian.config import resource_path

CHIME_GRACE = 2.5  # seconds after a chime during which ticks stay quiet (a tick would cut it off)
_last_chime = 0.0


def _play(name: str, beep_if_missing: bool) -> bool:
    if sys.platform != "win32":
        return False
    try:
        import winsound
        wav = resource_path("assets", name)
        if wav.exists():
            winsound.PlaySound(str(wav), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            return True
        if beep_if_missing:
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
    except RuntimeError:  # no sound device
        pass
    return False


def play_chime() -> None:
    global _last_chime
    _last_chime = time.monotonic()
    _play("chime.wav", beep_if_missing=True)


def chime_playing() -> bool:
    return time.monotonic() - _last_chime < CHIME_GRACE


def play_tick() -> bool:
    """One soft clock tick (cut from a quartz-clock recording, see THIRD-PARTY-NOTICES)."""
    if chime_playing():
        return False
    return _play("tick.wav", beep_if_missing=False)
