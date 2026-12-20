"""Qt side of "now playing": one shared watcher for every Music widget section."""
from __future__ import annotations

from dataclasses import replace
from typing import Callable

from PySide6.QtCore import QObject, QRectF, QSize, Qt, Signal, Slot
from PySide6.QtGui import QColor, QFontMetrics, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QLabel, QSizePolicy

from obsidian.integrations.media_session import (
    PAUSED, PLAYING, MediaSessionWatcher, NowPlaying, media_available, open_apple_music,
)
from obsidian.ui import icons, theme


class MusicHub(QObject):
    """Holds the latest :class:`NowPlaying`; polls Windows only while a Music section exists."""
    changed = Signal(object)
    _incoming = Signal(object)  # from the watcher thread; delivered on the UI thread

    def __init__(self, watcher_factory: Callable | None = None, available: bool | None = None,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.state = NowPlaying()
        self.available = media_available() if available is None else available
        self._users = 0
        self._holders: set[int] = set()  # widgets that only listen while visible
        self._art_cache: tuple[bytes | None, QImage | None] = (None, None)
        self._incoming.connect(self._apply, Qt.ConnectionType.QueuedConnection)
        factory = watcher_factory or MediaSessionWatcher
        self.watcher = factory(self._incoming.emit, lambda: self._users > 0 or bool(self._holders))
        self._started = False

    # ---- users ---------------------------------------------------------------------
    def attach(self, widget: QObject) -> None:
        """Keep listening until ``widget`` is destroyed."""
        self._users += 1
        widget.destroyed.connect(self._detach)
        self._listen()

    def hold(self, widget: QObject) -> None:
        """Keep listening until ``release(widget)``."""
        self._holders.add(id(widget))
        self._listen()

    def release(self, widget: QObject) -> None:
        self._holders.discard(id(widget))

    def _listen(self) -> None:
        if self.available and not self._started:
            self._started = bool(self.watcher.start())
        self.watcher.poke()

    @Slot()
    def _detach(self, *_args) -> None:
        self._users = max(0, self._users - 1)

    def shutdown(self) -> None:
        if self._started:
            self.watcher.stop()
            self._started = False

    # ---- state ---------------------------------------------------------------------
    @Slot(object)
    def _apply(self, np_: NowPlaying) -> None:
        self.state = np_
        self.changed.emit(np_)

    def command(self, name: str) -> None:
        st = self.state
        if name == "toggle" and st.active:  # feel instant; the next poll confirms it
            import time
            flipped = PAUSED if st.playing else PLAYING
            self._apply(replace(st, status=flipped, position=st.position_now(), sampled_at=time.monotonic()))
        self.watcher.command(name)

    def art_image(self) -> QImage | None:
        data = self.state.art
        if not data:
            return None
        if self._art_cache[0] is not data:
            img = QImage.fromData(data)
            self._art_cache = (data, None if img.isNull() else img)
        return self._art_cache[1]

    @staticmethod
    def open_player() -> bool:
        return open_apple_music()


_HUB: MusicHub | None = None


def music_hub() -> MusicHub:
    global _HUB
    if _HUB is None:
        _HUB = MusicHub()
    return _HUB


def set_music_hub(hub: MusicHub | None) -> None:
    """Swap the shared hub (tests)."""
    global _HUB
    if _HUB is not None and _HUB is not hub:
        _HUB.shutdown()
    _HUB = hub


def time_text(seconds: float) -> str:
    s = max(0, int(seconds))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def cover_pixmap(image: QImage | None, size: int, radius: float) -> QPixmap:
    """Square, rounded album art (or a placeholder with a note)."""
    ratio = 2.0
    pm = QPixmap(int(size * ratio), int(size * ratio))
    pm.setDevicePixelRatio(ratio)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), radius, radius)
    p.setClipPath(path)
    if image is not None:
        scaled = image.scaled(QSize(int(size * ratio), int(size * ratio)),
                              Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                              Qt.TransformationMode.SmoothTransformation)
        x = (scaled.width() / ratio - size) / 2
        y = (scaled.height() / ratio - size) / 2
        p.drawImage(QRectF(-x, -y, scaled.width() / ratio, scaled.height() / ratio), scaled)
    else:
        p.fillRect(QRectF(0, 0, size, size), QColor(theme.PANEL_3))
        note = int(size * 0.46)
        p.drawPixmap(int((size - note) / 2), int((size - note) / 2), icons.pixmap("music", note, theme.TEXT_3))
    p.end()
    return pm


class ElidedLabel(QLabel):
    """One line of text that shortens with '…' instead of widening its window."""

    def __init__(self, text: str = "", parent=None) -> None:
        super().__init__(parent)
        self._full = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(1)
        self.set_full_text(text)

    def set_full_text(self, text: str) -> None:
        self._full = text or ""
        self.setToolTip(self._full if len(self._full) > 24 else "")
        self._elide()

    def full_text(self) -> str:
        return self._full

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        width = max(10, self.width())
        self.setText(QFontMetrics(self.font()).elidedText(self._full, Qt.TextElideMode.ElideRight, width))
