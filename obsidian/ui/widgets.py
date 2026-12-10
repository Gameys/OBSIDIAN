"""Reusable OBSIDIAN widgets."""
from __future__ import annotations

from typing import Callable, Sequence

from PySide6.QtCore import (
    Property, QEasingCurve, QPoint, QPointF, QPropertyAnimation, QRectF, QSize, Qt, QTimer, Signal,
)
from PySide6.QtGui import QColor, QConicalGradient, QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QFrame, QGraphicsOpacityEffect, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
    QSizePolicy, QToolButton, QVBoxLayout, QWidget,
)

from obsidian.ui import icons, theme


def label(text: str = "", name: str = "body", wrap: bool = False) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName(name)
    lbl.setWordWrap(wrap)
    return lbl


def divider() -> QFrame:
    line = QFrame()
    line.setObjectName("divider")
    line.setFrameShape(QFrame.Shape.NoFrame)
    return line


def icon_button(name: str, tooltip: str, color: str = theme.TEXT_2, hover: str = theme.TEXT,
                size: int = 16) -> QToolButton:
    btn = QToolButton()
    btn.setObjectName("iconButton")
    btn.setIcon(icons.icon(name, color, hover, size))
    btn.setIconSize(QSize(size, size))
    btn.setToolTip(tooltip)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    btn.setAutoRaise(True)
    return btn


def button(text: str, kind: str = "", icon_name: str | None = None, icon_color: str | None = None) -> QPushButton:
    btn = QPushButton(text)
    if kind:
        btn.setObjectName(kind)
    if icon_name:
        color = icon_color or (theme.PRIMARY_FG if kind == "primary" else theme.TEXT_2)
        btn.setIcon(icons.icon(icon_name, color, color, 16))
        btn.setIconSize(QSize(15, 15))
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    return btn


def clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


