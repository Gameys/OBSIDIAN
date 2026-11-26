"""Focus labels UI: picker, manager dialog and the "By label" breakdown."""
from __future__ import annotations

from datetime import timedelta

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QColorDialog, QDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu, QPushButton, QSizePolicy,
    QToolButton, QVBoxLayout, QWidget,
)

from obsidian.core.timeutil import format_hours, local_today
from obsidian.core.validation import ValidationError
from obsidian.storage.repositories import FocusRepository
from obsidian.ui import theme
from obsidian.ui.hub import Hub
from obsidian.ui.widgets import Card, EmptyState, SegmentBar, button, clear_layout, divider, icon_button, label


def dot_icon(color: str, size: int = 12) -> QIcon:
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(QRectF(2, 2, size * 2 - 4, size * 2 - 4))
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


def pick_color(parent: QWidget, initial: str, title: str = "Label colour") -> str | None:
    dialog = QColorDialog(QColor(initial), parent.window() if parent else None)
    dialog.setWindowTitle(title)
    dialog.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog, True)
    if dialog.exec() and dialog.selectedColor().isValid():
        return dialog.selectedColor().name().upper()
    return None


class LabelPicker(QPushButton):
    """Shows the label the next focus session is logged under; click to change or manage labels."""

    def __init__(self, ctx, hub: Hub, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.hub = hub
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(12, 12))
        self.setToolTip("What are you focusing on? Sessions are saved under this label.")
        self.clicked.connect(self.open_menu)
        hub.labels_changed.connect(self.render)
        hub.settings_changed.connect(lambda k, v: self.render() if k == "focus_label_id" else None)
        self.render()

    def render(self) -> None:
        current = self.ctx.labels.current
        if current:
            self.setIcon(dot_icon(current.color))
            self.setText(f"  {current.name}")
        else:
            self.setIcon(dot_icon(theme.TEXT_3))
            self.setText("  No label")

    def menu(self) -> QMenu:
        menu = QMenu(self)
        current = self.ctx.labels.current_id
        for lbl in self.ctx.labels.all():
            act = QAction(dot_icon(lbl.color), lbl.name, menu)
            act.setCheckable(True)
            act.setChecked(lbl.id == current)
            act.triggered.connect(lambda _=False, i=lbl.id: self.ctx.labels.select(i))
            menu.addAction(act)
        none = QAction("No label", menu)
        none.setCheckable(True)
        none.setChecked(current is None)
        none.triggered.connect(lambda: self.ctx.labels.select(None))
        menu.addAction(none)
        menu.addSeparator()
        new = QAction("New label…", menu)
        new.triggered.connect(self.new_label)
        menu.addAction(new)
        manage = QAction("Manage labels…", menu)
        manage.triggered.connect(lambda: ManageLabelsDialog(self.ctx, self.hub, self.window()).exec())
        menu.addAction(manage)
        return menu

    def open_menu(self) -> None:
        self.menu().exec(self.mapToGlobal(self.rect().bottomLeft()))

    def new_label(self) -> None:
        name, ok = QInputDialog.getText(self.window(), "New label", "What will you focus on?")
        if not ok or not name.strip():
            return
        try:
            lbl = self.ctx.labels.create(name)
        except ValidationError as exc:
            self.hub.toast(str(exc), "error")
            return
        self.ctx.labels.select(lbl.id)
        self.hub.toast(f"Label “{lbl.name}” created", "success")


