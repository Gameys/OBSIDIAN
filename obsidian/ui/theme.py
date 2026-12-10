"""Design tokens (customisable palette), font loading and the application stylesheet.

Every colour the UI uses comes from ``configure(preset, overrides)``: a named preset plus optional
user overrides for the four main colours. Secondary shades (hover, borders, chart levels, primary
buttons, title bar) are derived, so one accent change recolours everything consistently.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

from obsidian.config import resource_path

log = logging.getLogger(__name__)

# name, BG, PANEL, PANEL_2, BORDER, TEXT, TEXT_2, ACCENT
PRESETS: dict[str, dict[str, str]] = {
    "obsidian": dict(name="Obsidian", BG="#090A0C", PANEL="#111318", PANEL_2="#171A21", BORDER="#242832",
                     TEXT="#F2F3F5", TEXT_2="#858B98", ACCENT="#8FA6C8"),
    "midnight": dict(name="Midnight", BG="#070B14", PANEL="#0E1524", PANEL_2="#142036", BORDER="#22304A",
                     TEXT="#EEF2FA", TEXT_2="#8592AD", ACCENT="#6FA8FF"),
    "graphite": dict(name="Graphite", BG="#111111", PANEL="#1A1A1A", PANEL_2="#222222", BORDER="#2F2F2F",
                     TEXT="#EDEDED", TEXT_2="#8F8F8F", ACCENT="#C9C9C9"),
    "forest": dict(name="Forest", BG="#08100D", PANEL="#0F1A15", PANEL_2="#15231C", BORDER="#22362B",
                   TEXT="#EEF5F0", TEXT_2="#84998C", ACCENT="#7FC8A0"),
    "ember": dict(name="Ember", BG="#0F0A08", PANEL="#19110E", PANEL_2="#221713", BORDER="#36251F",
                  TEXT="#F7EFEA", TEXT_2="#A08C82", ACCENT="#F0A070"),
    "rose": dict(name="Rose", BG="#0F0A0E", PANEL="#1A1118", PANEL_2="#231721", BORDER="#382535",
                 TEXT="#F7EEF4", TEXT_2="#A08A99", ACCENT="#E39AC2"),
    "frosted": dict(name="Frosted", BG="#0B1220", PANEL="#162033", PANEL_2="#1D2940", BORDER="#2E3B55",
                    TEXT="#F3F7FC", TEXT_2="#9FB0C8", ACCENT="#9CCBF0", glass="1"),
    "paper": dict(name="Paper (light)", BG="#F3F3F0", PANEL="#FFFFFF", PANEL_2="#F1F1ED", BORDER="#DCDCD6",
                  TEXT="#17181B", TEXT_2="#686C75", ACCENT="#3D6FD8"),
}
DEFAULT_PRESET = "obsidian"
EDITABLE = ("ACCENT", "BG", "PANEL", "TEXT")  # colours the user can pick directly
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def valid_hex(value: object) -> bool:
    return isinstance(value, str) and bool(_HEX.match(value))


def mix(a: str, b: str, t: float) -> str:
    """Blend colour ``a`` towards ``b`` by ``t`` (0..1)."""
    ca, cb = QColor(a), QColor(b)
    r = round(ca.red() + (cb.red() - ca.red()) * t)
    g = round(ca.green() + (cb.green() - ca.green()) * t)
    bl = round(ca.blue() + (cb.blue() - ca.blue()) * t)
    return f"#{r:02X}{g:02X}{bl:02X}"


def luminance(hex_value: str) -> float:
    c = QColor(hex_value)
    return (0.2126 * c.red() + 0.7152 * c.green() + 0.0722 * c.blue()) / 255


def compute_palette(preset: str | None = None, overrides: dict | None = None) -> dict[str, object]:
    """Full token set for a preset + user overrides (pure: doesn't touch the active theme)."""
    base = dict(PRESETS.get(preset or DEFAULT_PRESET, PRESETS[DEFAULT_PRESET]))
    ov = {k: v.upper() for k, v in (overrides or {}).items() if k in EDITABLE and valid_hex(v)}
    p: dict[str, object] = {k: v for k, v in base.items() if k not in ("name", "glass")}
    p.update(ov)
    bg, panel, text = str(p["BG"]), str(p["PANEL"]), str(p["TEXT"])
    if {"BG", "PANEL", "TEXT"} & ov.keys():  # base shades no longer match: derive them
        p["PANEL_2"] = mix(panel, text, 0.04)
        p["BORDER"] = mix(panel, text, 0.12)
        p["TEXT_2"] = mix(text, bg, 0.45)
    accent, panel_2, border, text_2 = str(p["ACCENT"]), str(p["PANEL_2"]), str(p["BORDER"]), str(p["TEXT_2"])
    dark = luminance(bg) < 0.5
    p.update(
        DARK=dark,
        PANEL_3=mix(panel_2, text, 0.04),
        BORDER_HI=mix(border, text, 0.08),
        TEXT_3=mix(text_2, bg, 0.35),
        ACCENT_HI=mix(accent, text, 0.35),
        ACCENT_DIM=mix(panel, accent, 0.35),
        ACCENT_DEEP=mix(accent, bg, 0.4),
        SILVER=mix(text, text_2, 0.3),
        SIDEBAR=mix(bg, panel, 0.35),
        PRIMARY_BG=mix(text, text_2, 0.08),
        PRIMARY_BG2=mix(text, text_2, 0.3),
        PRIMARY_FG=bg,
        SUCCESS="#7FB59A" if dark else "#2F8A5B",
        WARNING="#D2B072" if dark else "#A97A1C",
        DANGER="#D27A7A" if dark else "#C04545",
    )
    panel_3 = str(p["PANEL_3"])
    p["LEVELS"] = [panel_3, mix(panel_3, accent, 0.3), mix(panel_3, accent, 0.55),
                   mix(panel_3, accent, 0.8), str(p["ACCENT_HI"])]
    p["DANGER_BORDER"] = mix(str(p["DANGER"]), bg, 0.65)
    p["DANGER_BG"] = mix(str(p["DANGER"]), bg, 0.88)
    p["GLASS"] = bool(base.get("glass"))  # frosted: see-through window over the blurred wallpaper
    return p


def rgba(hex_value: str, alpha: float) -> str:
    """CSS rgba() for a hex colour at ``alpha`` (0..1)."""
    c = QColor(hex_value)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {max(0, min(255, round(alpha * 255)))})"


