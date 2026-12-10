"""Local bridge for status bars such as TopBar.

OBSIDIAN publishes its focus timer, the dashboard pep talk and today's focus numbers, and accepts
focus commands, so a bar can show and drive a session without opening the window.

Transport: newline-delimited JSON over a Windows named pipe that only the current Windows user can
open (QLocalServer.UserAccessOption). Nothing leaves the machine, and nothing is sent unless a bar is
connected. Turn it off in Settings → Privacy ("Share with TopBar").

Server → client: one ``{"type": "state", ...}`` line on connect and whenever something changes.
Client → server: ``{"cmd": "focus.toggle" | "focus.start" | "focus.pause" | "focus.skip" |
"focus.reset" | "quote.next" | "open" | "state", "page": "focus"}``

The countdown is not streamed: a running timer carries ``ends_at`` (Unix time) and the bar counts
down by itself, so the pipe stays quiet during a session.
"""
from __future__ import annotations

import getpass
import json
import logging
import time

from PySide6.QtCore import QObject, QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from obsidian.core.timeutil import local_today

log = logging.getLogger(__name__)

PROTOCOL = 1
MAX_BUFFER = 16 * 1024  # a client sending more than this without a newline is dropped
COMMANDS = {"focus.toggle", "focus.start", "focus.pause", "focus.skip", "focus.reset", "quote.next", "open",
            "state"}
STATS_KEYS = {"daily_focus_target_minutes", "focus_label_id"}


def pipe_name() -> str:
    try:
        user = getpass.getuser()
    except Exception:
        user = "user"
    return f"OBSIDIAN-bar-{user}"