class Card(QFrame):
    """Rounded panel with an optional uppercase title and a header accessory."""

    def __init__(self, title: str = "", accessory: QWidget | None = None, padding: int = 20,
                 spacing: int = 12, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(padding, padding - 2, padding, padding)
        self.outer.setSpacing(spacing)
        self.title_label: QLabel | None = None
        if title or accessory:
            header = QHBoxLayout()
            header.setSpacing(8)
            if title:
                self.title_label = label(title.upper(), "cardTitle", wrap=True)  # wraps in narrow windows
                header.addWidget(self.title_label, 1)
            if not title:
                header.addStretch(1)
            if accessory:
                header.addWidget(accessory, 0, Qt.AlignmentFlag.AlignTop)
            self.outer.addLayout(header)
        self.body = QVBoxLayout()
        self.body.setSpacing(spacing)
        self.outer.addLayout(self.body)


class ResponsiveGrid(QGridLayout):
    """Grid whose children are re-placed (or hidden) per layout mode.

    ``define(mode, columns, [(name, row, col, row_span, col_span), ...])``; anything not placed in
    a mode is hidden in that mode.
    """

    def __init__(self, spacing: int = 18) -> None:
        super().__init__()
        self.setHorizontalSpacing(spacing)
        self.setVerticalSpacing(spacing)
        self.items: dict[str, QWidget] = {}
        self.modes: dict[str, tuple[int, list[tuple[str, int, int, int, int]]]] = {}
        self.current = ""

    def add(self, name: str, widget: QWidget) -> QWidget:
        self.items[name] = widget
        return widget

    def define(self, mode: str, columns: int, placements: list[tuple[str, int, int, int, int]]) -> None:
        self.modes[mode] = (columns, placements)

    def apply(self, mode: str) -> None:
        if mode not in self.modes:
            mode = "wide" if "wide" in self.modes else next(iter(self.modes))
        if mode == self.current:
            return
        self.current = mode
        columns, placements = self.modes[mode]
        for w in self.items.values():
            self.removeWidget(w)
        placed = set()
        for name, row, col, rs, cs in placements:
            w = self.items[name]
            self.addWidget(w, row, col, rs, cs)
            w.show()
            placed.add(name)
        for name, w in self.items.items():
            if name not in placed:
                w.hide()
        for i in range(8):
            self.setColumnStretch(i, 1 if i < columns else 0)
            self.setRowStretch(i, 0)


class PageHeader(QWidget):
    def __init__(self, title: str, subtitle: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        text = QVBoxLayout()
        text.setSpacing(4)
        self.title = label(title, "pageTitle")
        self.subtitle = label(subtitle, "pageSubtitle")
        text.addWidget(self.title)
        text.addWidget(self.subtitle)
        lay.addLayout(text)
        lay.addStretch(1)
        self.right = QHBoxLayout()
        self.right.setSpacing(8)
        lay.addLayout(self.right)


def scroll_page(margins: tuple[int, int, int, int] = (36, 30, 36, 36)) -> tuple[QScrollArea, QVBoxLayout]:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    body = QWidget()
    body.setObjectName("scrollBody")
    lay = QVBoxLayout(body)
    lay.setContentsMargins(*margins)
    lay.setSpacing(18)
    area.setWidget(body)
    return area, lay


class StatTile(Card):
    def __init__(self, title: str, icon_name: str, parent: QWidget | None = None) -> None:
        super().__init__(padding=18, spacing=6, parent=parent)
        head = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(icons.pixmap(icon_name, 16, theme.ACCENT))
        head.addWidget(ic)
        head.addSpacing(4)
        head.addWidget(label(title.upper(), "cardTitle", wrap=True), 1)
        self.body.addLayout(head)
        self.value = label("—", "statValue")
        self.caption = label("", "statCaption", wrap=True)
        self.body.addSpacing(4)
        self.body.addWidget(self.value)
        self.body.addWidget(self.caption)
        self.setMinimumHeight(118)

    def set(self, value: str, caption: str = "") -> None:
        self.value.setText(value)
        self.caption.setText(caption)


class ProgressRing(QWidget):
    """Circular progress with a silver-blue gradient arc and centred text."""

    def __init__(self, diameter: int = 150, thickness: int = 10, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._value = 0.0
        self._display = 0.0
        self.thickness = thickness
        self.text = ""
        self.caption = ""
        self.text_px = max(18, diameter // 5)
        self.setFixedSize(diameter, diameter)
        self._anim = QPropertyAnimation(self, b"display", self)
        self._anim.setDuration(600)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _get_display(self) -> float:
        return self._display

    def _set_display(self, v: float) -> None:
        self._display = v
        self.update()

    display = Property(float, _get_display, _set_display)

    def set_value(self, value: float, text: str | None = None, caption: str | None = None,
                  animate: bool = True) -> None:
        value = max(0.0, min(1.0, float(value)))
        if text is not None:
            self.text = text
        if caption is not None:
            self.caption = caption
        if animate and abs(value - self._value) > 0.002 and self.isVisible():
            self._anim.stop()
            self._anim.setStartValue(self._display)
            self._anim.setEndValue(value)
            self._anim.start()
        else:
            self._display = value
        self._value = value
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = self.thickness
        rect = QRectF(t / 2 + 1, t / 2 + 1, self.width() - t - 2, self.height() - t - 2)
        pen = QPen(theme.qcolor(theme.PANEL_3), t, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(rect, 0, 360 * 16)
        if self._display > 0.001:
            grad = QConicalGradient(rect.center(), 90)
            grad.setColorAt(0.0, QColor(theme.ACCENT_HI))
            grad.setColorAt(0.5, QColor(theme.ACCENT))
            grad.setColorAt(1.0, QColor(theme.ACCENT_DEEP))
            pen = QPen(grad, t, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawArc(rect, 90 * 16, int(-self._display * 360 * 16))
        p.setPen(QColor(theme.TEXT))
        px = self.text_px
        room = (self.width() - 2 * t) * 0.8  # long times (1:30:00) shrink to stay inside the ring
        while px > 14 and QFontMetricsF(theme.font(px, QFont.Weight.DemiBold, -0.5)).horizontalAdvance(self.text) > room:
            px -= 2
        p.setFont(theme.font(px, QFont.Weight.DemiBold, -0.5))
        text_rect = QRectF(0, 0, self.width(), self.height())
        if self.caption:
            text_rect.adjust(0, -10, 0, -10)
        p.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, self.text)
        if self.caption:
            p.setPen(QColor(theme.TEXT_2))
            p.setFont(theme.font(min(13, max(11, self.text_px // 3)), QFont.Weight.Medium, 1.2))
            p.drawText(QRectF(0, self.height() / 2 + self.text_px * 0.35, self.width(), 20),
                       Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, self.caption)
        p.end()


class BarChart(QWidget):
    """Lightweight bar chart with hover values, optional target line and highlighted last bar."""

    def __init__(self, formatter: Callable[[float], str] = lambda v: f"{v:g}", height: int = 190,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.values: list[float] = []
        self.labels: list[str] = []
        self.formatter = formatter
        self.target: float | None = None
        self.highlight_last = True
        self._hover = -1
        self.setMouseTracking(True)
        self.setMinimumHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(height)

    def set_data(self, values: Sequence[float], labels: Sequence[str], target: float | None = None) -> None:
        self.values = [max(0.0, float(v)) for v in values]
        self.labels = list(labels)
        self.target = target
        self.update()

    def _geometry(self):
        left, right, top, bottom = 8, 8, 26, 26
        w = self.width() - left - right
        h = self.height() - top - bottom
        n = max(1, len(self.values))
        slot = w / n
        bar = max(4.0, min(34.0, slot * 0.56))
        return left, top, w, h, slot, bar

    def mouseMoveEvent(self, event) -> None:
        left, _top, _w, _h, slot, _bar = self._geometry()
        idx = int((event.position().x() - left) // slot) if slot else -1
        idx = idx if 0 <= idx < len(self.values) else -1
        if idx != self._hover:
            self._hover = idx
            self.update()

    def leaveEvent(self, _event) -> None:
        self._hover = -1
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        left, top, w, h, slot, bar = self._geometry()
        peak = max(self.values + ([self.target] if self.target else []) + [1e-9])
        # baseline + gridlines
        p.setPen(QPen(theme.qcolor(theme.BORDER), 1))
        for frac in (0.0, 0.5, 1.0):
            y = top + h - h * frac
            p.drawLine(QPointF(left, y), QPointF(left + w, y))
        if self.target:
            y = top + h - h * (self.target / peak)
            pen = QPen(theme.qcolor(theme.SILVER, 120), 1, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawLine(QPointF(left, y), QPointF(left + w, y))
        p.setFont(theme.font(11, QFont.Weight.Medium))
        for i, v in enumerate(self.values):
            x = left + slot * i + (slot - bar) / 2
            bh = max(2.0, h * (v / peak)) if v > 0 else 2.0
            rect = QRectF(x, top + h - bh, bar, bh)
            hot = i == self._hover or (self.highlight_last and i == len(self.values) - 1 and self._hover < 0)
            grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            if v <= 0:
                grad.setColorAt(0, theme.qcolor(theme.PANEL_3))
                grad.setColorAt(1, theme.qcolor(theme.PANEL_3))
            elif hot:
                grad.setColorAt(0, QColor(theme.ACCENT_HI))
                grad.setColorAt(1, QColor(theme.ACCENT_DEEP))
            else:
                grad.setColorAt(0, QColor(theme.mix(theme.PANEL_3, theme.ACCENT, 0.5)))
                grad.setColorAt(1, QColor(theme.mix(theme.PANEL_3, theme.ACCENT, 0.25)))
            path = QPainterPath()
            radius = min(5.0, bar / 2, bh / 2)
            path.addRoundedRect(rect, radius, radius)
            p.fillPath(path, grad)
            if hot and v > 0:
                p.setPen(QColor(theme.TEXT))
                p.drawText(QRectF(x - 30, rect.top() - 20, bar + 60, 16), Qt.AlignmentFlag.AlignCenter,
                           self.formatter(v))
            if i < len(self.labels):
                p.setPen(QColor(theme.TEXT if i == self._hover else theme.TEXT_3))
                p.drawText(QRectF(left + slot * i, top + h + 6, slot, 16), Qt.AlignmentFlag.AlignCenter,
                           self.labels[i])
        p.end()


class ToggleSwitch(QAbstractButton):
    """iOS-style switch with a short sliding animation."""

    def __init__(self, checked: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(38, 22)
        self._pos = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate)

    def _get(self) -> float:
        return self._pos

    def _set(self, v: float) -> None:
        self._pos = v
        self.update()

    knob = Property(float, _get, _set)

    def setChecked(self, checked: bool) -> None:  # noqa: N802 — Qt API
        super().setChecked(checked)
        if not self.signalsBlocked():
            return
        self._pos = 1.0 if checked else 0.0
        self.update()

    def _animate(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def sizeHint(self) -> QSize:
        return QSize(38, 22)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        off, on = QColor(theme.PANEL_3), QColor(theme.ACCENT)
        mix = QColor(
            int(off.red() + (on.red() - off.red()) * self._pos),
            int(off.green() + (on.green() - off.green()) * self._pos),
            int(off.blue() + (on.blue() - off.blue()) * self._pos),
        )
        if not self.isEnabled():
            mix.setAlpha(110)
        p.setPen(QPen(QColor(theme.BORDER_HI if self._pos < 0.5 else theme.ACCENT), 1))
        p.setBrush(mix)
        p.drawRoundedRect(track, track.height() / 2, track.height() / 2)
        d = self.height() - 6
        x = 3 + (self.width() - d - 6) * self._pos
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#F7F8FA" if self._pos > 0.5 else theme.TEXT_2))
        p.drawEllipse(QRectF(x, 3, d, d))
        p.end()


class SettingRow(QWidget):
    """Label + description on the left, a control on the right."""

    def set_stacked(self, stacked: bool) -> None:
        """Compact layout: put the control under the text instead of beside it."""
        self.row.setDirection(QHBoxLayout.Direction.TopToBottom if stacked else QHBoxLayout.Direction.LeftToRight)
        self.row.setSpacing(6 if stacked else 16)

    def __init__(self, title: str, description: str, control: QWidget, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        self.row = lay
        lay.setContentsMargins(0, 6, 0, 6)
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(label(title, "body", wrap=True))
        self.description_label = label(description, "muted", wrap=True)
        if not description:
            # Only ever hide here: showing a widget that has no parent yet makes Qt create a
            # top-level OS window for it (slow, ~40 ms each, and it can flash on screen).
            self.description_label.hide()
        text.addWidget(self.description_label)
        lay.setSpacing(16)
        lay.addLayout(text, 1)
        lay.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)


class SegmentBar(QFrame):
    """Mutually exclusive segmented control."""
    changed = Signal(str)

    def __init__(self, options: Sequence[tuple[str, str]], current: str | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("segmentBar")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        self.buttons: dict[str, QPushButton] = {}
        for key, text in options:
            b = QPushButton(text)
            b.setObjectName("segment")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.select(k))
            lay.addWidget(b)
            self.buttons[key] = b
        self.current = current or options[0][0]
        self.buttons[self.current].setChecked(True)

    def set_labels(self, labels: dict[str, str]) -> None:
        for key, text in labels.items():
            if key in self.buttons:
                self.buttons[key].setText(text)

    def select(self, key: str, emit: bool = True) -> None:
        for k, b in self.buttons.items():
            b.setChecked(k == key)
        changed = key != self.current
        self.current = key
        if emit and changed:
            self.changed.emit(key)


class Dot(QWidget):
    def __init__(self, color: str, size: int = 8, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.color = color
        self.setFixedSize(size, size)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(self.color))
        p.drawEllipse(self.rect())
        p.end()


class ColorBar(QWidget):
    def __init__(self, color: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.color = color
        self.setFixedWidth(3)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(self.color))
        p.drawRoundedRect(self.rect(), 1.5, 1.5)
        p.end()


class RoundCheck(QAbstractButton):
    """Circular completion checkbox used in task and objective rows."""

    def __init__(self, checked: bool = False, size: int = 20, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hover = False

    def enterEvent(self, _e) -> None:
        self._hover = True
        self.update()

    def leaveEvent(self, _e) -> None:
        self._hover = False
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(1, 1, self.width() - 2, self.height() - 2)
        if self.isChecked():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.ACCENT))
            p.drawEllipse(r)
            pen = QPen(QColor(theme.BG), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                       Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            s = self.width()
            path = QPainterPath(QPointF(s * 0.28, s * 0.52))
            path.lineTo(QPointF(s * 0.44, s * 0.67))
            path.lineTo(QPointF(s * 0.72, s * 0.36))
            p.drawPath(path)
        else:
            p.setPen(QPen(QColor(theme.ACCENT if self._hover else theme.BORDER_HI), 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(r)
        p.end()


class Toast(QFrame):
    """Transient message shown at the bottom of the window."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("toast")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(10)
        self.icon = QLabel()
        self.text = label("", "toastText")
        lay.addWidget(self.icon)
        lay.addWidget(self.text)
        self._effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._effect)
        self._fade = QPropertyAnimation(self._effect, b"opacity", self)
        self._fade.setDuration(180)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._hide)
        self.hide()

    def show_message(self, text: str, kind: str = "info", ms: int = 3200) -> None:
        color = {"error": theme.DANGER, "success": theme.SUCCESS}.get(kind, theme.ACCENT)
        name = {"error": "close", "success": "check"}.get(kind, "sun")
        self.icon.setPixmap(icons.pixmap(name, 15, color, 2.2))
        self.text.setText(text)
        self.adjustSize()
        parent = self.parentWidget()
        self.move(QPoint((parent.width() - self.width()) // 2, parent.height() - self.height() - 28))
        self.raise_()
        self.show()
        self._fade.stop()
        self._fade.setStartValue(self._effect.opacity() if self.isVisible() else 0.0)
        self._fade.setEndValue(1.0)
        self._fade.start()
        self._timer.start(ms)

    def _hide(self) -> None:
        self._fade.stop()
        self._fade.setStartValue(1.0)
        self._fade.setEndValue(0.0)
        self._fade.finished.connect(self._after_fade)
        self._fade.start()

    def _after_fade(self) -> None:
        self._fade.finished.disconnect(self._after_fade)
        if self._effect.opacity() < 0.05:
            self.hide()


class EmptyState(QWidget):
    def __init__(self, icon_name: str, title: str, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 18, 0, 18)
        lay.setSpacing(6)
        ic = QLabel()
        ic.setPixmap(icons.pixmap(icon_name, 26, theme.TEXT_3, 1.5))
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(ic)
        t = label(title, "body")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(t)
        d = label(text, "muted", wrap=True)
        d.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(d)
