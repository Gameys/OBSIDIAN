"""OBSIDIAN BLACK design tokens, font loading and the application stylesheet."""
from __future__ import annotations

import logging

from PySide6.QtGui import QColor, QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

from obsidian.config import resource_path

log = logging.getLogger(__name__)

BG = "#090A0C"
PANEL = "#111318"
PANEL_2 = "#171A21"
PANEL_3 = "#1D212A"
BORDER = "#242832"
BORDER_HI = "#323846"
TEXT = "#F2F3F5"
TEXT_2 = "#858B98"
TEXT_3 = "#5C6270"
ACCENT = "#8FA6C8"       # subtle steel blue
ACCENT_HI = "#B3C4DE"
ACCENT_DIM = "#3A4A63"
SILVER = "#C9CED8"
SUCCESS = "#7FB59A"
WARNING = "#D2B072"
DANGER = "#D27A7A"

PRIORITY_COLORS = {0: TEXT_3, 1: ACCENT, 2: WARNING, 3: DANGER}

FONT_FAMILY = "Inter"


def qcolor(hex_value: str, alpha: int = 255) -> QColor:
    c = QColor(hex_value)
    c.setAlpha(alpha)
    return c


def load_fonts() -> str:
    """Register the bundled Inter font files. Falls back to Segoe UI if they are missing."""
    global FONT_FAMILY
    families: set[str] = set()
    for f in sorted(resource_path("assets", "fonts").glob("*.ttf")):
        fid = QFontDatabase.addApplicationFont(str(f))
        if fid >= 0:
            families.update(QFontDatabase.applicationFontFamilies(fid))
    if "Inter" in families:
        FONT_FAMILY = "Inter"
    else:
        log.warning("Inter font not available; using Segoe UI")
        FONT_FAMILY = "Segoe UI"
    return FONT_FAMILY


def font(px: int, weight: QFont.Weight = QFont.Weight.Normal, spacing: float = 0.0) -> QFont:
    f = QFont(FONT_FAMILY)
    f.setPixelSize(px)
    f.setWeight(weight)
    if spacing:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return f


