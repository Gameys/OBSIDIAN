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
    labels_changed = Signal()
    notes_changed = Signal()
    ratings_changed = Signal()
    mode = "wide"  # responsive layout: wide | medium | compact (set by the main window)

    def __init__(self, ctx: AppContext, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.sync = SyncController(ctx, self)
        self.focus = FocusController(ctx, self)
        ctx.tasks.changed.connect(self.tasks_changed.emit)
        ctx.goals.changed.connect(self.goals_changed.emit)
        ctx.settings.changed.connect(self.settings_changed.emit)
        if ctx.labels is not None:
            ctx.labels.changed.connect(self.labels_changed.emit)
        if ctx.notes is not None:
            ctx.notes.changed.connect(self.notes_changed.emit)
        if ctx.ratings is not None:
            ctx.ratings.changed.connect(self.ratings_changed.emit)
        self.focus.sessions_changed.connect(self.focus_sessions_changed.emit)
        self.sync.finished.connect(lambda _r: self.calendar_changed.emit())
        # Agenda as tasks: keep event tasks in step with the calendar
        self.calendar_changed.connect(self.sync_agenda_tasks)
        self.day_changed.connect(self.sync_agenda_tasks)
        ctx.settings.changed.connect(self._on_agenda_setting)
        self.sync_agenda_tasks()  # from the cached calendar at startup
        self._toast: Callable[[str, str], None] = lambda text, kind="info": None
        self._navigate: Callable[[str], None] = lambda key: None

    def sync_agenda_tasks(self) -> None:
        if self.ctx.agenda is not None:
            try:
                self.ctx.agenda.sync()
            except Exception:  # never let agenda linking break the UI
                import logging
                logging.getLogger(__name__).exception("Agenda task sync failed")

    def _on_agenda_setting(self, key: str, value) -> None:
        if key == "agenda_tasks" and self.ctx.agenda is not None:
            self.ctx.agenda.sync() if value else self.ctx.agenda.unlink()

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

    def set_mode(self, mode: str) -> None:
        """Apply a responsive layout mode. Pages override ``apply_mode`` for their own reflow."""
        scroll = getattr(self, "scroll_layout", None)
        if scroll is not None:
            scroll.setContentsMargins(*({"compact": (16, 16, 16, 20), "medium": (24, 22, 24, 28)}
                                        .get(mode, (36, 30, 36, 36))))
            scroll.setSpacing(12 if mode == "compact" else 18)
        header = getattr(self, "header", None)
        if header is not None:
            header.subtitle.setVisible(mode != "compact")
            header.title.setStyleSheet("font-size: 20px;" if mode == "compact" else "")
        self.apply_mode(mode)
        if self.isVisible():
            self.refresh()
        else:
            self._dirty = True

    def apply_mode(self, mode: str) -> None:  # override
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
