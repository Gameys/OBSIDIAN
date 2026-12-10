"""Duration editors: a large Hours : Minutes : Seconds editor and a compact h/m/s editor."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIntValidator, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QSpinBox, QVBoxLayout, QWidget

from obsidian.services.settings import MAX_DURATION_SECONDS
from obsidian.ui import theme
from obsidian.ui.widgets import label

UNITS = ((3600, 99, "Hours"), (60, 59, "Minutes"), (1, 59, "Seconds"))


def split_seconds(seconds: int) -> tuple[int, int, int]:
    seconds = max(0, min(MAX_DURATION_SECONDS, int(seconds)))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return h, m, s


class DigitField(QLineEdit):
    """One big number (hours, minutes or seconds). Type, use ↑/↓, or scroll while focused."""
    value_edited = Signal(int)

    def __init__(self, maximum: int, unit: str, parent: QWidget | None = None) -> None:
        super().__init__("0", parent)
        self.maximum = maximum
        self.px = 88
        self.setObjectName("digitField")
        self.setAccessibleName(unit)
        self.setToolTip(f"{unit}: type a number (0–{maximum}), or use ↑ ↓")
        self.setValidator(QIntValidator(0, maximum, self))
        self.setMaxLength(len(str(maximum)))
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.textEdited.connect(lambda _t: self.value_edited.emit(self.value()))
        self.editingFinished.connect(self._normalise)
        self._restyle()

    def value(self) -> int:
        text = self.text().strip()
        return min(self.maximum, int(text)) if text.isdigit() else 0

    def set_value(self, value: int) -> None:
        value = max(0, min(self.maximum, int(value)))
        if self.text() != str(value) and not (self.hasFocus() and self.value() == value):
            self.setText(str(value))
        self._restyle()

    def set_px(self, px: int) -> None:
        self.px = px
        self.setFixedSize(int(px * 1.55), int(px * 1.22))
        self._restyle()

    def _normalise(self) -> None:
        self.setText(str(self.value()))
        self._restyle()

    def _restyle(self) -> None:
        colour = theme.TEXT if self.value() or self.hasFocus() else theme.TEXT_3
        line = theme.ACCENT if self.hasFocus() else theme.BORDER
        key = (self.px, colour, line)
        if getattr(self, "_style_key", None) == key:
            return
        self._style_key = key
        self.setStyleSheet(
            f"QLineEdit#digitField {{ background: transparent; border: none; border-radius: 0;"
            f" border-bottom: 1px solid {line}; padding: 0; color: {colour};"
            f" font-family: '{theme.FONT_FAMILY}'; font-size: {self.px}px; font-weight: 300;"
            f" selection-background-color: {theme.ACCENT_DIM}; selection-color: {theme.TEXT}; }}")

    def _step(self, delta: int) -> None:
        value = max(0, min(self.maximum, self.value() + delta))
        self.setText(str(value))
        self._restyle()
        self.value_edited.emit(value)
        self.selectAll()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self._step(1 if event.key() == Qt.Key.Key_Up else -1)
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Escape):
            self.clearFocus()
            return
        super().keyPressEvent(event)
        self._restyle()

    def wheelEvent(self, event) -> None:
        if not self.hasFocus():  # let the page scroll unless the field is being edited
            event.ignore()
            return
        dy = event.angleDelta().y()
        if dy:
            self._step(1 if dy > 0 else -1)
        event.accept()

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        self._restyle()
        QTimer.singleShot(0, self.selectAll)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self._normalise()


class ColonDots(QWidget):
    """The two dots between the big numbers."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.set_px(88)

    def set_px(self, px: int) -> None:
        self.px = px
        self.setFixedSize(max(14, int(px * 0.45)), int(px * 1.22))
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.TEXT_3))
        d = max(5.0, self.px * 0.13)
        x = (self.width() - d) / 2
        mid = self.height() / 2
        gap = self.px * 0.2
        p.drawEllipse(QRectF(x, mid - gap - d, d, d))
        p.drawEllipse(QRectF(x, mid + gap, d, d))
        p.end()