def stylesheet() -> str:
    return f"""
* {{
    font-family: "{FONT_FAMILY}";
    color: {TEXT};
    outline: none;
}}
QMainWindow, QDialog, #root {{ background: {BG}; }}
QWidget#page, QWidget#scrollBody {{ background: {BG}; }}
QToolTip {{
    background: {PANEL_2}; color: {TEXT}; border: 1px solid {BORDER_HI};
    padding: 6px 8px; border-radius: 6px; font-size: 12px;
}}

/* ---- sidebar ---------------------------------------------------------- */
#sidebar {{ background: #0C0D10; border-right: 1px solid {BORDER}; }}
#wordmark {{ font-size: 13px; font-weight: 600; letter-spacing: 4px; color: {TEXT}; }}
#wordmarkSub {{ font-size: 11px; color: {TEXT_3}; letter-spacing: 0.5px; }}
#navButton {{
    text-align: left; padding: 9px 12px; border: none; border-radius: 9px;
    font-size: 13px; font-weight: 500; color: {TEXT_2}; background: transparent;
}}
#navButton:hover {{ background: {PANEL}; color: {TEXT}; }}
#navButton:checked {{ background: {PANEL_2}; color: {TEXT}; }}
#sidebarFooter {{ color: {TEXT_3}; font-size: 11px; }}

/* ---- typography ------------------------------------------------------- */
#pageTitle {{ font-size: 24px; font-weight: 600; letter-spacing: -0.3px; }}
#pageSubtitle {{ font-size: 13px; color: {TEXT_2}; }}
#cardTitle {{ font-size: 11px; font-weight: 600; color: {TEXT_2}; letter-spacing: 1.2px; }}
#muted {{ color: {TEXT_2}; font-size: 12px; }}
#faint {{ color: {TEXT_3}; font-size: 12px; }}
#body {{ font-size: 13px; color: {TEXT}; }}
#statValue {{ font-size: 26px; font-weight: 600; letter-spacing: -0.4px; }}
#statCaption {{ font-size: 12px; color: {TEXT_2}; }}
#sectionLabel {{ font-size: 14px; font-weight: 600; }}
#dayHeader {{ font-size: 12px; font-weight: 600; color: {TEXT_2}; letter-spacing: 0.6px; }}
#errorText {{ color: {DANGER}; font-size: 12px; }}
#successText {{ color: {SUCCESS}; font-size: 12px; }}

/* ---- surfaces --------------------------------------------------------- */
#card {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 14px; }}
#subCard {{ background: {PANEL_2}; border: 1px solid {BORDER}; border-radius: 10px; }}
#row {{ background: transparent; border-radius: 9px; }}
#row:hover {{ background: {PANEL_2}; }}
#divider {{ background: {BORDER}; max-height: 1px; min-height: 1px; border: none; }}
#chip {{
    background: {PANEL_2}; border: 1px solid {BORDER}; border-radius: 9px;
    padding: 2px 8px; font-size: 11px; color: {TEXT_2};
}}
#statusPill {{
    background: {PANEL}; border: 1px solid {BORDER}; border-radius: 13px;
    padding: 5px 12px; font-size: 12px; color: {TEXT_2};
}}

/* ---- buttons ---------------------------------------------------------- */
QPushButton {{
    background: {PANEL_2}; border: 1px solid {BORDER}; border-radius: 9px;
    padding: 8px 14px; font-size: 13px; font-weight: 500; color: {TEXT};
}}
QPushButton:hover {{ background: {PANEL_3}; border-color: {BORDER_HI}; }}
QPushButton:pressed {{ background: {PANEL}; }}
QPushButton:disabled {{ color: {TEXT_3}; background: {PANEL}; border-color: {BORDER}; }}
QPushButton#primary {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #DDE3EC, stop:1 #B9C3D2);
    color: #0B0D11; border: 1px solid #E8ECF2; font-weight: 600;
}}
QPushButton#primary:hover {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #EEF1F6, stop:1 #C9D2DE); }}
QPushButton#primary:disabled {{ background: {PANEL_2}; color: {TEXT_3}; border-color: {BORDER}; }}
QPushButton#ghost {{ background: transparent; border: 1px solid transparent; color: {TEXT_2}; }}
QPushButton#ghost:hover {{ background: {PANEL_2}; color: {TEXT}; }}
QPushButton#danger {{ background: transparent; border: 1px solid #4A2C30; color: {DANGER}; }}
QPushButton#danger:hover {{ background: #24171A; }}
QPushButton#segment {{
    background: transparent; border: 1px solid transparent; border-radius: 8px;
    padding: 6px 12px; color: {TEXT_2}; font-size: 12px;
}}
QPushButton#segment:hover {{ color: {TEXT}; }}
QPushButton#segment:checked {{ background: {PANEL_3}; border-color: {BORDER_HI}; color: {TEXT}; }}
#segmentBar {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 10px; }}
QToolButton#iconButton {{
    background: transparent; border: none; border-radius: 7px; padding: 4px;
}}
QToolButton#iconButton:hover {{ background: {PANEL_3}; }}

/* ---- inputs ----------------------------------------------------------- */
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDateEdit, QComboBox {{
    background: {PANEL_2}; border: 1px solid {BORDER}; border-radius: 9px;
    padding: 7px 10px; font-size: 13px; color: {TEXT};
    selection-background-color: {ACCENT_DIM}; selection-color: {TEXT};
}}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDateEdit:focus, QComboBox:focus {{
    border: 1px solid {ACCENT};
}}
QLineEdit:disabled, QSpinBox:disabled, QDateEdit:disabled {{ color: {TEXT_3}; }}
QLineEdit#inlineEdit {{ background: transparent; border: 1px solid transparent; padding: 4px 6px; }}
QLineEdit#inlineEdit:hover {{ border-color: {BORDER}; }}
QLineEdit#inlineEdit:focus {{ background: {PANEL_2}; border-color: {ACCENT}; }}
QSpinBox::up-button, QSpinBox::down-button, QDateEdit::up-button, QDateEdit::down-button {{
    width: 0px; border: none;
}}
QComboBox::drop-down, QDateEdit::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow, QDateEdit::down-arrow {{ image: url({resource_path('assets', 'chevron.svg').as_posix()}); width: 10px; height: 10px; }}
QComboBox QAbstractItemView {{
    background: {PANEL_2}; border: 1px solid {BORDER_HI}; border-radius: 8px; padding: 4px;
    selection-background-color: {PANEL_3}; outline: none;
}}
QCalendarWidget QWidget {{ alternate-background-color: {PANEL_2}; }}
QCalendarWidget QAbstractItemView:enabled {{
    background: {PANEL}; color: {TEXT}; selection-background-color: {ACCENT_DIM}; selection-color: {TEXT};
}}
QCalendarWidget QAbstractItemView:disabled {{ color: {TEXT_3}; }}
QCalendarWidget QToolButton {{ background: transparent; color: {TEXT}; padding: 4px; border-radius: 6px; }}
QCalendarWidget QToolButton:hover {{ background: {PANEL_3}; }}
QCalendarWidget #qt_calendar_navigationbar {{ background: {PANEL_2}; }}
QCheckBox {{ font-size: 13px; spacing: 8px; }}
QCheckBox::indicator {{
    width: 16px; height: 16px; border-radius: 5px; border: 1px solid {BORDER_HI}; background: {PANEL_2};
}}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url({resource_path('assets', 'check.svg').as_posix()}); }}

/* ---- scrolling -------------------------------------------------------- */
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 3px; min-height: 30px; margin: 0 2px; }}
QScrollBar::handle:vertical:hover {{ background: {BORDER_HI}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollBar:horizontal {{ height: 0; }}

/* ---- progress --------------------------------------------------------- */
QProgressBar {{ background: {PANEL_3}; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; }}
QProgressBar::chunk {{
    border-radius: 3px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT_DIM}, stop:1 {ACCENT_HI});
}}

/* ---- menus / dialogs -------------------------------------------------- */
QMenu {{ background: {PANEL_2}; border: 1px solid {BORDER_HI}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 18px 7px 12px; border-radius: 6px; font-size: 13px; }}
QMenu::item:selected {{ background: {PANEL_3}; }}
QMenu::item:disabled {{ color: {TEXT_3}; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 5px 6px; }}
QMenu::indicator {{ width: 14px; height: 14px; }}
QMessageBox {{ background: {PANEL}; }}
QMessageBox QLabel {{ font-size: 13px; }}

#toast {{
    background: {PANEL_2}; border: 1px solid {BORDER_HI}; border-radius: 10px;
}}
#toastText {{ font-size: 13px; }}
"""


def apply(app: QApplication) -> None:
    family = load_fonts()
    base = QFont(family)
    base.setPixelSize(13)
    base.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    app.setFont(base)
    app.setStyle("Fusion")
    app.setStyleSheet(stylesheet())
