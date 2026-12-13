"""Qt adapters around the pure services: threading, timers and notifications."""
from __future__ import annotations

import logging
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal, Slot

from obsidian.context import AppContext
from obsidian.core.timeutil import duration_text, now_utc
from obsidian.services.calendar_sync import RETRY_DELAYS_SECONDS, SYNC_INTERVAL_SECONDS, SyncReport
from obsidian.services.focus import FocusSnapshot, Phase, phase_seconds
from obsidian.ui import sounds
from obsidian.ui.sounds import play_chime

log = logging.getLogger(__name__)


class _WorkerSignals(QObject):
    done = Signal(object)
    failed = Signal(object)


class _Worker(QRunnable):
    def __init__(self, fn: Callable[[], Any]) -> None:
        super().__init__()
        self.fn = fn
        self.signals = _WorkerSignals()
        self.setAutoDelete(True)

    def run(self) -> None:
        try:
            result = self.fn()
        except Exception as exc:  # delivered to the UI thread
            self.signals.failed.emit(exc)
        else:
            self.signals.done.emit(result)


class _Relay(QObject):
    """Lives on the UI thread, so worker signals reach it through a queued connection."""

    def __init__(self, on_done, on_error) -> None:
        super().__init__()
        self.on_done = on_done
        self.on_error = on_error

    @Slot(object)
    def ok(self, result) -> None:
        _alive.discard(self)
        if self.on_done:
            self.on_done(result)

    @Slot(object)
    def err(self, exc) -> None:
        _alive.discard(self)
        if self.on_error:
            self.on_error(exc)
        else:
            log.error("Background task failed: %s", exc)


_alive: set[_Relay] = set()


def run_async(fn: Callable[[], Any], on_done: Callable[[Any], None] | None = None,
              on_error: Callable[[Exception], None] | None = None) -> None:
    """Run ``fn`` on the thread pool; callbacks are invoked on the UI thread."""
    worker = _Worker(fn)
    relay = _Relay(on_done, on_error)
    _alive.add(relay)  # keep the receiver alive until a callback fires
    worker.signals.done.connect(relay.ok, Qt.ConnectionType.QueuedConnection)
    worker.signals.failed.connect(relay.err, Qt.ConnectionType.QueuedConnection)
    QThreadPool.globalInstance().start(worker)


class SyncController(QObject):
    """Runs calendar sync every five minutes, with backoff retries after transient failures."""
    started = Signal()
    finished = Signal(object)  # SyncReport
    status_changed = Signal(str, str)  # (state, text) state: idle|syncing|ok|offline|auth|error|none

    def __init__(self, ctx: AppContext, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.running = False
        self._retry = 0
        self._pending = False
        self.state = "none"
        self.text = ""
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.sync_now)

    def start(self, delay_ms: int = 1500) -> None:
        self._update_idle_status()
        self.timer.start(delay_ms)

    def any_connected(self) -> bool:
        return self.ctx.google.is_connected() or self.ctx.icloud.is_connected()

    def sync_now(self) -> None:
        if self.running:
            self._pending = True
            return
        if not self.any_connected():
            self._set_status("none", "No calendar connected")
            self.timer.start(SYNC_INTERVAL_SECONDS * 1000)
            return
        self.running = True
        self._set_status("syncing", "Syncing…")
        self.started.emit()
        run_async(self.ctx.calendar.sync, self._done, self._failed)

    def _done(self, report: SyncReport) -> None:
        self.running = False
        statuses = [r.status for r in report.results.values() if r.status != "disconnected"]
        if report.needs_retry:
            delay = RETRY_DELAYS_SECONDS[min(self._retry, len(RETRY_DELAYS_SECONDS) - 1)]
            self._retry += 1
        else:
            delay = SYNC_INTERVAL_SECONDS
            self._retry = 0
        if "auth" in statuses:
            msg = next(r.message for r in report.results.values() if r.status == "auth")
            self._set_status("auth", msg)
        elif "offline" in statuses:
            self._set_status("offline", "Offline — showing cached events")
        elif "error" in statuses:
            msg = next(r.message for r in report.results.values() if r.status == "error")
            self._set_status("error", msg)
        else:
            self._set_status("ok", "Synced " + now_utc().astimezone().strftime("%H:%M"))
        self.finished.emit(report)
        self.timer.start(delay * 1000)
        if self._pending:
            self._pending = False
            QTimer.singleShot(100, self.sync_now)

    def _failed(self, exc: Exception) -> None:
        self.running = False
        log.error("Sync crashed: %s", exc)
        self._set_status("error", "Sync failed; will retry")
        self.timer.start(RETRY_DELAYS_SECONDS[0] * 1000)

    def _update_idle_status(self) -> None:
        if not self.any_connected():
            self._set_status("none", "No calendar connected")
            return
        last = [self.ctx.calendar.state(s)["last_success"] for s in ("google", "icloud")]
        last = [x for x in last if x]
        if last:
            self._set_status("ok", "Synced " + max(last).astimezone().strftime("%H:%M"))
        else:
            self._set_status("idle", "Waiting to sync")

    def _set_status(self, state: str, text: str) -> None:
        self.state, self.text = state, text
        self.status_changed.emit(state, text)