class BarBridge(QObject):
    def __init__(self, ctx, hub, window=None, quote_source=None, name: str | None = None,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.hub = hub
        self.window = window
        self.quote_source = quote_source
        self.name = name or pipe_name()
        self.clients: dict[QLocalSocket, bytearray] = {}
        self._stats: dict | None = None
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.server.newConnection.connect(self._accept)
        self._push_timer = QTimer(self)  # coalesce bursts (e.g. skip = record + advance + emit)
        self._push_timer.setSingleShot(True)
        self._push_timer.setInterval(40)
        self._push_timer.timeout.connect(self._push)

        ctx.focus.changed.connect(self._on_focus)
        hub.focus_sessions_changed.connect(self._stats_dirty)
        hub.day_changed.connect(self._stats_dirty)
        hub.settings_changed.connect(self._on_setting)
        if quote_source is not None:
            quote_source.quote_changed.connect(lambda *_: self.schedule())
        if ctx.settings.get("bar_bridge"):
            self.start()

    # ---- server ---------------------------------------------------------------------
    @property
    def listening(self) -> bool:
        return self.server.isListening()

    def start(self) -> bool:
        if self.server.isListening():
            return True
        QLocalServer.removeServer(self.name)
        ok = self.server.listen(self.name)
        if not ok:
            log.warning("TopBar bridge could not listen on %s: %s", self.name, self.server.errorString())
        return ok

    def stop(self) -> None:
        for sock in list(self.clients):
            sock.disconnectFromServer()
        self.clients.clear()
        self.server.close()

    def _accept(self) -> None:
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            self.clients[sock] = bytearray()
            sock.readyRead.connect(lambda s=sock: self._read(s))
            sock.disconnected.connect(lambda s=sock: self._drop(s))
            self._send(sock, self.state())

    def _drop(self, sock: QLocalSocket) -> None:
        if self.clients.pop(sock, None) is not None:
            try:
                sock.deleteLater()
            except RuntimeError:  # already destroyed with the server (app shutting down)
                pass

    def _read(self, sock: QLocalSocket) -> None:
        buf = self.clients.get(sock)
        if buf is None:
            return
        buf += bytes(sock.readAll())
        while b"\n" in buf:
            line, _, rest = bytes(buf).partition(b"\n")
            buf[:] = rest
            self._handle(sock, line)
        if len(buf) > MAX_BUFFER:
            log.warning("TopBar bridge: dropping a client that sent an oversized message")
            sock.disconnectFromServer()

    def _send(self, sock: QLocalSocket, msg: dict) -> None:
        if sock.state() == QLocalSocket.LocalSocketState.ConnectedState:
            sock.write(json.dumps(msg, separators=(",", ":")).encode() + b"\n")
            sock.flush()

    # ---- commands -------------------------------------------------------------------
    def _handle(self, sock: QLocalSocket, line: bytes) -> None:
        try:
            msg = json.loads(line)
        except ValueError:
            return
        if not isinstance(msg, dict) or msg.get("cmd") not in COMMANDS:
            return
        cmd = msg["cmd"]
        eng = self.ctx.focus
        if cmd == "focus.toggle":
            eng.toggle()
        elif cmd == "focus.start":
            eng.start()
        elif cmd == "focus.pause":
            eng.pause()
        elif cmd == "focus.skip":
            eng.skip()
        elif cmd == "focus.reset":
            eng.reset()
        elif cmd == "quote.next" and self.quote_source is not None:
            self.quote_source.rotate(force=True)
        elif cmd == "open" and self.window is not None:
            self.window.show_and_raise()
            page = msg.get("page")
            if isinstance(page, str) and page in getattr(self.window, "page_widgets", {}):
                self.window.navigate(page)
        elif cmd == "state":
            self._send(sock, self.state())

    # ---- state ----------------------------------------------------------------------
    def _on_focus(self, _snapshot) -> None:
        self.schedule()

    def _stats_dirty(self, *_args) -> None:
        self._stats = None
        self.schedule()

    def _on_setting(self, key: str, value) -> None:
        if key == "bar_bridge":
            self.start() if value else self.stop()
        elif key in STATS_KEYS:
            self._stats_dirty()
        elif key == "pep_talk":
            self.schedule()

    def schedule(self) -> None:
        if self.clients:
            self._push_timer.start()

    def _push(self) -> None:
        if not self.clients:
            return
        msg = self.state()
        for sock in list(self.clients):
            self._send(sock, msg)

    def state(self) -> dict:
        eng = self.ctx.focus
        snap = eng.snapshot()
        label = None
        if self.ctx.labels is not None:
            current = self.ctx.labels.current
            label = current.name if current is not None else None
        focus = {
            "phase": snap.phase.value,
            "phase_label": snap.phase.label,
            "running": snap.running,
            "remaining": round(snap.remaining, 1),
            "duration": snap.duration,
            "elapsed": round(eng.elapsed(), 1),
            "ends_at": round(time.time() + snap.remaining, 2) if snap.running else None,
            "cycle_position": snap.cycle_position,
            "cycle_length": snap.cycle_length,
            "label": label,
        }
        quote = None
        if self.quote_source is not None and self.ctx.settings.get("pep_talk"):
            text, mood = self.quote_source.current_quote()
            if text:
                quote = {"text": text, "mood": mood}
        return {"type": "state", "protocol": PROTOCOL, "focus": focus, "quote": quote, "stats": self.stats()}

    def stats(self) -> dict:
        """Today's numbers (recorded sessions only; the bar adds a running session itself)."""
        if self._stats is None:
            a = self.ctx.analytics
            today = local_today()
            sessions = a.focus.between(today, today, kind="focus")
            fs = a.focus_stats(today)
            self._stats = {
                "today_minutes": round(sum(s.actual_seconds for s in sessions) / 60, 1),
                "sessions_today": len(sessions),
                "completed_today": sum(1 for s in sessions if s.completed),
                "target_minutes": float(self.ctx.settings.get("daily_focus_target_minutes")),
                "week_minutes": round(a.focus_minutes_this_week(today), 1),
                "streak_days": fs.focus_day_streak,
                "best_day_minutes": round(fs.best_day_minutes, 1),
                "total_sessions": fs.total_sessions,
            }
        return self._stats
