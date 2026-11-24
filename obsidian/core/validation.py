"""Input validation shared by services and UI."""
from __future__ import annotations

import re
from datetime import date

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class ValidationError(ValueError):
    """Raised when user input is rejected. The message is safe to show to the user."""


def clean_text(value: object, *, field: str, max_len: int, required: bool = True) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text.")
    text = _CONTROL.sub("", value).strip()
    if required and not text:
        raise ValidationError(f"{field} cannot be empty.")
    if len(text) > max_len:
        raise ValidationError(f"{field} must be at most {max_len} characters.")
    return text


def clean_title(value: object, field: str = "Title") -> str:
    # Titles are single-line.
    text = clean_text(value, field=field, max_len=200)
    return " ".join(text.split())


def clean_notes(value: object) -> str:
    return clean_text(value, field="Notes", max_len=5000, required=False)


def clean_int(value: object, *, field: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool):
        raise ValidationError(f"{field} must be a whole number.")
    try:
        number = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise ValidationError(f"{field} must be a whole number.") from None
    if not minimum <= number <= maximum:
        raise ValidationError(f"{field} must be between {minimum} and {maximum}.")
    return number


def clean_date(value: object, field: str = "Date") -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            pass
    raise ValidationError(f"{field} must be a valid date (YYYY-MM-DD).")


_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def clean_email(value: object, field: str = "Apple ID") -> str:
    text = clean_text(value, field=field, max_len=254)
    if not _EMAIL.match(text):
        raise ValidationError(f"{field} must be a valid email address.")
    return text
