"""Frosted glass: a blurred, tinted copy of the desktop wallpaper painted behind a window.

This is how Windows' own Mica material works. Unlike DWM acrylic it stays frosted when the
window isn't focused, works on Windows 10 and 11, and suits desktop widgets (they sit on the
wallpaper). Windows behind the app are not shown through it; the wallpaper is.

Nothing is sent anywhere: the wallpaper file is read locally and blurred in memory.
"""
from __future__ import annotations

import ctypes
import logging
import os
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from obsidian.ui import theme

log = logging.getLogger(__name__)

BLUR_STEPS = (40, 10)  # downscale factors: strong blur, then smooth back out
_STYLE_FILL, _STYLE_FIT, _STYLE_STRETCH, _STYLE_SPAN = "fill", "fit", "stretch", "span"


def wallpaper_path() -> Path | None:
    """The image Windows shows on the desktop (None for a solid colour or if unavailable)."""
    if sys.platform == "win32":
        try:
            buf = ctypes.create_unicode_buffer(520)
            if ctypes.windll.user32.SystemParametersInfoW(0x0073, len(buf), buf, 0):  # SPI_GETDESKWALLPAPER
                p = Path(buf.value)
                if buf.value and p.is_file():
                    return p
        except (AttributeError, OSError):
            pass
        transcoded = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Themes" / "TranscodedWallpaper"
        if transcoded.is_file():
            return transcoded
    return None


def wallpaper_style() -> str:
    if sys.platform != "win32":
        return _STYLE_FILL
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop") as key:
            style = str(winreg.QueryValueEx(key, "WallpaperStyle")[0])
    except OSError:
        return _STYLE_FILL
    return {"6": _STYLE_FIT, "2": _STYLE_STRETCH, "22": _STYLE_SPAN}.get(style, _STYLE_FILL)


def desktop_colour() -> QColor:
    if sys.platform == "win32":
        try:
            v = ctypes.windll.user32.GetSysColor(1)  # COLOR_DESKTOP, 0x00BBGGRR
            return QColor(v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF)
        except (AttributeError, OSError):
            pass
    return QColor(theme.BG)


