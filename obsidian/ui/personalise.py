"""Personalise: colours (presets + custom), display name and logo."""
from __future__ import annotations

import logging
from typing import Callable

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton, QColorDialog, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QVBoxLayout, QWidget,
)

from obsidian import APP_NAME
from obsidian.core.validation import ValidationError
from obsidian.integrations import windows
from obsidian.ui import branding, theme
from obsidian.ui.widgets import Card, button, divider, label

log = logging.getLogger(__name__)

COLOR_LABELS = {"ACCENT": "Accent", "BG": "Background", "PANEL": "Panels", "TEXT": "Text"}


class PresetSwatch(QAbstractButton):
    """A small painted card showing a preset's background, panel, text and accent."""

    def __init__(self, key: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.key = key
        self.palette_ = theme.compute_palette(key)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(112, 70)
        tip = theme.PRESETS[key]["name"]
        if theme.PRESETS[key].get("glass"):
            tip += ": see-through frosted glass over your desktop wallpaper (window and desktop widgets)"
        self.setToolTip(tip)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette_
        outer = QRectF(1, 1, self.width() - 2, self.height() - 2)
        path = QPainterPath()
        path.addRoundedRect(outer, 10, 10)
        p.fillPath(path, QColor(str(pal["BG"])))
        p.setPen(QPen(QColor(theme.ACCENT if self.isChecked() else theme.BORDER), 2 if self.isChecked() else 1))
        p.drawPath(path)
        inner = QPainterPath()
        inner.addRoundedRect(QRectF(10, 10, self.width() - 20, 26), 6, 6)
        p.fillPath(inner, QColor(str(pal["PANEL"])))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(str(pal["ACCENT"])))
        p.drawRoundedRect(QRectF(16, 17, 28, 5), 2.5, 2.5)
        p.setBrush(QColor(str(pal["TEXT_2"])))
        p.drawRoundedRect(QRectF(16, 26, 46, 4), 2, 2)
        p.setPen(QColor(str(pal["TEXT"])))
        p.setFont(theme.font(11, QFont.Weight.Medium))
        p.drawText(QRectF(10, 42, self.width() - 20, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   theme.PRESETS[self.key]["name"])
        p.end()


class ColorButton(QPushButton):
    """Shows a colour + hex; click to pick a new one."""
    picked = Signal(str, str)  # token, hex

    def __init__(self, token: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.token = token
        self.value = "#000000"
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(18, 18))
        self.setMinimumWidth(150)
        self.clicked.connect(self._pick)

    def set_value(self, hex_value: str) -> None:
        self.value = hex_value
        pm = QPixmap(36, 36)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor(hex_value))
        p.setPen(QPen(QColor(theme.BORDER_HI), 2))
        p.drawRoundedRect(QRectF(2, 2, 32, 32), 9, 9)
        p.end()
        pm.setDevicePixelRatio(2)
        from PySide6.QtGui import QIcon
        self.setIcon(QIcon(pm))
        self.setText(f"  {COLOR_LABELS[self.token]}  {hex_value.upper()}")

    def _pick(self) -> None:
        dialog = QColorDialog(QColor(self.value), self.window())
        dialog.setWindowTitle(f"Choose the {COLOR_LABELS[self.token].lower()} colour")
        dialog.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog, True)
        if dialog.exec():
            color = dialog.selectedColor()
            if color.isValid():
                self.picked.emit(self.token, color.name().upper())


