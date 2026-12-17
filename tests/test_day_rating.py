"""Rate the day 0-10: storage, averages and the dashboard card."""
from __future__ import annotations

from datetime import timedelta

import pytest

from obsidian.core.timeutil import local_today
from obsidian.core.validation import ValidationError
from tests.test_ui import window  # noqa: F401  (fixture)


def test_zero_is_a_score_and_average_skips_unrated_days(ctx):
    r, today = ctx.ratings, local_today()
    assert r.get(today) is None and r.average(today) is None
    r.rate(today, 0)
    assert r.get(today) == 0
    r.rate(today, 8)                                   # replaces
    r.rate(today - timedelta(days=2), 5)
    r.rate(today - timedelta(days=7), 1)               # outside the 7 days
    assert r.average(today) == 6.5
    r.rate(today, None)
    assert r.get(today) is None
    for bad in (-1, 11, "x"):
        with pytest.raises(ValidationError):
            r.rate(today, bad)
    with pytest.raises(ValidationError):
        r.rate(today + timedelta(days=1), 5)


def test_dashboard_card_rates_today_and_yesterday(window, ctx, qapp):
    ctx.settings.set("onboarded", True)
    window._onboarding_done()
    card, today = window.page_widgets["dashboard"].rating_card, local_today()
    assert len(card.buttons) == 11 and card.verdict.text() == "Not rated yet"
    card.buttons[0].click()
    assert ctx.ratings.get(today) == 0 and card.buttons[0].isChecked() and "0/10" in card.verdict.text()
    card.buttons[7].click()
    assert ctx.ratings.get(today) == 7 and [b.isChecked() for b in card.buttons].count(True) == 1
    card.days.select("yesterday")
    assert card.verdict.text() == "Not rated yet" and not card.buttons[7].isChecked()
    card.buttons[4].click()
    assert ctx.ratings.get(today - timedelta(days=1)) == 4 and ctx.ratings.get(today) == 7
    assert card.history.text() == "7-day average 5.5"
    window.hub.day_changed.emit()                      # midnight: back to the new today
    assert card.days.current == "today"
    card.refresh()
    card.buttons[7].click()                            # same number again clears it
    assert ctx.ratings.get(today) is None and not any(b.isChecked() for b in card.buttons)


@pytest.mark.parametrize("mode", ["wide", "medium", "compact"])
def test_card_is_shown_in_every_layout(window, ctx, qapp, mode):
    ctx.settings.set("onboarded", True)
    window._onboarding_done()
    window.apply_layout_mode(mode, force=True)
    assert window.page_widgets["dashboard"].rating_card.isVisible()