def blur(image: QImage, size: QSize) -> QImage:
    """Very soft blur: shrink hard, then scale back up smoothly in two steps."""
    w, h = max(1, size.width()), max(1, size.height())
    small = image.scaled(max(2, w // BLUR_STEPS[0]), max(2, h // BLUR_STEPS[0]),
                         Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    mid = small.scaled(max(2, w // BLUR_STEPS[1]), max(2, h // BLUR_STEPS[1]),
                       Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    return mid.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)


def place(image: QImage, target: QSize, style: str, fill: QColor) -> QImage:
    """Lay the wallpaper out on a screen of ``target`` size like Windows does."""
    out = QImage(target, QImage.Format.Format_RGB32)
    out.fill(fill)
    if image.isNull():
        return out
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    if style == _STYLE_STRETCH:
        p.drawImage(QRect(QPoint(0, 0), target), image)
    else:
        mode = (Qt.AspectRatioMode.KeepAspectRatio if style == _STYLE_FIT
                else Qt.AspectRatioMode.KeepAspectRatioByExpanding)
        scaled = image.size().scaled(target, mode)
        x = (target.width() - scaled.width()) // 2
        y = (target.height() - scaled.height()) // 2
        p.drawImage(QRect(x, y, scaled.width(), scaled.height()), image)
    p.end()
    return out


def average_luminance(image: QImage) -> float:
    tiny = image.scaled(16, 16, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    total = 0.0
    for y in range(tiny.height()):
        for x in range(tiny.width()):
            c = tiny.pixelColor(x, y)
            total += (0.2126 * c.red() + 0.7152 * c.green() + 0.0722 * c.blue()) / 255
    return total / max(1, tiny.width() * tiny.height())


def tint_strength(alpha: float, brightness: float, dark: bool) -> float:
    """Raise the wash over bright wallpapers (dark themes) so text keeps its contrast."""
    if not dark:
        return alpha
    return min(0.92, alpha + (1 - alpha) * 0.65 * max(0.0, min(1.0, brightness)))


class FrostSource(QObject):
    """Blurred wallpaper per screen, cached; notices when the wallpaper changes."""
    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._override: QImage | None = None
        self._signature: tuple | None = None
        self._image: QImage | None = None
        self._style = _STYLE_FILL
        self._cache: dict[tuple, QPixmap] = {}
        self.brightness = 0.0  # 0..1, average of the wallpaper; bright ones get a stronger tint
        self._timer = QTimer(self)
        self._timer.setInterval(15000)
        self._timer.timeout.connect(self.check)

    def set_image(self, image: QImage | None) -> None:
        """Use this picture instead of the wallpaper (tests and screenshots)."""
        self._override = image
        self._override_gen = getattr(self, "_override_gen", 0) + 1
        self.check()

    def _current_signature(self) -> tuple:
        if self._override is not None:
            return ("override", getattr(self, "_override_gen", 0))
        path = wallpaper_path()
        try:
            stamp = path.stat().st_mtime_ns if path else 0
        except OSError:
            stamp = 0
        return (str(path or ""), stamp, wallpaper_style())

    def check(self) -> None:
        sig = self._current_signature()
        if sig == self._signature:
            return
        first = self._signature is None
        self._signature = sig
        self._cache.clear()
        if self._override is not None:
            self._image, self._style = self._override, _STYLE_FILL
        else:
            path = Path(sig[0]) if sig[0] else None
            img = QImage(str(path)) if path else QImage()
            if path and img.isNull():
                log.info("Could not read the wallpaper for the frosted theme")
            self._image, self._style = img, sig[2]
        if not self._timer.isActive():
            self._timer.start()
        if not first:
            self.changed.emit()

    def screen_pixmap(self, screen_rect: QRect, virtual_rect: QRect) -> QPixmap:
        if self._signature is None:
            self.check()
        span = self._style == _STYLE_SPAN
        key = (screen_rect.size().width(), screen_rect.size().height(), span,
               (virtual_rect.x(), virtual_rect.y(), virtual_rect.width(), virtual_rect.height()) if span else None,
               (screen_rect.x(), screen_rect.y()) if span else None)
        pm = self._cache.get(key)
        if pm is None:
            image = self._image if self._image is not None else QImage()
            if span:  # one picture across all monitors: cut out this screen's part
                whole = place(image, virtual_rect.size(), _STYLE_FILL, desktop_colour())
                laid = whole.copy(screen_rect.translated(-virtual_rect.topLeft()))
            else:
                laid = place(image, screen_rect.size(), self._style, desktop_colour())
            blurred = blur(laid, screen_rect.size())
            self.brightness = average_luminance(blurred)
            pm = QPixmap.fromImage(blurred)
            self._cache[key] = pm
        return pm

    def paint(self, painter: QPainter, widget: QWidget, rect: QRectF | None = None) -> None:
        """Paint the frosted wallpaper slice that lies behind ``widget`` (in its own coordinates)."""
        rect = QRectF(widget.rect()) if rect is None else rect
        top_left = widget.mapToGlobal(QPoint(0, 0))
        centre = widget.mapToGlobal(widget.rect().center())  # the monitor under the window's middle
        screen = QGuiApplication.screenAt(centre) or widget.screen() or QGuiApplication.primaryScreen()
        if screen is None:
            painter.fillRect(rect, QColor(theme.BG))
            return
        geo = screen.geometry()
        pm = self.screen_pixmap(geo, screen.virtualGeometry())
        painter.fillRect(rect, QColor(theme.BG))  # for any part hanging off the screen
        source = QRectF(rect).translated(top_left.x() - geo.x(), top_left.y() - geo.y())
        painter.drawPixmap(rect, pm, source)


_SOURCE: FrostSource | None = None


def source() -> FrostSource:
    global _SOURCE
    if _SOURCE is None:
        _SOURCE = FrostSource()
    return _SOURCE


def paint_glass(painter: QPainter, widget: QWidget, tint: str, alpha: float, rect: QRectF | None = None) -> None:
    """Frosted wallpaper plus a colour wash (``alpha`` 0..1 of ``tint``)."""
    rect = QRectF(widget.rect()) if rect is None else rect
    src = source()
    src.paint(painter, widget, rect)
    strength = tint_strength(alpha, src.brightness, theme.DARK)
    painter.fillRect(rect, theme.qcolor(tint, int(255 * strength)))