class PalettePreview(QWidget):
    """Miniature of the app drawn with the pending palette."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.pal = theme.compute_palette()
        self.name = APP_NAME
        self.logo: QImage | None = None
        self.setFixedHeight(150)
        self.setMinimumWidth(240)

    def set_state(self, pal: dict, name: str, logo: QImage | None) -> None:
        self.pal, self.name, self.logo = pal, name, logo
        self.update()

    def paintEvent(self, _event) -> None:
        pal = self.pal
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        frame = QPainterPath()
        frame.addRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 12, 12)
        p.fillPath(frame, QColor(str(pal["BG"])))
        p.setClipPath(frame)
        # sidebar
        p.fillRect(QRectF(0, 0, 70, h), QColor(str(pal["SIDEBAR"])))
        if self.logo is not None:
            p.drawImage(QRectF(10, 10, 16, 16), self.logo)
        else:
            p.setPen(QPen(QColor(str(pal["SILVER"])), 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QRectF(12, 12, 12, 12))
        p.setPen(QColor(str(pal["TEXT"])))
        p.setFont(theme.font(8, QFont.Weight.DemiBold, 1.2))
        p.drawText(QRectF(29, 10, 40, 16), Qt.AlignmentFlag.AlignVCenter, self.name.upper()[:8])
        for i in range(4):
            y = 40 + i * 18
            if i == 0:
                sel = QPainterPath()
                sel.addRoundedRect(QRectF(6, y - 3, 58, 14), 4, 4)
                p.fillPath(sel, QColor(str(pal["PANEL_2"])))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(str(pal["TEXT"] if i == 0 else pal["TEXT_3"])))
            p.drawRoundedRect(QRectF(12, y + 1, 34 - i * 4, 5), 2, 2)
        # content cards
        for i, (x, cw) in enumerate(((80, (w - 100) * 0.6), (90 + (w - 100) * 0.6, (w - 100) * 0.4))):
            card = QPainterPath()
            card.addRoundedRect(QRectF(x, 12, cw, 70), 8, 8)
            p.fillPath(card, QColor(str(pal["PANEL"])))
            p.setPen(QPen(QColor(str(pal["BORDER"])), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)  # outline only; don't repaint with the last fill colour
            p.drawPath(card)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(str(pal["TEXT"])))
            p.drawRoundedRect(QRectF(x + 10, 24, cw * 0.5, 9), 3, 3)
            p.setBrush(QColor(str(pal["TEXT_2"])))
            p.drawRoundedRect(QRectF(x + 10, 40, cw * 0.7, 5), 2, 2)
            p.setBrush(QColor(str(pal["PANEL_3"])))
            p.drawRoundedRect(QRectF(x + 10, 60, cw - 20, 6), 3, 3)
            p.setBrush(QColor(str(pal["ACCENT"])))
            p.drawRoundedRect(QRectF(x + 10, 60, (cw - 20) * (0.65 if i == 0 else 0.35), 6), 3, 3)
        # heatmap strip
        for col in range(14):
            for row in range(3):
                level = (col * 7 + row * 3) % 5
                p.setBrush(QColor(str(pal["LEVELS"][level])))
                p.drawRoundedRect(QRectF(80 + col * 11, 94 + row * 11, 8, 8), 2, 2)
        # primary button
        btn = QPainterPath()
        btn.addRoundedRect(QRectF(w - 90, h - 36, 74, 22), 6, 6)
        p.fillPath(btn, QColor(str(pal["PRIMARY_BG"])))
        p.setPen(QColor(str(pal["PRIMARY_FG"])))
        p.setFont(theme.font(10, QFont.Weight.DemiBold))
        p.drawText(QRectF(w - 90, h - 36, 74, 22), Qt.AlignmentFlag.AlignCenter, "Start")
        p.setClipping(False)
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(frame)
        p.end()


class PersonaliseCard(Card):
    """Pending changes are previewed live and applied together with a restart."""

    def __init__(self, ctx, toast: Callable[[str, str], None], restart: Callable[[], None],
                 parent: QWidget | None = None) -> None:
        super().__init__("Personalise", parent=parent)
        self.ctx = ctx
        self.toast = toast
        self.restart = restart
        self.saved = {"preset": theme.ACTIVE_PRESET, "overrides": dict(theme.ACTIVE_OVERRIDES),
                      "name": branding.NAME, "logo": branding.CUSTOM_LOGO}
        self.preset = self.saved["preset"]
        self.overrides: dict[str, str] = dict(self.saved["overrides"])
        self.logo_action = "keep"  # keep | set | remove
        self.logo_image: QImage | None = None

        # name -----------------------------------------------------------------
        self.body.addWidget(label("NAME", "cardTitle"))
        self.name_edit = QLineEdit(branding.NAME)
        self.name_edit.setPlaceholderText(APP_NAME)
        self.name_edit.setMaxLength(branding.MAX_NAME)
        self.name_edit.textChanged.connect(lambda _t: self._changed())
        self.body.addWidget(self.name_edit)
        self.body.addWidget(label("Shown in the window title, sidebar, tray, notifications, widget and desktop "
                                  "shortcut.", "muted", wrap=True))
        self.body.addWidget(divider())

        # logo -----------------------------------------------------------------
        self.body.addWidget(label("LOGO", "cardTitle"))
        lrow = QHBoxLayout()
        lrow.setSpacing(12)
        self.logo_preview = QLabel()
        self.logo_preview.setFixedSize(52, 52)
        self.logo_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.logo_preview.setObjectName("subCard")
        lrow.addWidget(self.logo_preview)
        lcol = QVBoxLayout()
        lbtns = QHBoxLayout()
        choose = button("Choose image…", "", "upload")
        choose.clicked.connect(self._choose_logo)
        self.default_logo_btn = button("Use default", "ghost")
        self.default_logo_btn.clicked.connect(self._default_logo)
        lbtns.addWidget(choose)
        lbtns.addWidget(self.default_logo_btn)
        lbtns.addStretch(1)
        lcol.addLayout(lbtns)
        lcol.addWidget(label("PNG, JPG, ICO, BMP or SVG. Used in the app, taskbar, tray and desktop shortcut. "
                             "Square images look best.", "muted", wrap=True))
        lrow.addLayout(lcol, 1)
        self.body.addLayout(lrow)
        self.body.addWidget(divider())

        # colours --------------------------------------------------------------
        self.body.addWidget(label("THEME", "cardTitle"))
        grid = QGridLayout()
        grid.setSpacing(8)
        self.swatches: dict[str, PresetSwatch] = {}
        for i, key in enumerate(theme.PRESETS):
            sw = PresetSwatch(key)
            sw.clicked.connect(lambda _=False, k=key: self._pick_preset(k))
            self.swatches[key] = sw
            grid.addWidget(sw, i // 4, i % 4)
        self.swatch_grid = grid
        self.body.addLayout(grid)
        self.body.addWidget(label("YOUR COLOURS", "cardTitle"))
        cgrid = QGridLayout()
        cgrid.setSpacing(8)
        self.color_buttons: dict[str, ColorButton] = {}
        for i, token in enumerate(theme.EDITABLE):
            cb = ColorButton(token)
            cb.picked.connect(self._pick_color)
            self.color_buttons[token] = cb
            cgrid.addWidget(cb, i // 2, i % 2)
        self.body.addLayout(cgrid)
        self.preview = PalettePreview()
        self.body.addWidget(self.preview)
        self.body.addWidget(divider())

        # graph colours (independent of the theme; applied instantly) -----------------
        self.body.addWidget(label("GRAPH COLOURS", "cardTitle"))
        self.body.addWidget(label("Colours of the Focus and Objectives contribution graphs. Applies instantly.",
                                  "muted", wrap=True))
        ggrid = QGridLayout()
        ggrid.setSpacing(8)
        self.graph_buttons: dict[str, QPushButton] = {}
        for i, (key, name) in enumerate(theme.HEATMAP_STYLES.items()):
            b = QPushButton(f"  {name}")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setIconSize(QSize(58, 12))
            b.clicked.connect(lambda _=False, k=key: self._pick_graph_style(k))
            self.graph_buttons[key] = b
            ggrid.addWidget(b, i // 2, i % 2)
        self.graph_grid = ggrid
        self.body.addLayout(ggrid)
        ctx.settings.changed.connect(self._on_graph_setting)
        self._render_graph_buttons()
        self.body.addWidget(divider())

        # apply ----------------------------------------------------------------
        arow = QHBoxLayout()
        self.status = label("", "muted", wrap=True)
        arow.addWidget(self.status, 1)
        reset = button("Reset all", "ghost")
        reset.clicked.connect(self._reset_all)
        arow.addWidget(reset)
        self.apply_btn = button("Apply && restart", "primary", "refresh")  # && = a literal "&" in Qt
        self.apply_btn.clicked.connect(self.apply)
        arow.addWidget(self.apply_btn)
        self.body.addLayout(arow)
        self._changed()

    def set_columns(self, columns: int) -> None:
        """Swatches per row (2 in compact windows)."""
        for i, sw in enumerate(self.swatches.values()):
            self.swatch_grid.removeWidget(sw)
            self.swatch_grid.addWidget(sw, i // columns, i % columns)

    # ---- graph colours ------------------------------------------------------------
    def _pick_graph_style(self, key: str) -> None:
        from obsidian.ui import activity
        if key == "custom":
            if not activity.pick_custom_color(self.ctx, self):
                self._render_graph_buttons()  # cancelled: restore the checked state
            return
        self.ctx.settings.set("heatmap_style", key)

    def _on_graph_setting(self, key: str, _value) -> None:
        if key in ("heatmap_style", "heatmap_color"):
            self._render_graph_buttons()

    def _render_graph_buttons(self) -> None:
        from obsidian.ui import activity
        activity.set_graph_style(self.ctx.settings)
        for key, b in self.graph_buttons.items():
            b.setIcon(activity.style_icon(theme.heatmap_levels(key, activity.CUSTOM)))
            b.setChecked(key == activity.STYLE)

    # ---- state ------------------------------------------------------------------
    def pending_palette(self) -> dict:
        return theme.compute_palette(self.preset, self.overrides)

    def dirty(self) -> bool:
        name = " ".join(self.name_edit.text().split())
        return (self.preset != self.saved["preset"] or self.overrides != self.saved["overrides"]
                or name != self.saved["name"] or self.logo_action != "keep")

    def _logo_for_preview(self) -> QImage | None:
        if self.logo_action == "set":
            return self.logo_image
        if self.logo_action == "remove":
            return None
        if branding.CUSTOM_LOGO and branding.logo_png().exists():
            return QImage(str(branding.logo_png()))
        return None

    def _changed(self) -> None:
        pal = self.pending_palette()
        for key, sw in self.swatches.items():
            sw.setChecked(key == self.preset)
        for token, cb in self.color_buttons.items():
            cb.set_value(str(pal[token]))
        logo = self._logo_for_preview()
        if logo is not None:
            pm = QPixmap.fromImage(logo).scaled(88, 88, Qt.AspectRatioMode.KeepAspectRatio,
                                               Qt.TransformationMode.SmoothTransformation)
            pm.setDevicePixelRatio(2)
            self.logo_preview.setPixmap(pm)
        else:
            from obsidian.ui import icons
            self.logo_preview.setPixmap(icons.pixmap("logo", 36, theme.SILVER, 1.3))
        self.default_logo_btn.setEnabled(logo is not None)
        name = " ".join(self.name_edit.text().split()) or APP_NAME
        self.preview.set_state(pal, name, logo)
        dirty = self.dirty()
        self.apply_btn.setEnabled(dirty)
        self.status.setText("Changes are previewed above and apply after a quick restart." if dirty
                            else "Pick a theme or your own colours, rename the app, or change its logo.")

    def _pick_preset(self, key: str) -> None:
        self.preset = key
        self.overrides = {}  # a preset starts clean; custom colours go on top of it
        self._changed()

    def _pick_color(self, token: str, hex_value: str) -> None:
        if theme.valid_hex(hex_value):
            self.overrides[token] = hex_value
            self._changed()

    def _choose_logo(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose a logo image", "",
                                              "Images (*.png *.jpg *.jpeg *.ico *.bmp *.svg *.webp)")
        if not path:
            return
        self.set_logo_file(path)

    def set_logo_file(self, path: str) -> bool:
        try:
            self.logo_image = branding.load_logo_image(path)
        except ValidationError as exc:
            self.toast(str(exc), "error")
            return False
        self.logo_action = "set"
        self._changed()
        return True

    def _default_logo(self) -> None:
        self.logo_action = "remove" if branding.CUSTOM_LOGO else "keep"
        self.logo_image = None
        self._changed()

    def _reset_all(self) -> None:
        self.preset = theme.DEFAULT_PRESET
        self.overrides = {}
        self.name_edit.setText(APP_NAME)
        self._default_logo()
        self._changed()

    # ---- apply --------------------------------------------------------------------
    def apply(self) -> bool:
        try:
            name = branding.validate_name(self.name_edit.text())
        except ValidationError as exc:
            self.toast(str(exc), "error")
            return False
        old_name = branding.NAME
        st = self.ctx.settings
        st.set("theme_preset", self.preset)
        st.set("theme_overrides", dict(self.overrides))
        st.set("app_name", name)
        try:
            if self.logo_action == "set" and self.logo_image is not None:
                branding.save_logo(self.logo_image)
                st.set("custom_logo", True)
            elif self.logo_action == "remove":
                branding.remove_logo()
                st.set("custom_logo", False)
        except ValidationError as exc:
            self.toast(str(exc), "error")
            return False
        branding.configure(st)  # so the shortcut below uses the new name/icon
        self._refresh_shortcut(old_name)
        log.info("Personalisation applied (preset=%s, custom colours=%d, logo=%s)",
                 self.preset, len(self.overrides), branding.CUSTOM_LOGO)
        self.restart()
        return True

    @staticmethod
    def _refresh_shortcut(old_name: str) -> None:
        """Rename/re-icon the desktop shortcut if the user has one."""
        try:
            old = windows.shortcut_path(old_name)
            if not old.exists():
                return
            windows.create_desktop_shortcut()
            if old != windows.shortcut_path():
                old.unlink(missing_ok=True)
        except Exception:  # shortcut refresh is best-effort
            log.exception("Could not refresh the desktop shortcut")
