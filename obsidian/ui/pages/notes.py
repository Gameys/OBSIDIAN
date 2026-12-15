"""Notes: a searchable list beside an editor that saves as you type."""
from __future__ import annotations

import logging
from datetime import datetime

from PySide6.QtCore import QRect, QSize, Qt, QTimer
from PySide6.QtGui import QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import (
    QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QStackedWidget, QStyle,
    QStyledItemDelegate, QVBoxLayout, QWidget,
)

from obsidian.core.models import Note
from obsidian.core.timeutil import local_today
from obsidian.core.validation import ValidationError
from obsidian.services.notes import MAX_TITLE
from obsidian.ui import icons, privacy, theme
from obsidian.ui.hub import Hub, Page
from obsidian.ui.rows import confirm
from obsidian.ui.widgets import Card, EmptyState, PageHeader, button, icon_button, label

log = logging.getLogger(__name__)

SAVE_DELAY_MS = 600
LIST_WIDTH = 290
ID_ROLE = Qt.ItemDataRole.UserRole
SUB_ROLE = Qt.ItemDataRole.UserRole + 1
PIN_ROLE = Qt.ItemDataRole.UserRole + 2


def edited_text(when: datetime) -> str:
    """'14:05' today, '3 Dec' this year, '3 Dec 2025' before that."""
    local, today = when.astimezone(), local_today()
    if local.date() == today:
        return f"{local:%H:%M}"
    text = f"{local.day} {local:%b}"
    return text if local.year == today.year else f"{text} {local.year}"


def preview(note: Note) -> str:
    """The start of the text, on one line (without repeating a first line used as the heading)."""
    lines = [" ".join(ln.split()) for ln in note.body[:600].splitlines() if ln.strip()]
    if not note.title.strip():
        lines = lines[1:]
    return " ".join(lines)[:160]


class NoteDelegate(QStyledItemDelegate):
    """Two-line rows: heading, then when it was edited and how it starts."""

    def sizeHint(self, _option, _index) -> QSize:
        return QSize(10, 58)

    def paint(self, p: QPainter, option, index) -> None:
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = option.rect.adjusted(0, 2, 0, -2)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        if selected or option.state & QStyle.StateFlag.State_MouseOver:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.qcolor(theme.PANEL_3 if selected else theme.PANEL_2, 190 if theme.GLASS else 255))
            p.drawRoundedRect(r, 9, 9)
        inner = r.adjusted(12, 8, -12, -8)
        head = QRect(inner.left(), inner.top(), inner.width(), 18)
        if index.data(PIN_ROLE):
            p.drawPixmap(head.right() - 13, head.top() + 2, icons.pixmap("star-fill", 13, theme.ACCENT))
            head.setWidth(head.width() - 20)
        align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        for rect, font, colour, text in (
            (head, theme.font(13, QFont.Weight.DemiBold), theme.TEXT, index.data(Qt.ItemDataRole.DisplayRole)),
            (QRect(inner.left(), inner.top() + 21, inner.width(), 17), theme.font(12), theme.TEXT_2,
             index.data(SUB_ROLE)),
        ):
            p.setFont(font)
            p.setPen(theme.qcolor(colour))
            p.drawText(rect, align, QFontMetrics(font).elidedText(text or "", Qt.TextElideMode.ElideRight,
                                                                  rect.width()))
        p.restore()