class BigDurationEditor(QWidget):
    """Large ``H : M : S`` editor. Emits ``changed(total_seconds)`` as the user edits (may be 0).

    With ``read_only=True`` it is a display only, used for the running countdown.
    """
    changed = Signal(int)

    def __init__(self, parent: QWidget | None = None, read_only: bool = False) -> None:
        super().__init__(parent)
        self.read_only = read_only
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self.fields: list[DigitField] = []
        self.captions = []
        self.colons: list[ColonDots] = []
        for i, (_mult, maximum, unit) in enumerate(UNITS):
            if i:
                colon = ColonDots()
                self.colons.append(colon)
                row.addWidget(colon, 0, Qt.AlignmentFlag.AlignTop)
            col = QVBoxLayout()
            col.setSpacing(6)
            field = DigitField(maximum, unit)
            if read_only:
                field.setReadOnly(True)
                field.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                field.setCursor(Qt.CursorShape.ArrowCursor)
                field.setToolTip("")
                field.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            field.value_edited.connect(lambda _v: self.changed.emit(self.seconds()))
            self.fields.append(field)
            col.addWidget(field, 0, Qt.AlignmentFlag.AlignHCenter)
            cap = label(unit, "muted")
            cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.captions.append(cap)
            col.addWidget(cap)
            row.addLayout(col)
        self.hours, self.minutes, self.secs = self.fields
        self.set_px(88)

    def seconds(self) -> int:
        return sum(f.value() * mult for f, (mult, _mx, _u) in zip(self.fields, UNITS))

    def set_seconds(self, seconds: int) -> None:
        for field, value in zip(self.fields, split_seconds(seconds)):
            field.set_value(value)

    def set_px(self, px: int) -> None:
        for f in self.fields:
            f.set_px(px)
        for c in self.colons:
            c.set_px(px)
        self.layout().setSpacing(max(4, px // 8))


class ProgressLine(QWidget):
    """A thin rounded progress bar (used under the countdown)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.value = 0.0
        self.setFixedHeight(4)

    def set_value(self, value: float) -> None:
        value = max(0.0, min(1.0, float(value)))
        if abs(value - self.value) > 1e-4:
            self.value = value
            self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        r = self.height() / 2
        p.setBrush(QColor(theme.PANEL_3))
        p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), r, r)
        if self.value > 0:
            p.setBrush(QColor(theme.ACCENT))
            p.drawRoundedRect(QRectF(0, 0, max(self.height(), self.width() * self.value), self.height()), r, r)
        p.end()


class DurationEdit(QWidget):
    """Compact hours / minutes / seconds spin boxes for settings rows."""
    changed = Signal(int)

    def __init__(self, seconds: int = 0, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.spins: list[QSpinBox] = []
        for _mult, maximum, unit in UNITS:
            spin = QSpinBox()
            spin.setRange(0, maximum)
            spin.setSuffix(" " + unit[0].lower())
            spin.setFixedWidth(58)
            spin.setMinimumHeight(34)  # never squeeze the text when the card is short on space
            spin.setAlignment(Qt.AlignmentFlag.AlignRight)
            spin.setKeyboardTracking(False)
            spin.setAccessibleName(unit)
            spin.valueChanged.connect(self._edited)
            self.spins.append(spin)
            row.addWidget(spin)
        self._last = 0
        self.set_seconds(seconds)

    def seconds(self) -> int:
        return sum(s.value() * mult for s, (mult, _mx, _u) in zip(self.spins, UNITS))

    def set_seconds(self, seconds: int) -> None:
        for spin, value in zip(self.spins, split_seconds(seconds)):
            spin.blockSignals(True)
            spin.setValue(value)
            spin.blockSignals(False)
        self._last = self.seconds()

    def _edited(self, _v: int) -> None:
        total = self.seconds()
        if total <= 0:  # a phase can't last zero seconds: put the last good value back
            self.set_seconds(self._last)
            return
        self._last = total
        self.changed.emit(total)