# Active tokens (module globals, read at call time by the whole UI).
BG = PANEL = PANEL_2 = PANEL_3 = BORDER = BORDER_HI = TEXT = TEXT_2 = TEXT_3 = ""
ACCENT = ACCENT_HI = ACCENT_DIM = ACCENT_DEEP = SILVER = SIDEBAR = ""
PRIMARY_BG = PRIMARY_BG2 = PRIMARY_FG = SUCCESS = WARNING = DANGER = DANGER_BORDER = DANGER_BG = ""
DARK = True
GLASS = False
LEVELS: list[str] = []
PRIORITY_COLORS: dict[int, str] = {}
ACTIVE_PRESET = DEFAULT_PRESET
ACTIVE_OVERRIDES: dict[str, str] = {}


def configure(preset: str | None = None, overrides: dict | None = None) -> None:
    """Activate a palette. Call before UI modules are imported (some read colours at import)."""
    global PRIORITY_COLORS, ACTIVE_PRESET, ACTIVE_OVERRIDES
    pal = compute_palette(preset, overrides)
    globals().update(pal)
    ACTIVE_PRESET = preset if preset in PRESETS else DEFAULT_PRESET
    ACTIVE_OVERRIDES = {k: v for k, v in (overrides or {}).items() if k in EDITABLE and valid_hex(v)}
    PRIORITY_COLORS = {0: TEXT_3, 1: ACCENT, 2: WARNING, 3: DANGER}


configure()

# ---- contribution-graph colours (independent of the app theme, applied live) ----------------
HEATMAP_STYLES: dict[str, str] = {
    "theme": "Theme accent",
    "classic": "Classic",
    "ocean": "Ocean",
    "sunset": "Sunset",
    "violet": "Violet",
    "mono": "Monochrome",
    "custom": "Custom colour",
}
# Classic: green squares, with shades tuned separately for dark and light themes (lightest → strongest).
_CLASSIC = {
    "dark": ["#0E4A2A", "#0F6E33", "#25A244", "#3DD35A"],
    "light": ["#A6E8B0", "#4CC46A", "#2E9E4F", "#1F6B37"],
}
_STYLE_BASE = {"ocean": "#3FA9F5", "sunset": "#F0883E", "violet": "#A371F7"}


