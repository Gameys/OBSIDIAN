"""First-launch welcome flow: welcome → calendar connection → daily goals."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QSizePolicy, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

from obsidian.context import AppContext
from obsidian.core.validation import ValidationError
from obsidian.integrations.windows import create_desktop_shortcut
from obsidian.ui import icons, theme
from obsidian.ui import branding
from obsidian.ui.accounts import GooglePanel, ICloudPanel
from obsidian.ui.hub import Hub
from obsidian.ui.widgets import Dot, SettingRow, ToggleSwitch, button, clear_layout, divider, label

log = logging.getLogger(__name__)


class OnboardingView(QWidget):
    finished = Signal()

    def __init__(self, ctx: AppContext, hub: Hub, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("page")
        self.ctx = ctx
        self.hub = hub
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 24, 16, 24)
        center = QHBoxLayout()
        outer.addLayout(center, 1)
        center.addStretch(1)
        self.column = QWidget()
        self.column.setMaximumWidth(640)  # shrinks with the window, down to the minimum size
        self.column.setMinimumWidth(340)
        self.column.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        col = QVBoxLayout(self.column)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(18)
        center.addWidget(self.column)
        center.addStretch(1)

        self.dots = QHBoxLayout()
        self.dots.setSpacing(8)
        dots_row = QHBoxLayout()
        dots_row.addStretch(1)
        dots_row.addLayout(self.dots)
        dots_row.addStretch(1)
        col.addLayout(dots_row)

        self.stack = QStackedWidget()
        col.addWidget(self.stack, 1)
        self.stack.addWidget(self._welcome())
        self.stack.addWidget(self._calendar())
        self.stack.addWidget(self._goals())
        self._go(0)

    # ---- steps -----------------------------------------------------------------
    def _welcome(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(14)
        lay.addStretch(1)
        logo = QLabel()
        logo.setPixmap(branding.logo_pixmap(58, stroke=1.2))
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(logo)
        mark = QLabel(branding.NAME.upper())
        mark.setFont(theme.font(15, QFont.Weight.DemiBold, 7))
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(mark)
        lay.addSpacing(8)
        head = QLabel("Your day, in focus.")
        head.setFont(theme.font(38, QFont.Weight.DemiBold, -1.0))
        head.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(head)
        sub = label("A quiet, private dashboard for your schedule, objectives, tasks and deep work. "
                    "Everything stays on this PC.", "pageSubtitle", wrap=True)
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(sub)
        lay.addSpacing(18)
        feats = QHBoxLayout()
        feats.setSpacing(14)
        for ic, title, text in (("calendar", "Calendar", "Google & iCloud, read-only, offline cache"),
                                ("goals", "Objectives", "One primary goal a day, tracked over time"),
                                ("focus", "Focus", "Pomodoro sessions with analytics")):
            card = QWidget()
            card.setObjectName("subCard")
            card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(16, 14, 16, 14)
            i = QLabel()
            i.setPixmap(icons.pixmap(ic, 18, theme.ACCENT))
            cl.addWidget(i)
            cl.addWidget(label(title, "sectionLabel"))
            cl.addWidget(label(text, "muted", wrap=True))
            feats.addWidget(card, 1)
        lay.addLayout(feats)
        lay.addSpacing(22)
        start = button("Get started", "primary", "arrow-right")
        start.setMinimumWidth(190)
        start.clicked.connect(lambda: self._go(1))
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(start)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(2)
        return w

    def _calendar(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(12)
        lay.addWidget(label("Connect your calendar", "pageTitle"))
        lay.addWidget(label("Notion Calendar shows events from your Google account. Connect that same account and "
                            f"{branding.NAME} will show your schedule even when Notion Calendar is closed.",
                            "pageSubtitle", wrap=True))
        lay.addSpacing(6)
        self.g_panel = GooglePanel(self.ctx, self.hub.sync)
        self.i_panel = ICloudPanel(self.ctx, self.hub.sync)
        self.g_panel.changed.connect(self._update_cal_buttons)
        self.i_panel.changed.connect(self._update_cal_buttons)
        lay.addWidget(self.g_panel)
        lay.addWidget(self.i_panel)
        lay.addStretch(1)
        nav = QHBoxLayout()
        back = button("Back", "ghost")
        back.clicked.connect(lambda: self._go(0))
        nav.addWidget(back)
        nav.addStretch(1)
        self.cal_next = button("Skip for now", "", "arrow-right")
        self.cal_next.clicked.connect(lambda: self._go(2))
        nav.addWidget(self.cal_next)
        lay.addLayout(nav)
        self._update_cal_buttons()
        return w

    def _update_cal_buttons(self) -> None:
        connected = self.ctx.google.is_connected() or self.ctx.icloud.is_connected()
        self.cal_next.setText("Continue" if connected else "Skip for now")
        self.cal_next.setObjectName("primary" if connected else "")
        self.cal_next.style().unpolish(self.cal_next)
        self.cal_next.style().polish(self.cal_next)

    def _goals(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(12)
        lay.addWidget(label("Set your daily goals", "pageTitle"))
        lay.addWidget(label("You can change all of this later in Settings.", "pageSubtitle"))
        lay.addSpacing(6)
        card = QWidget()
        card.setObjectName("subCard")
        card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(20, 18, 20, 18)
        cl.setSpacing(8)
        cl.addWidget(label("TODAY'S PRIMARY OBJECTIVE", "cardTitle"))
        self.objective = QLineEdit()
        self.objective.setPlaceholderText("e.g. Finish the quarterly report draft")
        self.objective.setMaxLength(200)
        cl.addWidget(self.objective)
        cl.addSpacing(6)

        def spin(lo, hi, value, step=1, suffix=""):
            s = QSpinBox()
            s.setRange(lo, hi)
            s.setSingleStep(step)
            s.setValue(value)
            s.setSuffix(suffix)
            s.setFixedWidth(110)
            s.setAlignment(Qt.AlignmentFlag.AlignRight)
            return s

        st = self.ctx.settings
        self.focus_target = spin(15, 960, st.get("daily_focus_target_minutes"), 15, " min")
        self.task_target = spin(1, 50, st.get("daily_task_target"))
        self.focus_len = spin(1, 180, max(1, min(180, round(st.get("focus_seconds") / 60))), 5, " min")
        cl.addWidget(SettingRow("Daily focus target", "Focused minutes you aim for each day.", self.focus_target))
        cl.addWidget(divider())
        cl.addWidget(SettingRow("Daily task target", "Tasks you aim to complete each day.", self.task_target))
        cl.addWidget(divider())
        cl.addWidget(SettingRow("Focus session length", "Length of one Pomodoro focus interval.", self.focus_len))
        lay.addWidget(card)

        opts = QWidget()
        opts.setObjectName("subCard")
        opts.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        ol = QVBoxLayout(opts)
        ol.setContentsMargins(20, 12, 20, 12)
        self.opt_startup = ToggleSwitch(True)
        self.opt_shortcut = ToggleSwitch(True)
        ol.addWidget(SettingRow("Launch at Windows startup", "Your dashboard is ready every time you sign in.",
                                self.opt_startup))
        ol.addWidget(divider())
        ol.addWidget(SettingRow("Create desktop shortcut", "", self.opt_shortcut))
        lay.addWidget(opts)
        self.goal_error = label("", "errorText")
        self.goal_error.hide()
        lay.addWidget(self.goal_error)
        lay.addStretch(1)
        nav = QHBoxLayout()
        back = button("Back", "ghost")
        back.clicked.connect(lambda: self._go(1))
        nav.addWidget(back)
        nav.addStretch(1)
        done = button("Open dashboard", "primary", "arrow-right")
        done.clicked.connect(self._finish)
        nav.addWidget(done)
        lay.addLayout(nav)
        return w

    # ---- flow --------------------------------------------------------------------
    def _go(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        clear_layout(self.dots)
        for i in range(self.stack.count()):
            d = Dot(theme.SILVER if i == index else theme.PANEL_3, 7)
            self.dots.addWidget(d)
        if index == 1:
            self.g_panel.refresh()
            self.i_panel.refresh()
            self._update_cal_buttons()

    def _finish(self) -> None:
        st = self.ctx.settings
        try:
            st.set("daily_focus_target_minutes", self.focus_target.value())
            st.set("daily_task_target", self.task_target.value())
            if self.focus_len.value() != max(1, min(180, round(st.get("focus_seconds") / 60))):
                st.set("focus_minutes", self.focus_len.value())  # keep an exact h:m:s length unless changed
            if self.objective.text().strip():
                self.ctx.goals.set_primary_objective(self.objective.text())
        except ValidationError as exc:
            self.goal_error.setText(str(exc))
            self.goal_error.show()
            return
        try:
            self.ctx.startup.set_enabled(self.opt_startup.isChecked())
        except OSError:
            log.exception("Could not configure startup")
        if self.opt_shortcut.isChecked():
            try:
                create_desktop_shortcut()
            except Exception:
                log.exception("Could not create desktop shortcut")
        st.set("onboarded", True)
        self.finished.emit()
