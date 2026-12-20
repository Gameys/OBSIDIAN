"""Dashboard music card: what's playing, controlled by tapping it."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QVBoxLayout, QWidget

from obsidian.ui import icons, privacy, theme
from obsidian.ui.music import ElidedLabel, cover_pixmap, music_hub, time_text
from obsidian.ui.widgets import Card, label

TAP_WAIT_MS = 300      # how long to wait for another tap before acting
FLASH_MS = 900         # how long the skip / back icon stays up
ART = 64
ACTIONS = {1: "toggle", 2: "next", 3: "prev"}
HINT = "Tap: pause or play  ·  Double tap: skip  ·  Triple tap: go back"


class MusicCard(Card):
    """Tap to pause or play, double tap to skip, triple tap to go back."""

    def __init__(self, parent: QWidget | None = None) -> None:
        self.source = label("", "faint")
        super().__init__("Music", self.source, parent=parent)
        self.hub = music_hub()
        self._taps = 0
        self._ignore_until = 0.0
        self._flash = ""
        self._art_data: object = object()
        self._icon_key: tuple = ()

        row = QHBoxLayout()
        row.setSpacing(16)
        self.art = QLabel()
        self.art.setFixedSize(ART, ART)
        row.addWidget(self.art)
        col = QVBoxLayout()
        col.setSpacing(3)
        col.addStretch(1)
        self.title = ElidedLabel()
        self.title.setFont(theme.font(15, QFont.Weight.DemiBold, -0.1))
        self.sub = ElidedLabel()
        self.sub.setFont(theme.font(12))
        self.sub.setStyleSheet(f"color: {theme.TEXT_2};")
        col.addWidget(self.title)
        col.addWidget(self.sub)
        col.addStretch(1)
        row.addLayout(col, 1)
        self.icon = QLabel()
        self.icon.setFixedSize(28, 28)
        row.addWidget(self.icon)
        self.body.addLayout(row)

        times = QHBoxLayout()
        times.setSpacing(10)
        self.pos = label("", "faint")
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.dur = label("", "faint")
        times.addWidget(self.pos)
        times.addWidget(self.bar, 1)
        times.addWidget(self.dur)
        self.body.addLayout(times)
        for w in self.findChildren(QWidget):  # every tap lands on the card itself
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self.tap_timer = QTimer(self)
        self.tap_timer.setSingleShot(True)
        self.tap_timer.setInterval(TAP_WAIT_MS)
        self.tap_timer.timeout.connect(self._act)
        self.flash_timer = QTimer(self)
        self.flash_timer.setSingleShot(True)
        self.flash_timer.setInterval(FLASH_MS)
        self.flash_timer.timeout.connect(self._end_flash)
        self.clock = QTimer(self)
        self.clock.setInterval(1000)
        self.clock.timeout.connect(self._tick)
        self.hub.changed.connect(self.render_state)
        self.render_state(self.hub.state)

    # ---- taps -------------------------------------------------------------------
    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        if time.monotonic() < self._ignore_until:  # a fourth quick tap isn't a new "pause"
            return
        self._taps += 1
        if self._taps >= max(ACTIONS):
            self._ignore_until = time.monotonic() + TAP_WAIT_MS / 1000
            self.tap_timer.stop()
            self._act()
        else:
            self.tap_timer.start()

    def mouseDoubleClickEvent(self, event) -> None:  # Qt reports every second quick press as this
        self.mousePressEvent(event)

    def _act(self) -> None:
        taps, self._taps = self._taps, 0
        state = self.hub.state
        if not self.hub.available or taps not in ACTIONS:
            return
        if not state.active:
            self.hub.open_player()
            return
        action = ACTIONS[taps]
        if not {"toggle": state.can_toggle, "next": state.can_next, "prev": state.can_prev}[action]:
            return  # e.g. radio and some videos can't skip
        if action != "toggle":
            self._flash = action
            self.flash_timer.start()
        self.hub.command(action)
        self._show_icon()

    def _end_flash(self) -> None:
        self._flash = ""
        self._show_icon()

    # ---- display ----------------------------------------------------------------
    def render_state(self, np_) -> None:
        if not self.hub.available:
            title, sub, tip = "Music unavailable", "Needs Windows 10 or later", ""
        elif np_.active:
            title, tip = np_.title or "Unknown title", HINT
            sub = " — ".join(x for x in (np_.artist, np_.album) if x)
        else:
            title, sub, tip = "Nothing playing", "Tap to open Apple Music", ""
        self.title.set_full_text(privacy.mask(title))
        self.sub.set_full_text(privacy.mask(sub))
        self.title.setStyleSheet(f"color: {theme.TEXT if np_.active else theme.TEXT_2};")
        self.source.setText(np_.app_name if np_.active else "")
        self.setToolTip(tip)
        if self._art_data is not np_.art:
            self._art_data = np_.art
            self.art.setPixmap(cover_pixmap(self.hub.art_image(), ART, 10))
        timed = np_.active and np_.duration > 0
        for w in (self.pos, self.bar, self.dur):
            w.setVisible(timed)
        self._show_icon()
        self._tick()

    def _show_icon(self) -> None:
        state = self.hub.state
        name = self._flash or ("pause" if state.playing else "play") if state.active else ""
        key = (name, bool(self._flash))
        if key == self._icon_key:
            return
        self._icon_key = key
        if name:
            self.icon.setPixmap(icons.pixmap(name, 26, theme.ACCENT_HI if self._flash else theme.TEXT_2))
        else:
            self.icon.clear()

    def _tick(self) -> None:
        state = self.hub.state
        if state.active and state.duration > 0:
            at = state.position_now()
            self.pos.setText(time_text(at))
            self.dur.setText(time_text(state.duration))
            self.bar.setValue(int(1000 * at / state.duration))

    # ---- only listen while on screen ------------------------------------------------
    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.hub.hold(self)
        self.clock.start()
        self.render_state(self.hub.state)

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self.hub.release(self)
        self.clock.stop()
