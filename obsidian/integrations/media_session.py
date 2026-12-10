"""Now playing, via Windows' media controls (the same source as the volume flyout / lock screen).

Apple Music for Windows, browsers playing music.apple.com, Spotify and most players publish
their state here. Nothing leaves the PC and no Apple account is involved: OBSIDIAN only reads
what Windows already shows, and can press play/pause, next and previous.

The WinRT calls run on a private background thread with its own asyncio loop; results are
handed to ``on_change`` (called from that thread; marshal to the UI thread yourself).
"""
from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, replace
from typing import Callable, Sequence

log = logging.getLogger(__name__)

APPLE_MUSIC_PREFIX = "AppleInc.AppleMusicWin"
APPLE_MUSIC_AUMID = "AppleInc.AppleMusicWin_nzyj5cx40ttqa!App"
POLL_SECONDS = 1.0
IDLE_SECONDS = 2.0

# GlobalSystemMediaTransportControlsSessionPlaybackStatus
CLOSED, OPENED, CHANGING, STOPPED, PLAYING, PAUSED = range(6)

_KNOWN_APPS = {
    "msedge": "Edge", "chrome": "Chrome", "firefox": "Firefox", "spotify": "Spotify", "brave": "Brave",
    "opera": "Opera", "vlc": "VLC", "itunes": "iTunes", "microsoft.zunemusic": "Media Player",
}


def app_display_name(app_id: str) -> str:
    """'AppleInc.AppleMusicWin_…!App' → 'Apple Music', 'MSEdge' → 'Edge', 'Spotify.exe' → 'Spotify'."""
    if not app_id:
        return ""
    if app_id.startswith(APPLE_MUSIC_PREFIX):
        return "Apple Music"
    base = app_id.split("!")[0].split("_")[0]
    base = base.rsplit("\\", 1)[-1]
    if base.lower().endswith(".exe"):
        base = base[:-4]
    for key, name in _KNOWN_APPS.items():
        if key in base.lower():
            return name
    return base.split(".")[-1] or base


def is_apple_music(app_id: str) -> bool:
    return bool(app_id) and app_id.startswith(APPLE_MUSIC_PREFIX)


@dataclass(frozen=True)
class SessionInfo:
    app_id: str
    status: int


def pick_session(sessions: Sequence[SessionInfo], current_id: str | None) -> int | None:
    """Index of the session to show: Apple Music first (playing beats paused), then whatever
    is playing, then Windows' current session. ``None`` when there is nothing."""
    if not sessions:
        return None
    apple = [i for i, s in enumerate(sessions) if is_apple_music(s.app_id)]
    for i in apple:
        if sessions[i].status == PLAYING:
            return i
    if apple:
        return apple[0]
    for i, s in enumerate(sessions):
        if s.status == PLAYING:
            return i
    for i, s in enumerate(sessions):
        if s.app_id == current_id:
            return i
    return 0


@dataclass(frozen=True)
class NowPlaying:
    app_id: str = ""
    title: str = ""
    artist: str = ""
    album: str = ""
    status: int = CLOSED
    position: float = 0.0      # seconds, as of ``sampled_at``
    duration: float = 0.0      # seconds (0 when unknown, e.g. live streams)
    sampled_at: float = 0.0    # time.monotonic() when position was valid
    can_prev: bool = False
    can_next: bool = False
    can_toggle: bool = False
    art: bytes | None = None   # album artwork (PNG/JPEG bytes)

    @property
    def active(self) -> bool:
        return bool(self.app_id) and bool(self.title or self.artist)

    @property
    def playing(self) -> bool:
        return self.status == PLAYING

    @property
    def app_name(self) -> str:
        return app_display_name(self.app_id)

    @property
    def track_key(self) -> tuple:
        return (self.app_id, self.title, self.artist, self.album)

    def position_now(self, now: float | None = None) -> float:
        """Current position, moving forward while playing (Windows only reports it now and then)."""
        pos = self.position
        if self.playing:
            pos += max(0.0, (time.monotonic() if now is None else now) - self.sampled_at)
        return min(pos, self.duration) if self.duration > 0 else pos


def media_available() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import winrt.windows.media.control  # noqa: F401
        return True
    except Exception:  # noqa: BLE001 - optional dependency
        return False


def open_apple_music() -> bool:
    """Launch the Apple Music app (Microsoft Store version)."""
    if sys.platform != "win32":
        return False
    try:
        os.startfile(f"shell:AppsFolder\\{APPLE_MUSIC_AUMID}")  # noqa: S606 - fixed, known app id
        return True
    except OSError:
        try:
            subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{APPLE_MUSIC_AUMID}"])  # noqa: S603,S607
            return True
        except OSError:
            log.info("Could not open Apple Music", exc_info=True)
            return False


