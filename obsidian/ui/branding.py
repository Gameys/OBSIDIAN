"""User branding: display name and custom logo (window/tray/taskbar icon, in-app logo, desktop shortcut).

The internal identity (exe name, data folder, startup entry, credential names) stays "OBSIDIAN" so
renaming never breaks updates, startup or saved data — only what you see changes.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap

from obsidian import APP_NAME
from obsidian.config import data_dir, resource_path
from obsidian.core.validation import ValidationError

log = logging.getLogger(__name__)

NAME = APP_NAME           # active display name
CUSTOM_LOGO = False       # active: whether a user logo is in use
MAX_NAME = 24
_FORBIDDEN = re.compile(r'[\\/:*?"<>|\x00-\x1f]')  # can't appear in a Windows file name (shortcut)
LOGO_SIZE = 256


def branding_dir() -> Path:
    path = data_dir() / "branding"
    path.mkdir(parents=True, exist_ok=True)
    return path


def logo_png() -> Path:
    return branding_dir() / "logo.png"


def logo_ico() -> Path:
    return branding_dir() / "logo.ico"


def validate_name(value: object) -> str:
    if not isinstance(value, str):
        raise ValidationError("The name must be text.")
    name = " ".join(value.split())
    if not name:
        raise ValidationError("The name can't be empty.")
    if len(name) > MAX_NAME:
        raise ValidationError(f"The name can be at most {MAX_NAME} characters.")
    if _FORBIDDEN.search(name):
        raise ValidationError('The name can\'t contain \\ / : * ? " < > |')
    return name


def configure(settings) -> None:
    """Activate the saved name/logo. Call before UI modules build their widgets."""
    global NAME, CUSTOM_LOGO
    try:
        NAME = validate_name(settings.get("app_name") or APP_NAME)
    except ValidationError:
        NAME = APP_NAME
    CUSTOM_LOGO = bool(settings.get("custom_logo")) and logo_png().exists()


def load_logo_image(path: str | Path) -> QImage:
    """Load any image (PNG, JPG, ICO, BMP, SVG…) and fit it into a transparent 256×256 square."""
    p = Path(path)
    if not p.is_file():
        raise ValidationError("That file doesn't exist.")
    if p.stat().st_size > 20 * 1024 * 1024:
        raise ValidationError("That image is too large (20 MB maximum).")
    src = QImage(str(p))
    if src.isNull():
        raise ValidationError("That file isn't an image the app can read (try PNG, JPG or ICO).")
    scaled = src.scaled(QSize(LOGO_SIZE, LOGO_SIZE), Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation)
    out = QImage(LOGO_SIZE, LOGO_SIZE, QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.drawImage(QRect((LOGO_SIZE - scaled.width()) // 2, (LOGO_SIZE - scaled.height()) // 2,
                            scaled.width(), scaled.height()), scaled)
    painter.end()
    return out


def save_logo(image: QImage) -> None:
    """Store the logo as PNG (app) and ICO (desktop shortcut)."""
    if not image.save(str(logo_png()), "PNG"):
        raise ValidationError("Could not save the logo.")
    ico = image.scaled(QSize(256, 256), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    if not ico.save(str(logo_ico()), "ICO"):
        log.warning("ICO writer unavailable; desktop shortcut keeps the default icon")
        logo_ico().unlink(missing_ok=True)


def remove_logo() -> None:
    for f in (logo_png(), logo_ico()):
        f.unlink(missing_ok=True)


def app_icon() -> QIcon:
    if CUSTOM_LOGO and logo_png().exists():
        return QIcon(str(logo_png()))
    ico = resource_path("assets", "obsidian.ico")
    if ico.exists():
        return QIcon(str(ico))
    from obsidian.ui import icons, theme
    return QIcon(icons.pixmap("logo", 64, theme.SILVER))


def logo_pixmap(size: int, color: str | None = None, stroke: float = 1.4) -> QPixmap:
    """The in-app logo at ``size`` px: the user's image, or the built-in line mark."""
    if CUSTOM_LOGO and logo_png().exists():
        pm = QPixmap(str(logo_png()))
        if not pm.isNull():
            ratio = 2.0
            scaled = pm.scaled(int(size * ratio), int(size * ratio), Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
            scaled.setDevicePixelRatio(ratio)
            return scaled
    from obsidian.ui import icons, theme
    return icons.pixmap("logo", size, color or theme.SILVER, stroke)


def shortcut_icon() -> str | None:
    """Icon file for the desktop shortcut, or None for the exe's built-in icon."""
    if CUSTOM_LOGO and logo_ico().exists():
        return str(logo_ico())
    return None
