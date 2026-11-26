"""Focus: Pomodoro timer, durations and session tracking."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout, QWidget

from obsidian.core.timeutil import format_hours, local_today
from obsidian.core.validation import ValidationError
from obsidian.services.focus import FocusSnapshot, Phase
from obsidian.storage.repositories import FocusRepository
from obsidian.ui import icons, theme
from obsidian.ui.activity import ActivityCard
from obsidian.ui.labels import LabelBreakdownCard, LabelPicker, dot_icon
from obsidian.ui.hub import Hub, Page
from obsidian.ui.widgets import (
    ResponsiveGrid,
    Card, Dot, PageHeader, ProgressRing, SegmentBar, SettingRow, ToggleSwitch, button, clear_layout, label,
    scroll_page,
)


PHASE_KEYS = {Phase.FOCUS: "focus_minutes", Phase.SHORT_BREAK: "short_break_minutes",
              Phase.LONG_BREAK: "long_break_minutes"}
PRESETS = {Phase.FOCUS: [25, 45, 60, 15, 90], Phase.SHORT_BREAK: [5, 10, 3, 15],
           Phase.LONG_BREAK: [15, 20, 30, 10]}


def mmss(seconds: float) -> str:
    s = int(round(seconds))
    return f"{s // 60:02d}:{s % 60:02d}"


class FocusPage(Page):
    def __init__(self, ctx, hub: Hub, parent: QWidget | None = None) -> None:
        super().__init__(ctx, hub, parent)
        self.engine = ctx.focus
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        area, lay = scroll_page()
        root.addWidget(area)
        self.scroll_layout = lay
        self.header = PageHeader("Focus", "Deep work in focused intervals, with breaks in between.")
        lay.addWidget(self.header)

        self.grid = grid = ResponsiveGrid()
        lay.addLayout(grid)

        # Timer -------------------------------------------------------------
        self.timer_card = Card(padding=28)
        tl = self.timer_card.body
        top = QHBoxLayout()
        top.addStretch(1)
        self.phases = SegmentBar([(p.value, p.label) for p in Phase], Phase.FOCUS.value)
        self.phases.changed.connect(lambda k: self.engine.select_phase(Phase(k)))
        top.addWidget(self.phases)
        top.addStretch(1)
        tl.addLayout(top)
        tl.addSpacing(8)
        label_row = QHBoxLayout()
        label_row.addStretch(1)
        self.label_caption = label("Focusing on", "muted")
        label_row.addWidget(self.label_caption)
        self.label_picker = LabelPicker(ctx, hub)
        label_row.addWidget(self.label_picker)
        label_row.addStretch(1)
        tl.addLayout(label_row)
        tl.addSpacing(6)
        ring_row = QHBoxLayout()
        ring_row.addStretch(1)
        self.ring = ProgressRing(280, 12)
        self.ring.text_px = 64
        ring_row.addWidget(self.ring)
        ring_row.addStretch(1)
        tl.addLayout(ring_row)
        tl.addSpacing(6)
        self.cycle_row = QHBoxLayout()
        self.cycle_row.setSpacing(8)
        cyc = QWidget()
        cyc.setLayout(self.cycle_row)
        self.cycle_label = label("", "faint")
        crow = QHBoxLayout()
        crow.addStretch(1)
        crow.addWidget(cyc)
        crow.addSpacing(6)
        crow.addWidget(self.cycle_label)
        crow.addStretch(1)
        tl.addLayout(crow)
        tl.addSpacing(10)
        controls = QHBoxLayout()
        controls.setSpacing(10)
        controls.addStretch(1)
        self.reset_btn = button("Reset", "", "reset")
        self.reset_btn.clicked.connect(self.engine.reset)
        self.start_btn = button("Start", "primary", "play")
        self.start_btn.setMinimumWidth(150)
        self.start_btn.setIconSize(QSize(14, 14))
        self.start_btn.clicked.connect(self.engine.toggle)
        self.skip_btn = button("Skip", "", "skip")
        self.skip_btn.clicked.connect(self.engine.skip)
        controls.addWidget(self.reset_btn)
        controls.addWidget(self.start_btn)
        controls.addWidget(self.skip_btn)
        controls.addStretch(1)
        tl.addLayout(controls)
        hint = label("Space to start or pause", "faint")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tl.addWidget(hint)

        # Session length: type any duration, or pick a preset (applies to the selected phase)
        tl.addSpacing(8)
        length_row = QHBoxLayout()
        length_row.setSpacing(6)
        length_row.addStretch(1)
        self.length_label = label("Length", "muted")
        length_row.addWidget(self.length_label)
        self.length_spin = QSpinBox()
        self.length_spin.setRange(1, 180)
        self.length_spin.setSuffix(" min")
        self.length_spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.length_spin.setFixedWidth(92)
        self.length_spin.setKeyboardTracking(False)  # apply when typing is finished
        self.length_spin.setToolTip("Type the number of minutes you want, then press Enter")
        self.length_spin.valueChanged.connect(self._set_length)
        length_row.addWidget(self.length_spin)
        self.preset_buttons: list[QPushButton] = []
        for _ in range(5):
            b = QPushButton()
            b.setObjectName("segment")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, btn=b: self._set_length(int(btn.property("minutes"))))
            self.preset_buttons.append(b)
            length_row.addWidget(b)
        length_row.addStretch(1)
        tl.addLayout(length_row)
        grid.add("timer", self.timer_card)

        # Today ---------------------------------------------------------------
        self.today_card = Card("Today")
        trow = QHBoxLayout()
        self.today_total = label("", "statValue")
        self.today_target = label("", "muted")
        tcol = QVBoxLayout()
        tcol.addWidget(self.today_total)
        tcol.addWidget(self.today_target)
        trow.addLayout(tcol)
        trow.addStretch(1)
        self.today_card.body.addLayout(trow)
        self.session_list = QVBoxLayout()
        self.session_list.setSpacing(0)
        self.today_card.body.addLayout(self.session_list)
        self.today_card.body.addStretch(1)
        grid.add("today", self.today_card)

        # Durations ------------------------------------------------------------
        self.cfg_card = Card("Timer settings")
        self.spins: dict[str, QSpinBox] = {}
        for key, title, lo, hi, suffix in (
            ("focus_minutes", "Focus", 1, 180, " min"),
            ("short_break_minutes", "Short break", 1, 60, " min"),
            ("long_break_minutes", "Long break", 1, 120, " min"),
            ("sessions_before_long_break", "Sessions before long break", 1, 12, ""),
        ):
            spin = QSpinBox()
            spin.setRange(lo, hi)
            spin.setSuffix(suffix)
            spin.setFixedWidth(96)
            spin.setAlignment(Qt.AlignmentFlag.AlignRight)
            spin.setValue(int(ctx.settings.get(key)))
            spin.valueChanged.connect(lambda v, k=key: self._set(k, v))
            self.spins[key] = spin
            self.cfg_card.body.addWidget(SettingRow(title, "", spin))
        self.toggles: dict[str, ToggleSwitch] = {}
        for key, title in (("auto_start_breaks", "Auto-start breaks"), ("auto_start_focus", "Auto-start focus"),
                           ("notifications", "Break notifications")):
            sw = ToggleSwitch(bool(ctx.settings.get(key)))
            sw.toggled.connect(lambda v, k=key: self._set(k, v))
            self.toggles[key] = sw
            self.cfg_card.body.addWidget(SettingRow(title, "", sw))
        grid.add("cfg", self.cfg_card)
        grid.define("wide", 2, [("timer", 0, 0, 2, 1), ("today", 0, 1, 1, 1), ("cfg", 1, 1, 1, 1)])
        grid.define("compact", 1, [("timer", 0, 0, 1, 1), ("today", 1, 0, 1, 1)])
        grid.apply("wide")
        self.by_label = LabelBreakdownCard(ctx, hub)
        lay.addWidget(self.by_label)
        self.activity = ActivityCard(ctx, hub, "focus", False, "Focus · last 12 months", goal_editor=True)
        lay.addWidget(self.activity)
        hub.labels_changed.connect(self.mark_dirty)
        lay.addStretch(1)

        self.space = QShortcut(QKeySequence(Qt.Key.Key_Space), self)
        self.space.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.space.activated.connect(self.engine.toggle)

        hub.focus.tick.connect(self.render)
        hub.focus_sessions_changed.connect(self.mark_dirty)
        hub.day_changed.connect(self.mark_dirty)
        hub.settings_changed.connect(self._on_setting)
        self.render(self.engine.snapshot())

    def apply_mode(self, mode: str) -> None:
        self.grid.apply(mode)
        compact = mode == "compact"
        size = 210 if compact else 280
        self.ring.setFixedSize(size, size)
        self.ring.text_px = 46 if compact else 64
        self.ring.update()
        margin = 16 if compact else 28
        self.timer_card.outer.setContentsMargins(margin, margin - 2, margin, margin)
        self.start_btn.setMinimumWidth(104 if compact else 150)
        self.phases.set_labels({"short_break": "Short" if compact else "Short break",
                                "long_break": "Long" if compact else "Long break"})
        self.length_label.setVisible(not compact)
        self.label_caption.setVisible(not compact)
        self.by_label.range.set_labels({"week": "Week" if compact else "This week",
                                        "month": "30d" if compact else "30 days"})
        self._render_length()

    def _set_length(self, minutes: int) -> None:
        """Set the length of the currently selected phase (focus, short or long break)."""
        key = PHASE_KEYS[self.engine.phase]
        if int(self.ctx.settings.get(key)) == minutes:
            return
        self._set(key, minutes)
        if self.engine.snapshot().started:
            self.hub.toast(f"{self.engine.phase.label} set to {minutes} min — applies from the next session")
        self._render_length()

    def _render_length(self) -> None:
        phase = self.engine.phase
        current = int(self.ctx.settings.get(PHASE_KEYS[phase]))
        if self.length_spin.value() != current:
            self.length_spin.blockSignals(True)
            self.length_spin.setValue(current)
            self.length_spin.blockSignals(False)
        compact = self.hub.mode == "compact"
        presets = sorted(PRESETS[phase][:3] if compact else PRESETS[phase])  # most common first, shown ascending
        for i, b in enumerate(self.preset_buttons):
            if i < len(presets):
                b.setText(f"{presets[i]}")
                b.setProperty("minutes", presets[i])
                b.setToolTip(f"{presets[i]} minutes")
                b.setCheckable(True)
                b.setChecked(presets[i] == current)
                b.show()
            else:
                b.hide()

    def _set(self, key: str, value) -> None:
        try:
            self.ctx.settings.set(key, value)
        except ValidationError as exc:
            self.hub.toast(str(exc), "error")

    def _on_setting(self, key: str, value) -> None:
        if key in self.spins and self.spins[key].value() != value:
            self.spins[key].blockSignals(True)
            self.spins[key].setValue(int(value))
            self.spins[key].blockSignals(False)
        if key in self.toggles and self.toggles[key].isChecked() != bool(value):
            self.toggles[key].blockSignals(True)
            self.toggles[key].setChecked(bool(value))
            self.toggles[key].blockSignals(False)
        if key in PHASE_KEYS.values():
            self._render_length()
        if key.startswith("daily_") or key == "sessions_before_long_break":
            self.mark_dirty()
            self.render(self.engine.snapshot())

    def render(self, snap: FocusSnapshot) -> None:
        self.ring.set_value(snap.progress, mmss(snap.remaining), snap.phase.label.upper(), animate=False)
        self.phases.select(snap.phase.value, emit=False)
        if getattr(self, "_length_phase", None) != snap.phase:
            self._length_phase = snap.phase
            self._render_length()
        if snap.running:
            self.start_btn.setText("Pause")
            self.start_btn.setIcon(icons.icon("pause", theme.PRIMARY_FG, theme.PRIMARY_FG, 16))
        else:
            self.start_btn.setText("Resume" if snap.started else "Start")
            self.start_btn.setIcon(icons.icon("play", theme.PRIMARY_FG, theme.PRIMARY_FG, 16))
        self.reset_btn.setEnabled(snap.started)
        # cycle dots
        if self.cycle_row.count() != snap.cycle_length or getattr(self, "_cycle_pos", None) != snap.cycle_position:
            self._cycle_pos = snap.cycle_position
            clear_layout(self.cycle_row)
            for i in range(snap.cycle_length):
                done = i < snap.cycle_position
                self.cycle_row.addWidget(Dot(theme.ACCENT if done else theme.PANEL_3, 8))
            self.cycle_label.setText(f"{snap.cycle_position} of {snap.cycle_length} until long break")

    def refresh(self) -> None:
        today = local_today()
        minutes = self.ctx.analytics.focus_minutes_on(today)
        target = self.ctx.settings.get("daily_focus_target_minutes")
        self.today_total.setText(format_hours(minutes))
        self.today_target.setText(f"focused today · target {format_hours(target)}")
        clear_layout(self.session_list)
        sessions = FocusRepository(self.ctx.db).between(today, today, kind="focus")
        if not sessions:
            self.session_list.addWidget(label("No focus sessions yet today.", "muted"))
        labels = {lbl.id: lbl for lbl in self.ctx.labels.all()}
        for s in reversed(sessions[-8:]):
            row = QHBoxLayout()
            row.setContentsMargins(4, 7, 4, 7)
            ic = QLabel()
            ic.setPixmap(icons.pixmap("check" if s.completed else "pause", 13,
                                      theme.SUCCESS if s.completed else theme.TEXT_3, 2.2))
            row.addWidget(ic)
            row.addSpacing(6)
            row.addWidget(label(f"{s.started_at.astimezone():%H:%M}–{s.ended_at.astimezone():%H:%M}", "body"))
            lbl = labels.get(s.label_id)
            if lbl:
                row.addSpacing(8)
                dot = QLabel()
                dot.setPixmap(dot_icon(lbl.color, 8).pixmap(8, 8))
                row.addWidget(dot)
                row.addWidget(label(lbl.name, "muted"))
            row.addStretch(1)
            row.addWidget(label(f"{round(s.actual_seconds / 60)} min" + ("" if s.completed else " · stopped"), "faint"))
            w = QWidget()
            w.setLayout(row)
            self.session_list.addWidget(w)
        self.render(self.engine.snapshot())
