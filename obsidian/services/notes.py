"""Notes: free-form text, pinned or most recently edited first, with search."""
from __future__ import annotations

import re

from obsidian.core.models import Note
from obsidian.core.observable import Observable
from obsidian.core.validation import ValidationError, clean_int
from obsidian.storage.repositories import NoteRepository

MAX_TITLE = 200
MAX_STARS = 5
MAX_BODY = 500_000  # characters in one note
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
ColorSpans = list[tuple[int, int, str]]


def clean_colors(colors: ColorSpans, body: str) -> ColorSpans:
    """Valid, in-range, non-overlapping spans in order; neighbours of the same colour are joined."""
    size = len(body.encode("utf-16-le", "surrogatepass")) // 2
    out: ColorSpans = []
    end = 0
    for start, length, color in sorted(colors):
        if not _HEX.match(color):
            continue
        stop = min(start + length, size)
        start = max(start, end)
        if stop <= start:
            continue
        color = color.upper()
        if out and out[-1][2] == color and out[-1][0] + out[-1][1] == start:
            out[-1] = (out[-1][0], stop - out[-1][0], color)
        else:
            out.append((start, stop - start, color))
        end = stop
    return out


class NoteService:
    def __init__(self, repo: NoteRepository) -> None:
        self.repo = repo
        self.changed = Observable()

    def get(self, note_id: int | None) -> Note | None:
        return self.repo.get(note_id) if note_id else None

    def search(self, text: str = "") -> list[Note]:
        """Notes containing every word of ``text`` (any case) in their title or body."""
        words = text.casefold().split()
        notes = self.repo.all()
        if not words:
            return notes
        return [n for n in notes if all(w in f"{n.title}\n{n.body}".casefold() for w in words)]

    @staticmethod
    def _clean(title: str, body: str) -> tuple[str, str]:
        # The text is saved exactly as written: trailing spaces and blank lines matter mid-typing.
        title = " ".join(title.splitlines()).replace("\x00", "")
        body = body.replace("\x00", "")
        if len(title) > MAX_TITLE:
            raise ValidationError(f"Note titles can be at most {MAX_TITLE} characters.")
        if len(body) > MAX_BODY:
            raise ValidationError(f"A note can be at most {MAX_BODY:,} characters.")
        return title, body

    def create(self, title: str = "", body: str = "") -> Note:
        note = self.repo.add(*self._clean(title, body))
        self.changed.emit()
        return note

    def save(self, note_id: int, title: str, body: str, colors: ColorSpans | None = None) -> Note:
        """``colors`` replaces the note's text colours; leave it out to keep them."""
        current = self.repo.get(note_id)
        if current is None:
            raise ValidationError("That note no longer exists.")
        title, body = self._clean(title, body)
        colors = clean_colors(current.colors if colors is None else colors, body)
        if (title, body, colors) == (current.title, current.body, current.colors):
            return current  # opening a note must not move it to the top
        self.repo.update(note_id, title, body, colors)
        self.changed.emit()
        return self.repo.get(note_id)  # type: ignore[return-value]

    def set_stars(self, note_id: int, stars: int, color: str = "") -> None:
        """Rate a note 0-5. ``color`` is "#RRGGBB", or "" for the default gold."""
        stars = clean_int(stars, field="Stars", minimum=0, maximum=MAX_STARS)
        if color and not _HEX.match(color):
            raise ValidationError("Pick a valid colour.")
        self.repo.set_stars(note_id, stars, color.upper())
        self.changed.emit()

    def set_pinned(self, note_id: int, pinned: bool) -> None:
        self.repo.set_pinned(note_id, pinned)
        self.changed.emit()

    def delete(self, note_id: int) -> None:
        self.repo.delete(note_id)
        self.changed.emit()
