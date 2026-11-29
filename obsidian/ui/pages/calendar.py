"""Calendar: agenda of cached events and per-calendar visibility."""
from __future__ import annotations

from datetime import timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QBoxLayout, QHBoxLayout, QVBoxLayout, QWidget

from obsidian.core.timeutil import local_today
from obsidian.ui import theme
from obsidian.ui import privacy
from obsidian.ui.hub import Hub, Page
from obsidian.ui.rows import EventRow, relative_day
from obsidian.ui.widgets import (
    Card, Dot, EmptyState, PageHeader, SegmentBar, ToggleSwitch, button, clear_layout, label, scroll_page,
)

SOURCE_NAMES = {"google": "Google", "icloud": "iCloud"}


class CalendarPage(Page):
    def __init__(self, ctx, hub: Hub, parent: QWidget | None = None) -> None:
        super().__init__(ctx, hub, parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        area, lay = scroll_page()
        root.addWidget(area)
        self.scroll_layout = lay

        self.header = PageHeader("Calendar", "Your schedule, synced every five minutes and available offline.")
        self.status = label("", "statusPill")
        self.sync_btn = button("Sync now", "", "refresh")
        self.sync_btn.clicked.connect(hub.sync.sync_now)
        self.header.right.addWidget(self.status)
        self.header.right.addWidget(self.sync_btn)
        lay.addWidget(self.header)

        self.row = row = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        row.setSpacing(18)
        lay.addLayout(row, 1)

        # Agenda
        self.range = SegmentBar([("1", "Today"), ("7", "7 days"), ("14", "14 days"), ("30", "30 days")], "14")
        self.range.changed.connect(lambda _k: self.refresh())
        self.agenda_card = Card("Agenda", self.range)
        self.agenda = QVBoxLayout()
        self.agenda.setSpacing(2)
        self.agenda_card.body.addLayout(self.agenda)
        self.agenda_card.body.addStretch(1)
        row.addWidget(self.agenda_card, 3)

        # Calendars
        side = QVBoxLayout()
        side.setSpacing(18)
        manage = button("Accounts", "ghost", "settings")
        manage.clicked.connect(lambda: hub.navigate("settings"))
        self.cal_card = Card("Calendars", manage)
        self.cal_list = QVBoxLayout()
        self.cal_list.setSpacing(4)
        self.cal_card.body.addLayout(self.cal_list)
        side.addWidget(self.cal_card)
        side.addStretch(1)
        sw = QWidget()
        sw.setLayout(side)
        side.setContentsMargins(0, 0, 0, 0)
        sw.setMinimumWidth(300)
        sw.setMaximumWidth(380)
        self.side = sw
        row.addWidget(sw, 0, Qt.AlignmentFlag.AlignTop)
        lay.addStretch(1)

        hub.calendar_changed.connect(self.mark_dirty)
        hub.day_changed.connect(self.mark_dirty)
        hub.sync.status_changed.connect(self._status)
        self._status(hub.sync.state, hub.sync.text)

    def apply_mode(self, mode: str) -> None:
        compact = mode == "compact"
        self.row.setDirection(QBoxLayout.Direction.TopToBottom if compact else QBoxLayout.Direction.LeftToRight)
        self.side.setMinimumWidth(0 if compact else 300)
        self.side.setMaximumWidth(16777215 if compact else 380)
        self.compact = compact
        self.range.set_labels({"7": "7d", "14": "14d", "30": "30d"} if compact
                              else {"7": "7 days", "14": "14 days", "30": "30 days"})
        self._status(self.hub.sync.state, self.hub.sync.text)

    def _status(self, state: str, text: str) -> None:
        color = {"ok": theme.SUCCESS, "syncing": theme.ACCENT, "offline": theme.WARNING, "auth": theme.DANGER,
                 "error": theme.DANGER}.get(state, theme.TEXT_3)
        self.status.setText(f"● {text}" if text else "")
        self.status.setStyleSheet(f"color: {color};")
        self.status.setVisible(bool(text) and not getattr(self, "compact", False))
        self.sync_btn.setEnabled(state != "syncing")

    def _toggle(self, source: str, cal_id: str, on: bool) -> None:
        self.ctx.calendar.set_calendar_enabled(source, cal_id, on)
        self.refresh()
        self.hub.calendar_changed.emit()
        if on:
            self.hub.sync.sync_now()

    def refresh(self) -> None:
        # calendars
        clear_layout(self.cal_list)
        cals = self.ctx.calendar.calendars()
        if not cals:
            self.cal_list.addWidget(label("No calendars yet. Connect Google Calendar or iCloud in Settings, "
                                          "then sync.", "muted", wrap=True))
            connect = button("Connect a calendar", "primary", "arrow-right")
            connect.clicked.connect(lambda: self.hub.navigate("settings"))
            self.cal_list.addWidget(connect, 0, Qt.AlignmentFlag.AlignLeft)
        last_source = None
        for c in cals:
            if c.source != last_source:
                last_source = c.source
                hdr = label(f"{SOURCE_NAMES.get(c.source, c.source).upper()}  ·  {privacy.mask(c.account)}", "dayHeader")
                hdr.setContentsMargins(0, 8, 0, 2)
                self.cal_list.addWidget(hdr)
            r = QHBoxLayout()
            r.setContentsMargins(4, 4, 0, 4)
            r.setSpacing(10)
            r.addWidget(Dot(c.color, 9))
            name = label(privacy.mask(c.name), "body")
            name.setToolTip(privacy.mask(c.name))
            r.addWidget(name, 1)
            sw = ToggleSwitch(c.enabled)
            sw.toggled.connect(lambda on, s=c.source, i=c.calendar_id: self._toggle(s, i, on))
            r.addWidget(sw)
            w = QWidget()
            w.setLayout(r)
            self.cal_list.addWidget(w)

        # agenda
        clear_layout(self.agenda)
        days = int(self.range.current)
        today = local_today()
        events = self.ctx.calendar.upcoming(days=days, limit=400)
        if days == 1:
            events = [e for e in events if e.start.astimezone().date() <= today]
        if not events:
            msg = "Nothing scheduled." if cals else "Connect a calendar to see your events here."
            self.agenda.addWidget(EmptyState("calendar", "No events", msg))
            return
        by_day: dict = {}
        for e in events:
            start_day = max(e.start.astimezone().date(), today)
            last_day = (e.end - timedelta(seconds=1)).astimezone().date() if e.all_day else start_day
            d = start_day
            while d <= min(last_day, today + timedelta(days=days - 1)):
                by_day.setdefault(d, []).append(e)
                d += timedelta(days=1)
        first = True
        for d in sorted(by_day):
            rel = relative_day(d, today)
            name = rel if rel in ("Today", "Tomorrow") else d.strftime("%A")
            hdr = label(f"{name.upper()}  ·  {d.day} {d:%b}", "dayHeader")
            hdr.setContentsMargins(8, 0 if first else 14, 0, 4)
            first = False
            self.agenda.addWidget(hdr)
            for e in sorted(by_day[d], key=lambda x: (not x.all_day, x.start)):
                self.agenda.addWidget(EventRow(e))