class MediaSessionWatcher:
    """Polls Windows' media sessions on a background thread while someone is interested."""

    def __init__(self, on_change: Callable[[NowPlaying], None], wanted: Callable[[], bool] = lambda: True) -> None:
        self.on_change = on_change
        self.wanted = wanted
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop = threading.Event()
        self._wake: asyncio.Event | None = None
        self._last: NowPlaying | None = None
        self._art_key: tuple | None = None
        self._art: bytes | None = None
        self._session = None

    # ---- lifecycle ---------------------------------------------------------------
    def start(self) -> bool:
        if self._thread and self._thread.is_alive():
            return True
        if not media_available():
            return False
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="obsidian-media", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        self.poke()

    def poke(self) -> None:
        """Poll again right away (after a button press)."""
        loop, wake = self._loop, self._wake
        if loop and wake and loop.is_running():
            loop.call_soon_threadsafe(wake.set)

    # ---- commands (any thread) ------------------------------------------------------
    def command(self, name: str) -> None:
        loop = self._loop
        if name not in ("toggle", "next", "prev") or not loop or not loop.is_running():
            return
        asyncio.run_coroutine_threadsafe(self._command(name), loop)

    async def _command(self, name: str) -> None:
        s = self._session
        if s is None:
            return
        try:
            if name == "toggle":
                await s.try_toggle_play_pause_async()
            elif name == "next":
                await s.try_skip_next_async()
            else:
                await s.try_skip_previous_async()
        except Exception:  # noqa: BLE001 - the player may have closed meanwhile
            log.debug("Media command %s failed", name, exc_info=True)
        await asyncio.sleep(0.25)
        if self._wake:
            self._wake.set()

    # ---- polling ---------------------------------------------------------------------
    def _run(self) -> None:
        try:
            asyncio.run(self._main())
        except Exception:  # noqa: BLE001 - never take the app down
            log.warning("Media session watcher stopped", exc_info=True)

    async def _main(self) -> None:
        from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
        self._loop = asyncio.get_running_loop()
        self._wake = asyncio.Event()
        manager = None
        while not self._stop.is_set():
            delay = IDLE_SECONDS
            if self.wanted():
                delay = POLL_SECONDS
                try:
                    if manager is None:
                        manager = await Manager.request_async()
                    self._publish(await self._sample(manager))
                except Exception:  # noqa: BLE001
                    log.debug("Media poll failed", exc_info=True)
                    manager = None
                    self._publish(NowPlaying())
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), delay)
            except asyncio.TimeoutError:
                pass

    async def _sample(self, manager) -> NowPlaying:
        sessions = list(manager.get_sessions())
        infos = []
        for s in sessions:
            try:
                infos.append(SessionInfo(s.source_app_user_model_id or "", int(s.get_playback_info().playback_status)))
            except Exception:  # noqa: BLE001
                infos.append(SessionInfo("", CLOSED))
        current = manager.get_current_session()
        idx = pick_session(infos, current.source_app_user_model_id if current else None)
        if idx is None:
            self._session = None
            return NowPlaying()
        s = sessions[idx]
        self._session = s
        info = s.get_playback_info()
        controls = info.controls
        tl = s.get_timeline_properties()
        props = await s.try_get_media_properties_async()
        position = tl.position.total_seconds()
        duration = max(0.0, (tl.end_time - tl.start_time).total_seconds())
        sampled = time.monotonic()
        status = int(info.playback_status)
        if status == PLAYING:  # Windows' position is as of last_updated_time: catch up to now
            try:
                from datetime import datetime, timezone
                lag = (datetime.now(timezone.utc) - tl.last_updated_time).total_seconds()
                if 0 < lag < 6 * 3600:
                    position += lag
            except Exception:  # noqa: BLE001
                pass
        np_ = NowPlaying(app_id=s.source_app_user_model_id or "", title=props.title or "",
                         artist=props.artist or props.album_artist or "", album=props.album_title or "",
                         status=status, position=position, duration=duration, sampled_at=sampled,
                         can_prev=bool(controls.is_previous_enabled), can_next=bool(controls.is_next_enabled),
                         can_toggle=bool(controls.is_play_pause_toggle_enabled))
        if np_.track_key != self._art_key:
            self._art_key = np_.track_key
            self._art = await self._read_art(props.thumbnail)
        return replace(np_, art=self._art)

    @staticmethod
    async def _read_art(ref) -> bytes | None:
        if ref is None:
            return None
        try:
            from winrt.windows.storage.streams import Buffer, InputStreamOptions
            stream = await ref.open_read_async()
            size = min(int(stream.size), 8 * 1024 * 1024)
            if size <= 0:
                return None
            buf = await stream.read_async(Buffer(size), size, InputStreamOptions.READ_AHEAD)
            return bytes(buf)
        except Exception:  # noqa: BLE001 - artwork is optional
            log.debug("Could not read artwork", exc_info=True)
            return None

    def _publish(self, np_: NowPlaying) -> None:
        last = self._last
        if last is not None and _same(last, np_):
            return
        self._last = np_
        self.on_change(np_)


def _same(a: NowPlaying, b: NowPlaying) -> bool:
    """Equal apart from the natural progress of a playing track (avoid needless UI updates)."""
    if (a.track_key, a.status, a.duration, a.can_prev, a.can_next, a.can_toggle, a.art) != \
            (b.track_key, b.status, b.duration, b.can_prev, b.can_next, b.can_toggle, b.art):
        return False
    return abs(a.position_now(b.sampled_at) - b.position) < 2.0