def heatmap_levels(style: str | None = "theme", custom: str | None = None) -> list[str]:
    """Five graph colours (empty → most active) for a style, on the active theme's empty-square colour."""
    empty = PANEL_3
    if style == "classic":
        return [empty] + _CLASSIC["dark" if DARK else "light"]
    if style == "mono":
        base = TEXT
    elif style == "custom" and valid_hex(custom):
        base = str(custom).upper()
    elif style in _STYLE_BASE:
        base = _STYLE_BASE[style]
    else:
        return list(LEVELS)
    return [empty, mix(empty, base, 0.3), mix(empty, base, 0.55), mix(empty, base, 0.8), base]


FONT_FAMILY = "Inter"


def _svg_assets() -> tuple[str, str]:
    """Checkbox tick and combo chevron SVGs coloured for the active palette."""
    from obsidian.config import data_dir
    folder = data_dir() / "theme"
    folder.mkdir(parents=True, exist_ok=True)
    check, chevron = folder / "check.svg", folder / "chevron.svg"
    check.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="'
                     f'{PRIMARY_FG}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">'
                     '<path d="M5 12.5l4.5 4.5L19 7.5"/></svg>', encoding="utf-8")
    chevron.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="'
                       f'{TEXT_2}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">'
                       '<path d="M6 9l6 6 6-6"/></svg>', encoding="utf-8")
    return check.as_posix(), chevron.as_posix()


