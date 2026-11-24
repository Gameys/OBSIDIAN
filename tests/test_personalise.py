"""Personalisation: colours, display name, logo."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage

from obsidian.core.validation import ValidationError
from obsidian.ui import branding, theme


@pytest.fixture(autouse=True)
def restore_theme_and_branding():
    yield
    theme.configure()
    branding.NAME, branding.CUSTOM_LOGO = "OBSIDIAN", False


def test_presets_and_overrides_compute_full_palettes():
    for key in theme.PRESETS:
        pal = theme.compute_palette(key)
        for token in ("BG", "PANEL", "TEXT", "ACCENT", "PANEL_3", "BORDER_HI", "PRIMARY_BG", "PRIMARY_FG"):
            assert theme.valid_hex(pal[token]), (key, token)
        assert len(pal["LEVELS"]) == 5
    assert theme.compute_palette("paper")["DARK"] is False and theme.compute_palette("obsidian")["DARK"] is True
    pal = theme.compute_palette("obsidian", {"ACCENT": "#FF0000", "BG": "#FFFFFF", "bogus": "#000000",
                                             "TEXT": "not-a-colour"})
    assert pal["ACCENT"] == "#FF0000" and pal["BG"] == "#FFFFFF" and pal["DARK"] is False
    assert pal["TEXT"] == theme.PRESETS["obsidian"]["TEXT"]  # invalid override ignored
    assert pal["LEVELS"][4] == pal["ACCENT_HI"]
    assert theme.compute_palette("does-not-exist")["BG"] == theme.PRESETS["obsidian"]["BG"]


def test_configure_changes_active_tokens_and_stylesheet():
    theme.configure("forest", {"ACCENT": "#123456"})
    assert theme.ACCENT == "#123456" and theme.BG == theme.PRESETS["forest"]["BG"]
    qss = theme.stylesheet()
    assert "#123456" in qss and theme.PRESETS["forest"]["BG"] in qss
    assert "#0C0D10" not in qss and "#0B0D11" not in qss  # no leftover fixed colours
    theme.configure()
    assert theme.ACCENT == theme.PRESETS["obsidian"]["ACCENT"]


def test_name_validation():
    assert branding.validate_name("  My   Dashboard ") == "My Dashboard"
    for bad in ("", "   ", "a" * 25, "bad/name", 'quote"s', "x:y", None):
        with pytest.raises(ValidationError):
            branding.validate_name(bad)


def test_logo_import_saves_png_and_ico(tmp_path, qapp):
    src = QImage(400, 200, QImage.Format.Format_ARGB32)
    src.fill(QColor("#E39AC2"))
    path = tmp_path / "logo.png"
    src.save(str(path))
    img = branding.load_logo_image(path)
    assert img.width() == 256 and img.height() == 256
    assert img.pixelColor(128, 128) == QColor("#E39AC2")
    assert img.pixelColor(128, 5).alpha() == 0  # letterboxed into a transparent square
    branding.save_logo(img)
    assert branding.logo_png().exists() and branding.logo_ico().exists()
    (tmp_path / "notimage.png").write_text("hello")
    with pytest.raises(ValidationError):
        branding.load_logo_image(tmp_path / "notimage.png")
    branding.remove_logo()
    assert not branding.logo_png().exists()


def test_personalise_card_applies_everything(qapp, ctx, tmp_path, monkeypatch):
    from obsidian.ui.personalise import PersonaliseCard
    restarted, toasts, shortcuts = [], [], []
    monkeypatch.setattr("obsidian.ui.personalise.windows.shortcut_path",
                        lambda name=None: tmp_path / f"{name or branding.NAME}.lnk")
    monkeypatch.setattr("obsidian.ui.personalise.windows.create_desktop_shortcut",
                        lambda *a, **k: shortcuts.append((branding.NAME, branding.shortcut_icon())))
    (tmp_path / "OBSIDIAN.lnk").write_text("existing shortcut")
    card = PersonaliseCard(ctx, lambda t, k="info": toasts.append((t, k)), lambda: restarted.append(True))
    assert not card.apply_btn.isEnabled()

    card.swatches["ember"].click()
    card._pick_color("ACCENT", "#22CC88")
    card.name_edit.setText("Nova")
    img = QImage(64, 64, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.red)
    logo = tmp_path / "nova.png"
    img.save(str(logo))
    assert card.set_logo_file(str(logo))
    assert card.apply_btn.isEnabled() and card.preview.name == "Nova"
    assert card.preview.pal["ACCENT"] == "#22CC88"

    assert card.apply()
    st = ctx.settings
    assert st.get("theme_preset") == "ember" and st.get("theme_overrides") == {"ACCENT": "#22CC88"}
    assert st.get("app_name") == "Nova" and st.get("custom_logo") is True
    assert branding.logo_png().exists()
    assert restarted == [True]
    assert shortcuts and shortcuts[0][0] == "Nova"          # shortcut recreated under the new name
    assert not (tmp_path / "OBSIDIAN.lnk").exists()         # old-name shortcut removed

    # after "restart": configure from settings
    theme.configure(st.get("theme_preset"), st.get("theme_overrides"))
    branding.configure(st)
    assert theme.ACCENT == "#22CC88" and branding.NAME == "Nova" and branding.CUSTOM_LOGO
    assert not branding.app_icon().isNull()


def test_invalid_name_is_not_applied(qapp, ctx):
    from obsidian.ui.personalise import PersonaliseCard
    toasts, restarted = [], []
    card = PersonaliseCard(ctx, lambda t, k="info": toasts.append(t), lambda: restarted.append(1))
    card.name_edit.setText("bad/name")
    assert not card.apply() and toasts and not restarted
    assert ctx.settings.get("app_name") == "OBSIDIAN"


def test_window_uses_display_name(window_factory):
    win = window_factory(name="Nova")
    assert win.windowTitle() == "Nova"
    assert win.tray is None or win.tray.toolTip().startswith("Nova")


@pytest.fixture
def window_factory(qapp, ctx, monkeypatch):
    import obsidian.ui.onboarding as onboarding
    monkeypatch.setattr(onboarding, "create_desktop_shortcut", lambda: None)
    made = []

    def make(name):
        ctx.settings.set("app_name", name)
        branding.configure(ctx.settings)
        from obsidian.ui.hub import Hub
        from obsidian.ui.main_window import MainWindow
        win = MainWindow(ctx, Hub(ctx))
        made.append(win)
        return win
    yield make
    from PySide6.QtCore import QCoreApplication, QEvent
    for w in made:
        w._quitting = True
        if w.tray:
            w.tray.hide()
        w.widget.deleteLater()
        w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
