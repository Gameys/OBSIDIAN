"""Frosted theme: glass palette, translucent stylesheet and the blurred-wallpaper backdrop."""
from __future__ import annotations

from PySide6.QtCore import QRect, QSize
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QWidget

from obsidian.ui import frost, theme


def _image(w=400, h=300, colour="#FF3366") -> QImage:
    img = QImage(w, h, QImage.Format.Format_RGB32)
    img.fill(QColor(colour))
    return img


def test_frosted_preset_is_glass_and_others_are_not():
    assert "frosted" in theme.PRESETS and theme.PRESETS["frosted"]["name"] == "Frosted"
    assert theme.compute_palette("frosted")["GLASS"] is True
    assert theme.compute_palette("obsidian")["GLASS"] is False
    # a custom accent keeps the glass
    assert theme.compute_palette("frosted", {"ACCENT": "#FF8800"})["GLASS"] is True


def test_stylesheet_is_translucent_only_when_frosted(qapp):
    try:
        theme.configure("frosted", {})
        glass = theme.stylesheet()
        theme.configure("obsidian", {})
        plain = theme.stylesheet()
    finally:
        theme.configure(None, {})
    assert "rgba(" in glass and "QAbstractScrollArea" in glass
    assert "#card { background: rgba(" in glass.replace("{{", "{")
    assert "QAbstractScrollArea > QWidget#qt_scrollarea_viewport" not in plain
    assert "QDialog { background: #" in glass  # dialogs and menus stay solid and readable


def test_rgba_helper():
    assert theme.rgba("#FF0000", 0.5) == "rgba(255, 0, 0, 128)"
    assert theme.rgba("#000000", 2) == "rgba(0, 0, 0, 255)"


def test_place_fill_fit_and_blur_keep_screen_size():
    wide = _image(800, 200)
    for style in ("fill", "fit", "stretch"):
        assert frost.place(wide, QSize(300, 300), style, QColor("black")).size() == QSize(300, 300)
    fit = frost.place(wide, QSize(300, 300), "fit", QColor("black"))
    assert fit.pixelColor(150, 5) == QColor("black")          # letterboxed
    fill = frost.place(wide, QSize(300, 300), "fill", QColor("black"))
    assert fill.pixelColor(150, 5) == QColor("#FF3366")       # covered
    assert frost.blur(_image(), QSize(640, 480)).size() == QSize(640, 480)


def test_tint_is_stronger_over_bright_wallpapers():
    assert frost.tint_strength(0.58, 0.0, dark=True) == 0.58
    bright = frost.tint_strength(0.58, 1.0, dark=True)
    assert 0.8 < bright <= 0.92
    assert frost.tint_strength(0.58, 1.0, dark=False) == 0.58
    assert frost.average_luminance(_image(colour="#FFFFFF")) > 0.99
    assert frost.average_luminance(_image(colour="#000000")) < 0.01


def test_glass_paints_the_wallpaper_behind_a_widget(qapp):
    src = frost.source()
    try:
        src.set_image(_image(1920, 1080, "#3366FF"))
        w = QWidget()
        w.setGeometry(50, 50, 200, 120)
        out = QImage(200, 120, QImage.Format.Format_ARGB32)
        out.fill(0)
        p = QPainter(out)
        frost.paint_glass(p, w, "#000000", 0.5)
        p.end()
        c = out.pixelColor(100, 60)
        assert c.blue() > c.red() and c.blue() > 40    # blue wallpaper shows through the wash
        assert src.screen_pixmap(QRect(0, 0, 640, 480), QRect(0, 0, 640, 480)).size() == QSize(640, 480)
    finally:
        src.set_image(None)


def test_wallpaper_change_is_noticed(qapp):
    src = frost.FrostSource()
    seen = []
    src.changed.connect(lambda: seen.append(1))
    src.set_image(_image())
    src.set_image(_image(colour="#00FF00"))
    assert seen  # widgets repaint when the wallpaper changes