def title_bar(hwnd: int) -> None:
    """Colour the native Windows title bar to match the palette."""
    from obsidian.integrations.windows import apply_dark_title_bar
    c, t, b = QColor(BG), QColor(TEXT), QColor(BORDER)
    apply_dark_title_bar(hwnd, (c.red(), c.green(), c.blue()), dark=DARK,
                         text_rgb=(t.red(), t.green(), t.blue()), border_rgb=(b.red(), b.green(), b.blue()))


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
    check, chevron = _svg_assets()
    g = GLASS

    def see(hex_value: str, alpha: float) -> str:  # translucent only in the frosted theme
        return rgba(hex_value, alpha) if g else hex_value

    WIN = "transparent" if g else BG                 # the window paints the frost itself
    SIDE, CARD, CARD_LINE = see(SIDEBAR, 0.30), see(PANEL, 0.50), rgba(TEXT, 0.10) if g else BORDER
    SUB, BTN, BTN_HI, SEG = see(PANEL_2, 0.55), see(PANEL_2, 0.60), see(PANEL_3, 0.78), see(PANEL, 0.45)
    NAV_HOVER, NAV_ON, FIELD, PILL = see(PANEL, 0.50), see(PANEL_2, 0.72), see(PANEL_2, 0.70), see(PANEL, 0.55)
    glass_rules = ("QAbstractScrollArea, QAbstractScrollArea > QWidget#qt_scrollarea_viewport, QStackedWidget "
                   "{ background: transparent; }") if g else ""
    return f"""
* {{
    font-family: "{FONT_FAMILY}";
    color: {TEXT};
    outline: none;
}}
QMainWindow, #root {{ background: {WIN}; }}
QDialog {{ background: {BG}; }}
QWidget#page, QWidget#scrollBody {{ background: {WIN}; }}
{glass_rules}
QToolTip {{
    background: {PANEL_2}; color: {TEXT}; border: 1px solid {BORDER_HI};
    padding: 6px 8px; border-radius: 6px; font-size: 12px;
}}

/* ---- sidebar ---------------------------------------------------------- */
#sidebar {{ background: {SIDE}; border-right: 1px solid {CARD_LINE}; }}
#wordmark {{ font-size: 13px; font-weight: 600; letter-spacing: 4px; color: {TEXT}; }}
#wordmarkSub {{ font-size: 11px; color: {TEXT_3}; letter-spacing: 0.5px; }}
#navButton {{
    text-align: left; padding: 9px 12px; border: none; border-radius: 9px;
    font-size: 13px; font-weight: 500; color: {TEXT_2}; background: transparent;
}}
#navButton:hover {{ background: {NAV_HOVER}; color: {TEXT}; }}
#navButton:checked {{ background: {NAV_ON}; color: {TEXT}; }}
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
#card {{ background: {CARD}; border: 1px solid {CARD_LINE}; border-radius: 14px; }}
#subCard {{ background: {SUB}; border: 1px solid {CARD_LINE}; border-radius: 10px; }}
#row {{ background: transparent; border-radius: 9px; }}
#row:hover {{ background: {SUB}; }}
#divider {{ background: {BORDER}; max-height: 1px; min-height: 1px; border: none; }}
#chip {{
    background: {SUB}; border: 1px solid {CARD_LINE}; border-radius: 9px;
    padding: 2px 8px; font-size: 11px; color: {TEXT_2};
}}
#statusPill {{
    background: {PILL}; border: 1px solid {CARD_LINE}; border-radius: 13px;
    padding: 5px 12px; font-size: 12px; color: {TEXT_2};
}}

/* ---- buttons ---------------------------------------------------------- */
QPushButton {{
    background: {BTN}; border: 1px solid {CARD_LINE}; border-radius: 9px;
    padding: 8px 14px; font-size: 13px; font-weight: 500; color: {TEXT};
}}
QPushButton:hover {{ background: {BTN_HI}; border-color: {BORDER_HI}; }}
QPushButton:pressed {{ background: {PANEL}; }}
QPushButton:checked {{ background: {PANEL_3}; border: 1px solid {ACCENT}; }}
QPushButton:disabled {{ color: {TEXT_3}; background: {PANEL}; border-color: {BORDER}; }}
QPushButton#primary {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {PRIMARY_BG}, stop:1 {PRIMARY_BG2});
    color: {PRIMARY_FG}; border: 1px solid {PRIMARY_BG}; font-weight: 600;
}}
QPushButton#primary:hover {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {TEXT}, stop:1 {PRIMARY_BG}); }}
QPushButton#primary:disabled {{ background: {PANEL_2}; color: {TEXT_3}; border-color: {BORDER}; }}
QPushButton#ghost {{ background: transparent; border: 1px solid transparent; color: {TEXT_2}; }}
QPushButton#ghost:hover {{ background: {PANEL_2}; color: {TEXT}; }}
QPushButton#danger {{ background: transparent; border: 1px solid {DANGER_BORDER}; color: {DANGER}; }}
QPushButton#danger:hover {{ background: {DANGER_BG}; }}
QPushButton#segment {{
    background: transparent; border: 1px solid transparent; border-radius: 8px;
    padding: 6px 12px; color: {TEXT_2}; font-size: 12px;
}}
QPushButton#segment:hover {{ color: {TEXT}; }}
QPushButton#segment:checked {{ background: {PANEL_3}; border-color: {BORDER_HI}; color: {TEXT}; }}
#segmentBar {{ background: {SEG}; border: 1px solid {CARD_LINE}; border-radius: 10px; }}
QToolButton#iconButton {{
    background: transparent; border: none; border-radius: 7px; padding: 4px;
}}
QToolButton#iconButton:hover {{ background: {PANEL_3}; }}

/* ---- inputs ----------------------------------------------------------- */
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDateEdit, QComboBox {{
    background: {FIELD}; border: 1px solid {CARD_LINE}; border-radius: 9px;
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
QComboBox::down-arrow, QDateEdit::down-arrow {{ image: url({chevron}); width: 10px; height: 10px; }}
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
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url({check}); }}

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
QListWidget {{ background: {PANEL_2}; border: 1px solid {BORDER}; border-radius: 9px; padding: 4px; outline: none; }}
QListWidget::item {{ padding: 5px 6px; border-radius: 6px; color: {TEXT}; }}
QListWidget::item:selected {{ background: {PANEL_3}; color: {TEXT}; }}
QListWidget::indicator {{ width: 15px; height: 15px; border-radius: 4px; border: 1px solid {BORDER_HI}; background: {PANEL}; }}
QListWidget::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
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