class ManageLabelsDialog(QDialog):
    """Add, rename, recolour and delete labels. Changes are saved immediately."""

    def __init__(self, ctx, hub: Hub, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.hub = hub
        self.setWindowTitle("Focus labels")
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 20)
        lay.setSpacing(10)
        lay.addWidget(label("Focus labels", "sectionLabel"))
        lay.addWidget(label("Click a colour to change it. Deleting a label keeps its focus time (it becomes "
                            "unlabelled).", "muted", wrap=True))
        self.rows = QVBoxLayout()
        self.rows.setSpacing(6)
        lay.addLayout(self.rows)
        lay.addWidget(divider())
        add_row = QHBoxLayout()
        self.new_color = ctx.labels.next_color()
        self.new_color_btn = self._color_button(self.new_color)
        self.new_color_btn.clicked.connect(self._pick_new_color)
        self.new_name = QLineEdit()
        self.new_name.setPlaceholderText("New label, e.g. Math, Coding, Reading")
        self.new_name.setMaxLength(40)
        self.new_name.returnPressed.connect(self._add)
        add = button("Add", "", "plus")
        add.clicked.connect(self._add)
        add_row.addWidget(self.new_color_btn)
        add_row.addWidget(self.new_name, 1)
        add_row.addWidget(add)
        lay.addLayout(add_row)
        self.error = label("", "errorText")
        self.error.hide()
        lay.addWidget(self.error)
        close_row = QHBoxLayout()
        close_row.addStretch(1)
        done = button("Done", "primary")
        done.clicked.connect(self.accept)
        close_row.addWidget(done)
        lay.addLayout(close_row)
        self.render()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        theme.title_bar(int(self.winId()))

    @staticmethod
    def _color_button(color: str) -> QToolButton:
        b = QToolButton()
        b.setObjectName("iconButton")
        b.setIcon(dot_icon(color, 16))
        b.setIconSize(QSize(20, 20))
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setToolTip("Change colour")
        return b

    def _show_error(self, text: str) -> None:
        self.error.setText(text)
        self.error.setVisible(bool(text))

    def render(self) -> None:
        clear_layout(self.rows)
        labels = self.ctx.labels.all()
        if not labels:
            self.rows.addWidget(label("No labels yet. Add one below.", "muted"))
        for lbl in labels:
            row = QHBoxLayout()
            cbtn = self._color_button(lbl.color)
            cbtn.clicked.connect(lambda _=False, i=lbl.id, c=lbl.color: self._recolor(i, c))
            name = QLineEdit(lbl.name)
            name.setMaxLength(40)
            name.editingFinished.connect(lambda i=lbl.id, w=name, old=lbl.name: self._rename(i, w, old))
            delete = icon_button("trash", "Delete label", hover=theme.DANGER)
            delete.clicked.connect(lambda _=False, i=lbl.id: self._delete(i))
            row.addWidget(cbtn)
            row.addWidget(name, 1)
            row.addWidget(delete)
            holder = QWidget()
            holder.setLayout(row)
            row.setContentsMargins(0, 0, 0, 0)
            self.rows.addWidget(holder)
        self.adjustSize()

    def _pick_new_color(self) -> None:
        color = pick_color(self, self.new_color)
        if color:
            self.new_color = color
            self.new_color_btn.setIcon(dot_icon(color, 16))

    def _add(self) -> None:
        try:
            self.ctx.labels.create(self.new_name.text(), self.new_color)
        except ValidationError as exc:
            self._show_error(str(exc))
            return
        self._show_error("")
        self.new_name.clear()
        self.new_color = self.ctx.labels.next_color()
        self.new_color_btn.setIcon(dot_icon(self.new_color, 16))
        self.render()

    def _recolor(self, label_id: int, current: str) -> None:
        color = pick_color(self, current)
        if color:
            self.ctx.labels.update(label_id, color=color)
            self.render()

    def _rename(self, label_id: int, edit: QLineEdit, old: str) -> None:
        if edit.text().strip() == old:
            return
        try:
            self.ctx.labels.update(label_id, name=edit.text())
            self._show_error("")
        except ValidationError as exc:
            self._show_error(str(exc))
            edit.setText(old)

    def _delete(self, label_id: int) -> None:
        self.ctx.labels.delete(label_id)
        self.render()


class LabelBar(QWidget):
    """Thin rounded bar filled to ``ratio`` in the label's colour."""

    def __init__(self, color: str, ratio: float, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.color, self.ratio = color, max(0.0, min(1.0, ratio))
        self.setFixedHeight(8)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QPainterPath()
        track.addRoundedRect(QRectF(0, 0, self.width(), self.height()), 4, 4)
        p.fillPath(track, QColor(theme.PANEL_3))
        if self.ratio > 0:
            fill = QPainterPath()
            fill.addRoundedRect(QRectF(0, 0, max(self.height(), self.width() * self.ratio), self.height()), 4, 4)
            p.fillPath(fill, QColor(self.color))
        p.end()


class LabelBreakdownCard(Card):
    """Where your focus time went, per label."""
    RANGES = [("today", "Today"), ("week", "This week"), ("month", "30 days")]

    def __init__(self, ctx, hub: Hub, parent: QWidget | None = None) -> None:
        self.range = SegmentBar(self.RANGES, "week")
        super().__init__("By label", self.range, parent=parent)
        self.ctx = ctx
        self.range.changed.connect(lambda _k: self.refresh())
        self.rows = QVBoxLayout()
        self.rows.setSpacing(10)
        self.body.addLayout(self.rows)
        for sig in (hub.focus_sessions_changed, hub.labels_changed, hub.day_changed):
            sig.connect(self.refresh)
        self.refresh()

    def span(self):
        today = local_today()
        start = {"today": today, "week": today - timedelta(days=today.weekday()),
                 "month": today - timedelta(days=29)}[self.range.current]
        return start, today

    def refresh(self) -> None:
        clear_layout(self.rows)
        start, end = self.span()
        minutes = FocusRepository(self.ctx.db).minutes_by_label(start, end)
        total = sum(minutes.values())
        if total <= 0:
            self.rows.addWidget(EmptyState("focus", "No focus time yet",
                                           "Pick a label under the timer, then start a session."))
            return
        labels = {lbl.id: lbl for lbl in self.ctx.labels.all()}
        items = []
        for label_id, mins in minutes.items():
            lbl = labels.get(label_id)
            items.append((lbl.name if lbl else "No label", lbl.color if lbl else theme.TEXT_3, mins))
        items.sort(key=lambda x: -x[2])
        top = items[0][2]
        for name, color, mins in items:
            col = QVBoxLayout()
            col.setSpacing(4)
            head = QHBoxLayout()
            ic = QLabel()
            ic.setPixmap(dot_icon(color, 10).pixmap(10, 10))
            head.addWidget(ic)
            head.addWidget(label(name, "body"), 1)
            head.addWidget(label(f"{format_hours(mins)}  ·  {round(mins / total * 100)}%", "muted"))
            col.addLayout(head)
            col.addWidget(LabelBar(color, mins / top))
            holder = QWidget()
            holder.setLayout(col)
            col.setContentsMargins(0, 0, 0, 0)
            self.rows.addWidget(holder)
