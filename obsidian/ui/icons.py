"""Minimal line icons (24×24, 1.75 stroke) rendered from inline SVG at any colour and DPI."""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from obsidian.ui import theme

PATHS: dict[str, str] = {
    "dashboard": '<rect x="3.5" y="3.5" width="7" height="8" rx="1.8"/><rect x="13.5" y="3.5" width="7" height="5" rx="1.8"/>'
                 '<rect x="13.5" y="11.5" width="7" height="9" rx="1.8"/><rect x="3.5" y="14.5" width="7" height="6" rx="1.8"/>',
    "calendar": '<rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/><path d="M3.5 10h17M8 3v4M16 3v4"/>',
    "tasks": '<rect x="3.5" y="3.5" width="17" height="17" rx="3"/><path d="M8 12.2l2.8 2.8L16.2 9.4"/>',
    "goals": '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4.8"/><circle cx="12" cy="12" r="1.2"/>',
    "focus": '<circle cx="12" cy="13.2" r="7.6"/><path d="M12 9.4v3.8l2.4 1.6M9.6 2.8h4.8M19 6.4l1.4-1.4"/>',
    "analytics": '<path d="M4 20.5h16.5M6.5 17V12M11 17V6.5M15.5 17v-7.5M20 17V9"/>',
    "settings": '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2.2"/><circle cx="9" cy="17" r="2.2"/>',
    "thumbtack": '<path d="M9 3.8h6M10 3.8v5.6l-3 3.4v1.4h10v-1.4l-3-3.4V3.8M12 14.2v6"/>',
    "moon": '<path d="M19.5 14.2A8 8 0 0 1 9.8 4.5a8 8 0 1 0 9.7 9.7z"/>',
    "notes": '<path d="M6.5 3.5h7.8l4.2 4.2v10.8a2 2 0 0 1-2 2h-10a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2z"/>'
             '<path d="M14 3.8V8h4.2M8 12h7M8 15.8h4.6"/>',
    "plus": '<path d="M12 5.5v13M5.5 12h13"/>',
    "trash": '<path d="M4.5 6.8h15M9.5 6.8V4.6h5v2.2M6.6 6.8l.9 12.6c.1.7.6 1.1 1.3 1.1h6.4c.7 0 1.2-.4 1.3-1.1l.9-12.6M10.2 10.8v5.8M13.8 10.8v5.8"/>',
    "edit": '<path d="M15.6 4.6l3.8 3.8L8.6 19.2l-4.6.8.8-4.6L15.6 4.6z"/>',
    "play": '<path d="M7.5 5.2v13.6c0 .6.7 1 1.2.6l10-6.8c.5-.3.5-1 0-1.3l-10-6.8c-.5-.3-1.2 0-1.2.7z" fill="{c}"/>',
    "pause": '<rect x="6.5" y="5" width="3.6" height="14" rx="1" fill="{c}"/><rect x="13.9" y="5" width="3.6" height="14" rx="1" fill="{c}"/>',
    "reset": '<path d="M4.5 12a7.5 7.5 0 1 0 2.2-5.3L4.5 9"/><path d="M4.5 4.5V9H9"/>',
    "skip": '<path d="M6 5.5l9 6.5-9 6.5z" fill="{c}"/><path d="M18.5 5.5v13"/>',
    "next": '<path d="M5.5 5.5l9 6.5-9 6.5z" fill="{c}"/><path d="M18 5.5v13"/>',
    "prev": '<path d="M18.5 5.5l-9 6.5 9 6.5z" fill="{c}"/><path d="M6 5.5v13"/>',
    "music": '<path d="M9 17.5V6.2l10.5-2.2v11.2"/><circle cx="6.6" cy="17.6" r="2.4"/><circle cx="17.1" cy="15.4" r="2.4"/>',
    "refresh": '<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3L19.5 9"/><path d="M19.5 4.5V9H15"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "star": '<path d="M12 3.8l2.5 5.2 5.6.8-4.1 3.9 1 5.6L12 16.6l-5 2.7 1-5.6-4.1-3.9 5.6-.8z"/>',
    "star-fill": '<path d="M12 3.8l2.5 5.2 5.6.8-4.1 3.9 1 5.6L12 16.6l-5 2.7 1-5.6-4.1-3.9 5.6-.8z" fill="{c}"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "flame": '<path d="M12 3c.6 3.2 5.5 5.6 5.5 10.6A5.5 5.5 0 0 1 6.5 13.6c0-2.4 1.4-4 2.4-5.4.2 1.7 1 2.8 2.2 3.2C11 8.4 11.2 5.6 12 3z"/>',
    "pin": '<path d="M12 21s6.5-5.6 6.5-11.2a6.5 6.5 0 0 0-13 0C5.5 15.4 12 21 12 21z"/><circle cx="12" cy="9.8" r="2.3"/>',
    "close": '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
    "link": '<path d="M10 14l4-4M8.5 11.5l-2 2a3.5 3.5 0 0 0 5 5l2-2M15.5 12.5l2-2a3.5 3.5 0 0 0-5-5l-2 2"/>',
    "cloud": '<path d="M7 18.5h10a4 4 0 0 0 .6-8 5.5 5.5 0 0 0-10.6 1.4A3.3 3.3 0 0 0 7 18.5z"/>',
    "folder": '<path d="M3.5 7.5v10c0 1.1.9 2 2 2h13c1.1 0 2-.9 2-2v-8c0-1.1-.9-2-2-2h-6.5l-2-2.5H5.5c-1.1 0-2 .9-2 2z"/>',
    "upload": '<path d="M12 15.5V4.5M7.5 9L12 4.5 16.5 9M4.5 15v3c0 1.1.9 2 2 2h11c1.1 0 2-.9 2-2v-3"/>',
    "arrow-right": '<path d="M5 12h14M13.5 6.5L19 12l-5.5 5.5"/>',
    "list": '<path d="M9 6.5h11M9 12h11M9 17.5h11M4.5 6.5h.01M4.5 12h.01M4.5 17.5h.01"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/>',
    "lock": '<rect x="5" y="10.5" width="14" height="10" rx="2.2"/><path d="M8.2 10.5V7.8a3.8 3.8 0 0 1 7.6 0v2.7"/>',
    "palette":'<path d="M12 3.5a8.5 8.5 0 1 0 0 17c1.2 0 1.8-.8 1.8-1.7 0-1.3-1-1.6-1-2.6 0-.9.7-1.5 1.6-1.5h2.1'
               'a4 4 0 0 0 4-4C20.5 6.6 16.7 3.5 12 3.5z"/><circle cx="7.8" cy="11.2" r="1"/>'
               '<circle cx="10.6" cy="7.6" r="1"/><circle cx="15.1" cy="7.9" r="1"/>',
    "logo":'<path d="M12 2.2l7.6 6.6-3.3 13H7.7l-3.3-13z"/><path d="M12 2.2l-2.6 7.2 2.6 12.4 2.6-12.4zM4.4 8.8h15.2"/>',
}

