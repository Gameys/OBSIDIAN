"""A tiny thread-agnostic observer used by services (keeps services Qt-free and testable)."""
from __future__ import annotations

import logging
from typing import Callable

log = logging.getLogger(__name__)


class Observable:
    def __init__(self) -> None:
        self._listeners: list[Callable[..., None]] = []

    def connect(self, fn: Callable[..., None]) -> None:
        if fn not in self._listeners:
            self._listeners.append(fn)

    def disconnect(self, fn: Callable[..., None]) -> None:
        if fn in self._listeners:
            self._listeners.remove(fn)

    def emit(self, *args) -> None:
        for fn in list(self._listeners):
            try:
                fn(*args)
            except Exception:  # a broken listener must never break the caller
                log.exception("Observer callback failed")
