"""Focus: Pomodoro timer, durations and session tracking."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSpinBox, QStackedWidget, QVBoxLayout, QWidget

from obsidian.core.timeutil import clock_text, duration_text, format_hours, local_today
from obsidian.core.validation import ValidationError
from obsidian.services.focus import PHASE_SECONDS_KEYS, FocusSnapshot, Phase, phase_seconds
from obsidian.ui.duration import BigDurationEditor, DurationEdit, ProgressLine
from obsidian.storage.repositories import FocusRepository
from obsidian.ui import icons, theme
from obsidian.ui.activity import ActivityCard
from obsidian.ui.labels import LabelBreakdownCard, LabelPicker, dot_icon
from obsidian.ui.hub import Hub, Page
from obsidian.ui.widgets import (
    ResponsiveGrid,
    Card, Dot, PageHeader, SegmentBar, SettingRow, ToggleSwitch, button, clear_layout, label,
    scroll_page,
)


PHASE_KEYS = {p: PHASE_SECONDS_KEYS[p.value] for p in Phase}
# Quick lengths in minutes, most common first (compact mode shows the first three), displayed ascending.
PRESETS = {Phase.FOCUS: [25, 45, 60, 15, 120], Phase.SHORT_BREAK: [5, 10, 3, 15],
           Phase.LONG_BREAK: [15, 20, 30, 10]}

mmss = clock_text  # countdown text, also used by the main window's focus chip


def preset_text(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    return f"{h}h {m}m" if h and m else f"{h}h" if h else f"{m}m"


class _FitPage(QWidget):
    """Holds the big editor and sizes its digits to the space available."""

    def __init__(self, editor: BigDurationEditor, line: QWidget | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.editor = editor
        self.line = line  # optional bar kept as wide as the digits
        self.max_px = 96
        self.setMinimumSize(1, 1)  # never let the big digits force the card wider

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.fit()

    def fit(self) -> None:
        px = int(max(34, min(self.max_px, self.width() / 6.4, (self.height() - 60) / 1.3)))
        if px != self.editor.fields[0].px:
            self.editor.set_px(px)
        if self.line is not None:
            self.line.setFixedWidth(self.editor.sizeHint().width())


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
        # Idle: a big Hours : Minutes : Seconds editor. Running or paused: the same digits counting down.
        self.face = QStackedWidget()
        edit_page_editor = BigDurationEditor()
        self.editor = edit_page_editor
        self.editor.changed.connect(self._editor_changed)
        self.edit_page = _FitPage(self.editor)
        ep = QVBoxLayout(self.edit_page)
        ep.setContentsMargins(0, 0, 0, 0)
        ep.setSpacing(14)
        ep.addStretch(1)
        cap_row = QHBoxLayout()
        cap_row.setSpacing(6)
        cap_row.addStretch(1)
        clock = QLabel()
        clock.setPixmap(icons.icon("clock", theme.TEXT_2, theme.TEXT_2, 14).pixmap(14, 14))
        cap_row.addWidget(clock)
        self.set_caption = label("Set duration", "muted")
        cap_row.addWidget(self.set_caption)
        cap_row.addStretch(1)
        ep.addLayout(cap_row)
        ep.addWidget(self.editor, 0, Qt.AlignmentFlag.AlignHCenter)
        ep.addStretch(1)
        self.face.addWidget(self.edit_page)
        self.countdown = BigDurationEditor(read_only=True)
        self.progress_line = ProgressLine()
        self.run_page = _FitPage(self.countdown, self.progress_line)
        rp = QVBoxLayout(self.run_page)
        rp.setContentsMargins(0, 0, 0, 0)
        rp.setSpacing(14)
        rp.addStretch(1)
        run_cap = QHBoxLayout()
        run_cap.setSpacing(6)
        run_cap.addStretch(1)
        self.run_icon = QLabel()
        run_cap.addWidget(self.run_icon)
        self.run_caption = label("Focus", "muted")
        run_cap.addWidget(self.run_caption)
        run_cap.addStretch(1)
        rp.addLayout(run_cap)
        rp.addWidget(self.countdown, 0, Qt.AlignmentFlag.AlignHCenter)
        rp.addSpacing(4)
        rp.addWidget(self.progress_line, 0, Qt.AlignmentFlag.AlignHCenter)
        rp.addStretch(1)
        self.face.addWidget(self.run_page)
        self.face.setFixedHeight(280)
        tl.addWidget(self.face)
        # Quick lengths for the selected phase
        tl.addSpacing(4)
        self.preset_row = QWidget()
        length_row = QHBoxLayout(self.preset_row)
        length_row.setContentsMargins(0, 0, 0, 0)
        length_row.setSpacing(6)
        length_row.addStretch(1)
        self.preset_buttons: list[QPushButton] = []
        for _ in range(5):
            b = QPushButton()
            b.setObjectName("segment")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, btn=b: self._set_length(int(btn.property("seconds"))))
            self.preset_buttons.append(b)
            length_row.addWidget(b)
        length_row.addStretch(1)
        tl.addWidget(self.preset_row)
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
        self.start_btn.clicked.connect(self._toggle)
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
        self.durations: dict[Phase, DurationEdit] = {}
        for phase in Phase:
            edit = DurationEdit(phase_seconds(ctx.settings, phase))
            edit.setToolTip("Hours, minutes and seconds")
            edit.changed.connect(lambda v, ph=phase: self._set_phase_length(ph, v))
            self.durations[phase] = edit
            self.cfg_card.body.addWidget(SettingRow(phase.label, "", edit))
        self.spins: dict[str, QSpinBox] = {}
        spin = QSpinBox()
        spin.setRange(1, 12)
        spin.setFixedWidth(96)
        spin.setMinimumHeight(34)
        spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        spin.setValue(int(ctx.settings.get("sessions_before_long_break")))
        spin.valueChanged.connect(lambda v: self._set("sessions_before_long_break", v))
        self.spins["sessions_before_long_break"] = spin
        self.cfg_card.body.addWidget(SettingRow("Sessions before long break", "", spin))
        self.toggles: dict[str, ToggleSwitch] = {}
        for key, title in (("auto_start_breaks", "Auto-start breaks"), ("auto_start_focus", "Auto-start focus"),
                           ("notifications", "Break notifications"), ("tick_sound", "Ticking sound")):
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
        self.space.activated.connect(self._toggle)

        hub.focus.tick.connect(self.render)
        hub.focus_sessions_changed.connect(self.mark_dirty)
        hub.day_changed.connect(self.mark_dirty)
        hub.settings_changed.connect(self._on_setting)
        self.render(self.engine.snapshot())

    def apply_mode(self, mode: str) -> None:
        self.grid.apply(mode)
        compact = mode == "compact"
        size = 210 if compact else 280
        self.face.setFixedHeight(size)
        for fit_page in (self.edit_page, self.run_page):
            fit_page.max_px = 64 if compact else 96
            fit_page.fit()
        margin = 16 if compact else 28
        self.timer_card.outer.setContentsMargins(margin, margin - 2, margin, margin)
        self.start_btn.setMinimumWidth(104 if compact else 150)
        self.phases.set_labels({"short_break": "Short" if compact else "Short break",
                                "long_break": "Long" if compact else "Long break"})
        self.set_caption.setText("Duration" if compact else "Set duration")
        self.label_caption.setVisible(not compact)
        self.by_label.range.set_labels({"week": "Week" if compact else "This week",
                                        "month": "30d" if compact else "30 days"})
        self._render_length()

    def _toggle(self) -> None:
        snap = self.engine.snapshot()
        if not (snap.running or snap.started) and self.editor.seconds() <= 0:
            self.hub.toast("Set a duration longer than zero first", "error")
            return
        self.engine.toggle()

    def _set_length(self, seconds: int) -> None:
        """Set the length of the currently selected phase (focus, short or long break)."""
        self._set_phase_length(self.engine.phase, seconds)

    def _set_phase_length(self, phase: Phase, seconds: int) -> None:
        if seconds <= 0 or phase_seconds(self.ctx.settings, phase) == seconds:
            return
        self._set(PHASE_KEYS[phase], seconds)
        if phase == self.engine.phase and self.engine.snapshot().started:
            self.hub.toast(f"{phase.label} set to {duration_text(seconds)} — applies from the next session")
        self._render_length()

    def _editor_changed(self, seconds: int) -> None:
        self.start_btn.setEnabled(seconds > 0 or self.engine.snapshot().started)
        if seconds > 0:
            self._set_length(seconds)

    def _render_length(self) -> None:
        phase = self.engine.phase
        current = phase_seconds(self.ctx.settings, phase)
        if not any(f.hasFocus() for f in self.editor.fields):  # don't fight the user's typing
            self.editor.set_seconds(current)
        self.start_btn.setEnabled(True)
        for ph, edit in self.durations.items():
            if edit.seconds() != phase_seconds(self.ctx.settings, ph):
                edit.set_seconds(phase_seconds(self.ctx.settings, ph))
        compact = self.hub.mode == "compact"
        presets = sorted(PRESETS[phase][:3] if compact else PRESETS[phase])
        for i, b in enumerate(self.preset_buttons):
            if i < len(presets):
                b.setText(preset_text(presets[i]))
                b.setProperty("seconds", presets[i] * 60)
                b.setToolTip(duration_text(presets[i] * 60))
                b.setCheckable(True)
                b.setChecked(presets[i] * 60 == current)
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
            self.render(self.engine.snapshot())
        if key.startswith("daily_") or key == "sessions_before_long_break":
            self.mark_dirty()
            self.render(self.engine.snapshot())

    def render(self, snap: FocusSnapshot) -> None:
        editing = not (snap.running or snap.started)
        if not editing:
            self.countdown.set_seconds(int(round(snap.remaining)))
            self.progress_line.set_value(snap.progress)
            state = (snap.phase.label, snap.running)
            if getattr(self, "_run_state", None) != state:
                self._run_state = state
                self.run_caption.setText(snap.phase.label if snap.running else f"{snap.phase.label} · paused")
                name, colour = ("focus", theme.ACCENT) if snap.running else ("pause", theme.TEXT_2)
                self.run_icon.setPixmap(icons.icon(name, colour, colour, 14).pixmap(14, 14))
        self.face.setCurrentIndex(0 if editing else 1)
        self.preset_row.setVisible(editing)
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