_TEMPLATE = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{c}" '
             'stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')


def svg(name: str, color: str, stroke: float = 1.75) -> bytes:
    body = PATHS[name].replace("{c}", color)
    return _TEMPLATE.format(c=color, w=stroke, body=body).encode()


@lru_cache(maxsize=512)
def pixmap(name: str, size: int = 18, color: str = theme.TEXT_2, stroke: float = 1.75) -> QPixmap:
    ratio = QGuiApplication.primaryScreen().devicePixelRatio() if QGuiApplication.primaryScreen() else 1.0
    ratio = max(ratio, 2.0)  # always render crisp
    pm = QPixmap(int(size * ratio), int(size * ratio))
    pm.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(QByteArray(svg(name, color, stroke)))
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(p, QRectF(0, 0, pm.width(), pm.height()))
    p.end()
    pm.setDevicePixelRatio(ratio)
    return pm


def icon(name: str, color: str = theme.TEXT_2, active: str | None = None, size: int = 18) -> QIcon:
    ic = QIcon()
    ic.addPixmap(pixmap(name, size, color), QIcon.Mode.Normal, QIcon.State.Off)
    if active:
        ic.addPixmap(pixmap(name, size, active), QIcon.Mode.Active, QIcon.State.Off)
        ic.addPixmap(pixmap(name, size, active), QIcon.Mode.Normal, QIcon.State.On)
        ic.addPixmap(pixmap(name, size, active), QIcon.Mode.Active, QIcon.State.On)
    ic.addPixmap(pixmap(name, size, theme.TEXT_3), QIcon.Mode.Disabled, QIcon.State.Off)
    return ic
