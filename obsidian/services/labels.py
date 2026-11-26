"""Focus labels: name what you focused on, each with a colour."""
from __future__ import annotations

import re

from obsidian.core.models import FocusLabel
from obsidian.core.observable import Observable
from obsidian.core.validation import ValidationError, clean_title
from obsidian.services.settings import SettingsService
from obsidian.storage.repositories import LabelRepository

MAX_LABELS = 40
MAX_NAME = 40
PALETTE = ["#8FA6C8", "#7FB59A", "#E39AC2", "#F0A070", "#A371F7", "#3FA9F5", "#D2B072", "#D27A7A",
           "#5CC8C8", "#C9C9C9"]
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def clean_color(value: object) -> str:
    if not isinstance(value, str) or not _HEX.match(value):
        raise ValidationError("Pick a valid colour.")
    return value.upper()


class LabelService:
    def __init__(self, repo: LabelRepository, settings: SettingsService) -> None:
        self.repo = repo
        self.settings = settings
        self.changed = Observable()

    def all(self) -> list[FocusLabel]:
        return self.repo.all()

    def get(self, label_id: int | None) -> FocusLabel | None:
        return self.repo.get(label_id) if label_id else None

    def _name(self, name: object, exclude_id: int | None = None) -> str:
        text = clean_title(name, "Label name")
        if len(text) > MAX_NAME:
            raise ValidationError(f"Label names can be at most {MAX_NAME} characters.")
        other = self.repo.find(text)
        if other and other.id != exclude_id:
            raise ValidationError(f"You already have a label called “{other.name}”.")
        return text

    def next_color(self) -> str:
        used = {lbl.color.upper() for lbl in self.repo.all()}
        return next((c for c in PALETTE if c not in used), PALETTE[len(used) % len(PALETTE)])

    def create(self, name: str, color: str | None = None) -> FocusLabel:
        if len(self.repo.all()) >= MAX_LABELS:
            raise ValidationError(f"You can have at most {MAX_LABELS} labels.")
        label = self.repo.add(self._name(name), clean_color(color or self.next_color()))
        self.changed.emit()
        return label

    def update(self, label_id: int, name: str | None = None, color: str | None = None) -> FocusLabel:
        current = self.repo.get(label_id)
        if current is None:
            raise ValidationError("That label no longer exists.")
        new_name = self._name(name, label_id) if name is not None else current.name
        new_color = clean_color(color) if color is not None else current.color
        self.repo.update(label_id, new_name, new_color)
        self.changed.emit()
        return self.repo.get(label_id)  # type: ignore[return-value]

    def delete(self, label_id: int) -> None:
        self.repo.delete(label_id)
        if self.settings.get("focus_label_id") == label_id:
            self.settings.set("focus_label_id", None)
        self.changed.emit()

    # ---- the label the next focus session is logged under ----------------------
    @property
    def current_id(self) -> int | None:
        value = self.settings.get("focus_label_id")
        return value if isinstance(value, int) and self.repo.get(value) else None

    @property
    def current(self) -> FocusLabel | None:
        return self.get(self.current_id)

    def select(self, label_id: int | None) -> None:
        if label_id is not None and self.repo.get(label_id) is None:
            raise ValidationError("That label no longer exists.")
        self.settings.set("focus_label_id", label_id)
