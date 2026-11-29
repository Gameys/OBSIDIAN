"""Hide email addresses."""
from datetime import timedelta

import pytest

from obsidian.core.models import CalendarEvent, CalendarInfo
from obsidian.core.timeutil import now_utc
from obsidian.storage.repositories import CalendarRepository
from obsidian.ui import privacy
from tests.test_ui import window  # noqa: F401  (fixture)

EMAIL = "eric28548@gmail.com"


@pytest.fixture(autouse=True)
def reset():
    yield
    privacy.HIDE = False


def test_mask():
    privacy.HIDE = False
    assert privacy.mask(f"Today · {EMAIL}") == f"Today · {EMAIL}"
    privacy.HIDE = True
    assert privacy.mask(f"Today · {EMAIL}") == "Today · ••••••@gmail.com"
    assert privacy.mask("a.b+c@sub.example.co.uk and x@y.io") == "••••••@sub.example.co.uk and ••••••@y.io"
    assert privacy.mask("no email here, just @mentions") == "no email here, just @mentions"
    assert privacy.mask(None) == ""


def test_toggle_masks_everywhere_live(window, ctx, qapp):
    ctx.settings.set("onboarded", True)
    window._onboarding_done()
    repo = CalendarRepository(ctx.db)
    repo.upsert_calendars("google", [CalendarInfo("google", EMAIL, EMAIL, "#4285F4", True, EMAIL)])
    start = now_utc() + timedelta(hours=1)
    repo.replace_events("google", EMAIL, "2000-01-01T00:00:00Z", "2100-01-01T00:00:00Z",
                        [CalendarEvent("google", EMAIL, "e1", "School math", start, start + timedelta(minutes=40))])
    window.hub.calendar_changed.emit()

    def visible_text():
        from PySide6.QtWidgets import QLabel
        texts = []
        for key in ("dashboard", "calendar"):
            window.navigate(key)
            qapp.processEvents()
            texts += [w.text() for w in window.page_widgets[key].findChildren(QLabel) if w.isVisible()]
        return " ".join(texts)

    assert EMAIL in visible_text()
    window.navigate("settings")
    page = window.page_widgets["settings"]
    page.toggles["hide_emails"].click()
    assert ctx.settings.get("hide_emails") is True and privacy.HIDE
    text = visible_text()
    assert EMAIL not in text and "••••••@gmail.com" in text
    page.toggles["hide_emails"].click()  # off again: shown normally
    assert EMAIL in visible_text()
