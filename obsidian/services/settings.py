"""Typed application preferences persisted in SQLite."""
from __future__ import annotations

from typing import Any

from obsidian.core.observable import Observable
from obsidian.core.validation import clean_int
from obsidian.storage.repositories import SettingsRepository

DEFAULTS: dict[str, Any] = {
    "onboarded": False,
    "close_to_tray": True,          # closing the window keeps OBSIDIAN running in the tray
    "minimize_to_tray": False,      # minimising hides the taskbar button (tray only)
    "start_minimized": False,       # when launched at login, stay in the tray
    "always_on_top": False,
    "focus_minutes": 25,
    "short_break_minutes": 5,
    "long_break_minutes": 15,
    "focus_seconds": None,          # exact phase lengths (None: fall back to the *_minutes value)
    "short_break_seconds": None,
    "long_break_seconds": None,
    "sessions_before_long_break": 4,
    "auto_start_breaks": True,
    "auto_start_focus": False,
    "daily_focus_target_minutes": 240,
    "daily_task_target": 5,
    "notifications": True,
    "tick_sound": True,             # soft clock tick each second of a running focus session
    "window_geometry": None,
    "window_state": None,
    "tray_hint_shown": False,
    "widget_enabled": False,        # compact desktop widget visible
    "widget_on_top": False,         # True: float above windows; False: sit on the desktop layer
    "widget_position": None,        # [x, y] of the widget's top-left corner (pre-1.9 single widget)
    "desktop_widgets": [],          # list of widget configs: sections, x, y, w, on_top (ui/widget.py)
    "theme_preset": "obsidian",     # colour preset (see ui/theme.py PRESETS)
    "theme_overrides": {},          # {"ACCENT"|"BG"|"PANEL"|"TEXT": "#RRGGBB"}
    "app_name": "OBSIDIAN",         # display name shown everywhere in the UI
    "custom_logo": False,           # use branding/logo.png instead of the built-in mark
    "hide_emails": False,           # mask email addresses everywhere in the UI
    "focus_label_id": None,         # label the next focus session is logged under
    "agenda_tasks": False,          # mirror calendar events into the task list
    "pep_talk": True,               # rotating one-liner on the dashboard
    "bar_bridge": True,             # share focus timer, pep talk and today's focus with TopBar (local pipe)
    "heatmap_style": "theme",       # contribution-graph colours (see ui/theme.py HEATMAP_STYLES)
    "heatmap_color": "#3DD35A",     # base colour for the "custom" graph style
}

MAX_DURATION_SECONDS = 99 * 3600 + 59 * 60 + 59  # 99:59:59
# Phase lengths are stored in seconds; the older whole-minute keys still work and feed them.
SECONDS_KEYS = {"focus_seconds": "focus_minutes", "short_break_seconds": "short_break_minutes",
                "long_break_seconds": "long_break_minutes"}
MINUTES_TO_SECONDS = {v: k for k, v in SECONDS_KEYS.items()}

_INT_RULES = {
    "focus_seconds": (1, MAX_DURATION_SECONDS),
    "short_break_seconds": (1, MAX_DURATION_SECONDS),
    "long_break_seconds": (1, MAX_DURATION_SECONDS),
    "focus_minutes": (1, 180),
    "short_break_minutes": (1, 60),
    "long_break_minutes": (1, 120),
    "sessions_before_long_break": (1, 12),
    "daily_focus_target_minutes": (15, 960),
    "daily_task_target": (1, 50),
}


class SettingsService:
    def __init__(self, repo: SettingsRepository) -> None:
        self.repo = repo
        self.changed = Observable()  # emits (key, value)

    def get(self, key: str) -> Any:
        if key in SECONDS_KEYS:
            value = self.repo.get(key, None)
            return int(value) if value is not None else int(self.get(SECONDS_KEYS[key])) * 60
        return self.repo.get(key, DEFAULTS.get(key))

    def set(self, key: str, value: Any) -> None:
        if key in _INT_RULES:
            lo, hi = _INT_RULES[key]
            field = ("Duration" if key in SECONDS_KEYS else key.replace("_", " ").capitalize())
            value = clean_int(value, field=field, minimum=lo, maximum=hi)
            if key in MINUTES_TO_SECONDS:  # a whole-minute length also sets the exact one
                self.set(MINUTES_TO_SECONDS[key], value * 60)
        elif key in DEFAULTS and isinstance(DEFAULTS[key], bool):
            value = bool(value)
        stored = self.get(key) if key in SECONDS_KEYS else self.repo.get(key, DEFAULTS.get(key))
        if stored == value and not (key in SECONDS_KEYS and self.repo.get(key, None) is None):
            return
        self.repo.set(key, value)
        self.changed.emit(key, value)

    def __getitem__(self, key: str) -> Any:
        return self.get(key)
