"""Privacy: optionally mask email addresses everywhere they're shown (screenshots, screen sharing)."""
from __future__ import annotations

import re

EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@([A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,})")
HIDE = False  # active setting; the main window keeps it in sync with "hide_emails"


def configure(settings) -> None:
    global HIDE
    HIDE = bool(settings.get("hide_emails"))


def mask(text: str | None) -> str:
    """``eric@gmail.com`` -> ``••••••@gmail.com`` when hiding is on; otherwise unchanged."""
    if not text or not HIDE:
        return text or ""
    return EMAIL.sub(lambda m: "••••••@" + m.group(1), text)