class FocusController(QObject):
    """Drives the Pomodoro engine from a Qt timer and raises break notifications."""
    tick = Signal(object)  # FocusSnapshot
    notify = Signal(str, str)  # title, message
    sessions_changed = Signal()

    def __init__(self, ctx: AppContext, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.engine = ctx.focus
        self.engine.changed.connect(lambda snap: self.tick.emit(snap))
        self.engine.phase_completed.connect(self._on_completed)
        self.engine.session_recorded.connect(self.sessions_changed.emit)
        self.timer = QTimer(self)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self._on_timer)
        self.engine.changed.connect(self._follow_engine)  # tick only while a session runs
        self._last_second = -1
        self._follow_engine()
        self.ticker = TickPlayer(ctx, self)

    def snapshot(self) -> FocusSnapshot:
        return self.engine.snapshot()

    def _follow_engine(self, *_args) -> None:
        if self.engine.running and not self.timer.isActive():
            self.timer.start()
        elif not self.engine.running and self.timer.isActive():
            self.timer.stop()

    def _on_timer(self) -> None:
        self.engine.tick()
        if self.engine.running:
            sec = int(self.engine.remaining())
            if sec != self._last_second:
                self._last_second = sec
                self.tick.emit(self.engine.snapshot())

    def _on_completed(self, finished: Phase, nxt: Phase) -> None:
        if not self.ctx.settings.get("notifications"):
            return
        if finished == Phase.FOCUS:
            length = duration_text(phase_seconds(self.ctx.settings, nxt))
            title = "Focus session complete"
            msg = f"Time for a {length} {'long ' if nxt == Phase.LONG_BREAK else ''}break."
        else:
            title = "Break is over"
            msg = "Ready for the next focus session?"
        play_chime()
        self.ticker.sync()  # the chime stops the ticking loop; resume it after the chime
        self.notify.emit(title, msg)


class TickPlayer(QObject):
    """Loops the one-minute ticking recording while a focus session runs ("Ticking sound").

    Starts when focus starts or resumes, stops on pause, reset, skip or the end of the session.
    If the chime is still playing, the loop waits for it instead of cutting it off.
    """

    def __init__(self, ctx: AppContext, parent: QObject | None = None,
                 start: Callable[[], bool] = sounds.start_ticking,
                 stop: Callable[[], None] = sounds.stop_ticking,
                 chime_left: Callable[[], float] = sounds.chime_left,
                 is_playing: Callable[[], bool] = sounds.ticking) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.engine = ctx.focus
        self._start, self._stop, self._chime_left, self._is_playing = start, stop, chime_left, is_playing
        self.playing = False
        self.later = QTimer(self)  # start once the chime has finished
        self.later.setSingleShot(True)
        self.later.timeout.connect(self.sync)
        self.engine.changed.connect(self.sync)
        ctx.settings.changed.connect(lambda key, _v: self.sync() if key == "tick_sound" else None)
        self.sync()

    def wanted(self) -> bool:
        return (self.engine.running and self.engine.phase == Phase.FOCUS
                and bool(self.ctx.settings.get("tick_sound")))

    def sync(self, *_args) -> None:
        if not self.wanted():
            self.later.stop()
            if self.playing:
                self.playing = False
                self._stop()
            return
        if self.playing and self._is_playing():
            return
        self.playing = False  # e.g. the chime took over the sound device
        wait = self._chime_left()
        if wait > 0:
            self.later.start(int(wait * 1000) + 50)
            return
        self.playing = bool(self._start())
