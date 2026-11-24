"""UI-wide event hub: turns service observers into Qt signals and exposes window helpers."""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QWidget

from obsidian.context import AppContext
from obsidian.ui.controllers import FocusController, SyncController


class Hub(QObject):
    tasks_changed = Signal()
    goals_changed = Signal()
    focus_sessions_changed = Signal()
    calendar_changed = Signal()
    settings_changed = Signal(str, object)
    day_changed = Signal()
    update_available = Signal(str)  # path of a pending build, or "" when none

    def __init__(self, ctx: AppContext, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.sync = SyncController(ctx, self)
        self.focus = FocusController(ctx, self)
        ctx.tasks.changed.connect(self.tasks_changed.emit)
        ctx.goals.changed.connect(self.goals_changed.emit)
        ctx.settings.changed.connect(self.settings_changed.emit)
        self.focus.sessions_changed.connect(self.focus_sessions_changed.emit)
        self.sync.finished.connect(lambda _r: self.calendar_changed.emit())
        self._toast: Callable[[str, str], None] = lambda text, kind="info": None
        self._navigate: Callable[[str], None] = lambda key: None

    def toast(self, text: str, kind: str = "info") -> None:
        self._toast(text, kind)

    def navigate(self, key: str) -> None:
        self._navigate(key)


class Page(QWidget):
    """Base page: refreshes immediately when visible, otherwise lazily on next show."""

    def __init__(self, ctx: AppContext, hub: Hub, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("page")
        self.ctx = ctx
        self.hub = hub
        self._dirty = True

    def refresh(self) -> None:  # override
        pass

    def mark_dirty(self, *_args) -> None:
        if self.isVisible():
            self._dirty = False
            self.refresh()
        else:
            self._dirty = True

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._dirty:
            self._dirty = False
            self.refresh()
