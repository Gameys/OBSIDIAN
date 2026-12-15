"""Notes: free-form text, pinned or most recently edited first, with search."""
from __future__ import annotations

from obsidian.core.models import Note
from obsidian.core.observable import Observable
from obsidian.core.validation import ValidationError
from obsidian.storage.repositories import NoteRepository

MAX_TITLE = 200
MAX_BODY = 500_000  # characters in one note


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

    def save(self, note_id: int, title: str, body: str) -> Note:
        current = self.repo.get(note_id)
        if current is None:
            raise ValidationError("That note no longer exists.")
        title, body = self._clean(title, body)
        if (title, body) == (current.title, current.body):
            return current  # opening a note must not move it to the top
        self.repo.update(note_id, title, body)
        self.changed.emit()
        return self.repo.get(note_id)  # type: ignore[return-value]

    def set_pinned(self, note_id: int, pinned: bool) -> None:
        self.repo.set_pinned(note_id, pinned)
        self.changed.emit()

    def delete(self, note_id: int) -> None:
        self.repo.delete(note_id)
        self.changed.emit()