class NotesPage(Page):
    def __init__(self, ctx, hub: Hub, parent: QWidget | None = None) -> None:
        super().__init__(ctx, hub, parent)
        self.notes = ctx.notes
        self.note_id: int | None = None
        self._unsaved = False
        self._loading = False
        self.compact = False

        root = QVBoxLayout(self)
        root.setContentsMargins(36, 30, 36, 36)
        root.setSpacing(18)
        self.scroll_layout = root  # margins follow the window's layout mode
        self.header = PageHeader("Notes", "Write anything down. It saves as you type.")
        self.new_btn = button("New note", "primary", "plus")
        self.new_btn.setToolTip("New note  (Ctrl+Shift+N)")
        self.new_btn.clicked.connect(self.new_note)
        self.header.right.addWidget(self.new_btn)
        root.addWidget(self.header)

        row = QHBoxLayout()
        row.setSpacing(18)
        root.addLayout(row, 1)

        # list ------------------------------------------------------------------
        self.list_card = Card(padding=12, spacing=8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search notes")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _t: self._render_list())
        self.list_card.body.addWidget(self.search)
        self.list = QListWidget()
        self.list.setObjectName("notesList")
        self.list.setStyleSheet("QListWidget#notesList { background: transparent; border: none; padding: 0; }")
        self.list.setItemDelegate(NoteDelegate(self.list))
        self.list.setMouseTracking(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.currentItemChanged.connect(self._picked)
        self.list.itemClicked.connect(self._clicked)
        self.list_card.body.addWidget(self.list, 1)
        self.list_hint = label("", "muted", wrap=True)
        self.list_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.list_card.body.addWidget(self.list_hint)
        row.addWidget(self.list_card)

        # editor ------------------------------------------------------------------
        self.editor_card = Card(padding=20, spacing=10)
        self.stack = QStackedWidget()
        self.editor_card.body.addWidget(self.stack, 1)
        blank = QWidget()
        bl = QVBoxLayout(blank)
        bl.addStretch(1)
        bl.addWidget(EmptyState("notes", "No note open", "Pick one from the list, or start a new one."))
        bl.addStretch(1)
        self.stack.addWidget(blank)
        sheet = QWidget()
        sl = QVBoxLayout(sheet)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(6)
        self.back_btn = button("All notes", "ghost")
        self.back_btn.clicked.connect(self.close_note)
        self.back_btn.hide()
        top.addWidget(self.back_btn)
        self.title = QLineEdit()
        self.title.setPlaceholderText("Title")
        self.title.setMaxLength(MAX_TITLE)
        self.title.setStyleSheet("background: transparent; border: none; padding: 2px 0; font-size: 20px;"
                                 " font-weight: 600;")
        self.title.textEdited.connect(self._edited)
        self.title.returnPressed.connect(lambda: self.body.setFocus())
        top.addWidget(self.title, 1)
        self.pin_btn = icon_button("star", "Pin to the top")
        self.pin_btn.clicked.connect(self._toggle_pin)
        top.addWidget(self.pin_btn)
        self.delete_btn = icon_button("trash", "Delete this note")
        self.delete_btn.clicked.connect(self._delete)
        top.addWidget(self.delete_btn)
        sl.addLayout(top)
        self.body = QPlainTextEdit()
        self.body.setPlaceholderText("Start writing…")
        self.body.setStyleSheet("background: transparent; border: none; padding: 0; font-size: 14px;")
        self.body.document().setDocumentMargin(2)  # line up with the title
        self.body.textChanged.connect(self._edited)
        sl.addWidget(self.body, 1)
        self.status = label("", "faint")
        self.status.setIndent(2)
        sl.addWidget(self.status)
        self.stack.addWidget(sheet)
        row.addWidget(self.editor_card, 1)

        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(SAVE_DELAY_MS)
        self.save_timer.timeout.connect(self.flush)
        hub.notes_changed.connect(self.mark_dirty)
        hub.day_changed.connect(self.mark_dirty)

    # ---- layout -----------------------------------------------------------------
    def apply_mode(self, mode: str) -> None:
        self.compact = mode == "compact"
        if self.compact:  # one pane at a time
            self.list_card.setMinimumWidth(0)
            self.list_card.setMaximumWidth(16777215)
        else:
            self.list_card.setFixedWidth(LIST_WIDTH if mode == "wide" else 240)
        self.back_btn.setVisible(self.compact)
        self._show_panes()

    def _show_panes(self) -> None:
        open_ = self.note_id is not None
        self.list_card.setVisible(not (self.compact and open_))
        self.editor_card.setVisible(open_ or not self.compact)
        self.stack.setCurrentIndex(1 if open_ else 0)

    # ---- list -------------------------------------------------------------------
    def refresh(self) -> None:
        if self.note_id is not None and self.notes.get(self.note_id) is None:
            self._load(None)  # deleted elsewhere
        self._render_list()

    def _render_list(self) -> None:
        query = self.search.text()
        found = self.notes.search(query)
        pos = self.list.verticalScrollBar().value()
        self.list.blockSignals(True)
        self.list.clear()
        for n in found:
            item = QListWidgetItem(privacy.mask(n.heading))
            item.setData(ID_ROLE, n.id)
            item.setData(SUB_ROLE, "  ·  ".join(x for x in (edited_text(n.updated_at),
                                                            privacy.mask(preview(n))) if x))
            item.setData(PIN_ROLE, n.pinned)
            self.list.addItem(item)
            if n.id == self.note_id:
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)
        self.list.verticalScrollBar().setValue(pos)
        self.list.setVisible(bool(found))
        self.list_hint.setText("" if found else f"No notes match “{query.strip()}”." if query.strip()
                               else "No notes yet.")
        self.list_hint.setVisible(not found)

    def _picked(self, item: QListWidgetItem | None, _previous=None) -> None:
        if item is not None:
            self._open_soon(item.data(ID_ROLE))

    def _open_soon(self, note_id: int) -> None:
        """Opening rebuilds the list, which isn't safe inside the list's own events: do it just after."""
        QTimer.singleShot(0, self, lambda: self.open_note(note_id))

    def _clicked(self, item: QListWidgetItem) -> None:
        if self.note_id != item.data(ID_ROLE):  # compact: re-open the note that was just closed
            self._open_soon(item.data(ID_ROLE))

    # ---- opening ----------------------------------------------------------------
    def open_note(self, note_id: int) -> None:
        if note_id == self.note_id:
            return
        if self._leave():  # otherwise it couldn't be saved: stay on it rather than lose text
            self._load(self.notes.get(note_id))
        self._render_list()

    def new_note(self) -> None:
        if not self._leave():
            return
        self.search.clear()
        self._load(self.notes.create())
        self._render_list()
        self.title.setFocus()

    def close_note(self) -> None:
        if self._leave():
            self._load(None)
            self._render_list()

    def _leave(self) -> bool:
        """Save the open note before moving on; a note left completely blank is dropped."""
        if self.note_id is None:
            return True
        if not self.flush():
            return False
        note = self.notes.get(self.note_id)
        if note is not None and note.blank:
            self.note_id = None
            self.notes.delete(note.id)
        return True

    def _load(self, note: Note | None) -> None:
        self._loading = True
        self.save_timer.stop()
        self._unsaved = False
        self.note_id = note.id if note else None
        self.title.setText(note.title if note else "")
        self.body.setPlainText(note.body if note else "")
        self._loading = False
        if note:
            self._show_pin(note.pinned)
            self._show_status(f"Edited {edited_text(note.updated_at)}")
        self._show_panes()

    # ---- editing ----------------------------------------------------------------
    def _edited(self, *_args) -> None:
        if self._loading or self.note_id is None:
            return
        self._unsaved = True
        self._show_status("Saving…")
        self.save_timer.start()

    def flush(self) -> bool:
        """Write unsaved text now. False if it couldn't be saved (the text stays in the editor)."""
        self.save_timer.stop()
        if not self._unsaved or self.note_id is None:
            return True
        try:
            self._unsaved = False  # before saving: the change signal re-enters refresh()
            self.notes.save(self.note_id, self.title.text(), self.body.toPlainText())
        except Exception as exc:  # validation, disk full, locked database...
            self._unsaved = True
            if not isinstance(exc, ValidationError):
                log.exception("Could not save the note")
            reason = str(exc) if isinstance(exc, ValidationError) else "Could not write to the database."
            self._show_status(f"Not saved. {reason}", error=True)
            return False
        self._show_status("Saved")
        return True

    def _show_status(self, text: str, error: bool = False) -> None:
        words = len(self.body.toPlainText().split())
        self.status.setText(text if error else f"{text}  ·  {words:,} word{'' if words == 1 else 's'}")
        self.status.setStyleSheet(f"color: {theme.DANGER};" if error else "")

    def _show_pin(self, pinned: bool) -> None:
        self.pin_btn.setIcon(icons.icon("star-fill" if pinned else "star", theme.ACCENT if pinned else theme.TEXT_2,
                                        theme.ACCENT_HI if pinned else theme.TEXT, 16))
        self.pin_btn.setToolTip("Unpin" if pinned else "Pin to the top")

    def _toggle_pin(self) -> None:
        note = self.notes.get(self.note_id)
        if note is not None:
            self._show_pin(not note.pinned)
            self.notes.set_pinned(note.id, not note.pinned)

    def _delete(self) -> None:
        if self.note_id is None:
            return
        blank = not self.title.text().strip() and not self.body.toPlainText().strip()
        if not blank and not confirm(self, "Delete note", "Delete this note? This can't be undone."):
            return
        gone = self.note_id
        self._load(None)
        self.notes.delete(gone)
        self._render_list()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self.flush()  # switching page, closing to the tray
