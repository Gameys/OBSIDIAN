"""Notes: storage, search, autosave and the Notes page."""
from __future__ import annotations

import pytest
from PySide6.QtTest import QTest

from obsidian.core.validation import ValidationError
from obsidian.services.notes import MAX_BODY
from obsidian.storage.db import MIGRATIONS, Database
from tests.test_ui import window  # noqa: F401  (fixture)


def _open(window, ctx, qapp):
    ctx.settings.set("onboarded", True)
    window._onboarding_done()
    window.navigate("notes")
    qapp.processEvents()
    return window.page_widgets["notes"]


def _settle(qapp):
    for _ in range(4):
        qapp.processEvents()


def test_notes_are_saved_exactly_and_searchable(ctx):
    n = ctx.notes
    a = n.create("Groceries", "milk\n  eggs  \n\n")
    b = n.create("", "Call Sam about the Lisbon trip\nbring passport")
    assert n.get(a.id).body == "milk\n  eggs  \n\n"          # spacing is kept as written
    assert b.heading == "Call Sam about the Lisbon trip"     # no title: the first line stands in
    assert [x.id for x in n.search("PASSPORT sam")] == [b.id]  # every word, any case
    assert n.search("nothing like this") == []
    n.set_pinned(a.id, True)
    assert [x.id for x in n.search()] == [a.id, b.id]        # pinned first
    n.delete(a.id)
    assert n.get(a.id) is None
    with pytest.raises(ValidationError):
        n.save(a.id, "x", "y")
    with pytest.raises(ValidationError):
        n.save(b.id, "x", "y" * (MAX_BODY + 1))


def test_saving_unchanged_text_does_not_reorder(ctx):
    note = ctx.notes.create("A", "text")
    fired = []
    ctx.notes.changed.connect(lambda: fired.append(1))
    ctx.notes.save(note.id, "A", "text")
    assert fired == []


def test_existing_database_gains_notes_without_losing_data(tmp_path, monkeypatch):
    import obsidian.storage.db as dbmod
    path = tmp_path / "old.db"
    monkeypatch.setattr(dbmod, "MIGRATIONS", MIGRATIONS[:3])  # a database from before notes
    old = Database(path, None)
    old.execute("INSERT INTO settings(key, value) VALUES('kept', '1')")
    assert old.schema_version == 3
    old.close()
    monkeypatch.setattr(dbmod, "MIGRATIONS", MIGRATIONS)
    new = Database(path, None)
    assert new.schema_version == len(MIGRATIONS)
    assert new.query_one("SELECT value FROM settings WHERE key = 'kept'")["value"] == "1"
    assert new.query("SELECT * FROM notes") == []
    new.close()


def test_typing_autosaves_and_switching_keeps_each_note(window, ctx, qapp):
    page = _open(window, ctx, qapp)
    page.new_btn.click()
    first = page.note_id
    QTest.keyClicks(page.title, "Ideas")
    QTest.keyClicks(page.body, "one two")
    assert page.save_timer.isActive() and ctx.notes.get(first).body == ""
    QTest.qWait(900)
    assert (ctx.notes.get(first).title, ctx.notes.get(first).body) == ("Ideas", "one two")
    assert page.status.text().startswith("Saved") and "2 words" in page.status.text()

    QTest.keyClicks(page.body, " three")
    page.new_btn.click()                                     # leaves before the timer fires
    assert ctx.notes.get(first).body == "one two three"
    second = page.note_id
    QTest.keyClicks(page.title, "Second")
    row = next(i for i in range(page.list.count()) if page.list.item(i).data(256) == first)
    page.list.setCurrentRow(row)
    _settle(qapp)
    assert page.note_id == first and page.body.toPlainText() == "one two three"
    assert ctx.notes.get(second).title == "Second"


def test_text_is_saved_when_the_page_is_hidden_and_on_quit(window, ctx, qapp):
    page = _open(window, ctx, qapp)
    window.new_note()
    QTest.keyClicks(page.body, "before leaving")
    window.navigate("dashboard")
    assert ctx.notes.get(page.note_id).body == "before leaving"
    window.navigate("notes")
    page.body.appendPlainText("last words")
    assert "last words" not in ctx.notes.get(page.note_id).body
    window.quit()
    assert "last words" in ctx.notes.get(page.note_id).body


def test_blank_notes_are_dropped(window, ctx, qapp):
    page = _open(window, ctx, qapp)
    page.new_note()
    page.new_note()
    page.close_note()
    assert ctx.notes.search() == []


def test_failed_save_keeps_the_text_and_the_note_open(window, ctx, qapp, monkeypatch):
    page = _open(window, ctx, qapp)
    other = ctx.notes.create("Other", "x")
    page.new_note()
    mine = page.note_id
    QTest.keyClicks(page.body, "precious")

    def broken(*_a):
        raise OSError("disk full")
    monkeypatch.setattr(ctx.notes, "save", broken)
    page.open_note(other.id)
    assert page.note_id == mine and page.body.toPlainText() == "precious"
    assert page.status.text().startswith("Not saved")
    monkeypatch.undo()
    assert page.flush() and ctx.notes.get(mine).body == "precious"


def test_pin_search_and_delete(window, ctx, qapp, monkeypatch):
    a = ctx.notes.create("Alpha", "first")
    ctx.notes.create("Beta", "second")
    page = _open(window, ctx, qapp)
    assert page.list.count() == 2
    page.search.setText("first")
    assert page.list.count() == 1
    page.search.setText("zzz")
    assert page.list.count() == 0 and "zzz" in page.list_hint.text()
    page.search.clear()
    page.open_note(a.id)
    page.pin_btn.click()
    assert ctx.notes.get(a.id).pinned and page.list.item(0).text() == "Alpha"
    monkeypatch.setattr("obsidian.ui.pages.notes.confirm", lambda *_a, **_k: False)
    page.delete_btn.click()
    assert ctx.notes.get(a.id) is not None                   # cancelled
    monkeypatch.setattr("obsidian.ui.pages.notes.confirm", lambda *_a, **_k: True)
    page.delete_btn.click()
    assert ctx.notes.get(a.id) is None and page.note_id is None


def test_compact_window_shows_one_pane_at_a_time(window, ctx, qapp):
    a = ctx.notes.create("Alpha", "first")
    page = _open(window, ctx, qapp)
    window.apply_layout_mode("compact", force=True)
    assert page.list_card.isVisible() and not page.editor_card.isVisible()
    page.open_note(a.id)
    assert page.editor_card.isVisible() and not page.list_card.isVisible()
    page.back_btn.click()
    assert page.list_card.isVisible() and not page.editor_card.isVisible()
    window.apply_layout_mode("wide", force=True)
    assert page.list_card.isVisible() and page.editor_card.isVisible()


def _select(editor, start, end):
    from PySide6.QtGui import QTextCursor
    c = editor.textCursor()
    c.setPosition(start)
    c.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
    editor.setTextCursor(c)


def test_colour_selected_text_is_saved_and_comes_back(window, ctx, qapp):
    page = _open(window, ctx, qapp)
    page.new_note()
    mine = page.note_id
    page.body.setPlainText("plain 😀 red\nsecond line")
    _select(page.body, 9, 12)                                # "red" (the emoji counts as two)
    page.body.set_color("#f07178")
    assert page.save_timer.isActive()                        # colouring alone is a change to save
    assert page.flush()
    assert ctx.notes.get(mine).colors == [(9, 3, "#F07178")]
    assert ctx.notes.get(mine).body == "plain 😀 red\nsecond line"

    page.new_note()                                          # no colour or undo leaks between notes
    QTest.keyClicks(page.body, "clean")
    assert page.body.colors() == []
    page.body.undo()
    page.body.undo()
    assert "red" not in page.body.toPlainText()
    page.open_note(mine)
    assert page.body.colors() == [(9, 3, "#F07178")]
    assert not page._unsaved                                 # opening it isn't an edit


def test_colour_follows_edits_and_can_be_undone_or_removed(window, ctx, qapp):
    page = _open(window, ctx, qapp)
    n = ctx.notes.create("", "aaa bbb")
    ctx.notes.save(n.id, "", "aaa bbb", [(4, 3, "#112233")])
    page.open_note(n.id)
    page.body.moveCursor(page.body.textCursor().MoveOperation.Start)
    QTest.keyClicks(page.body, "xx")
    page.flush()
    assert ctx.notes.get(n.id).colors == [(6, 3, "#112233")]  # moved along with its text
    _select(page.body, 0, 9)
    page.body.set_color(None)
    assert page.body.colors() == []
    page.body.undo()
    assert page.body.colors() == [(6, 3, "#112233")]


def test_colour_without_a_selection_applies_to_new_typing(window, ctx, qapp):
    page = _open(window, ctx, qapp)
    page.new_note()
    QTest.keyClicks(page.body, "ab")
    page.body.set_color("#00FF00")
    QTest.keyClicks(page.body, "cd")
    assert page.body.toPlainText() == "abcd" and page.body.colors() == [(2, 2, "#00FF00")]


def test_bad_colours_never_break_a_note(ctx):
    n = ctx.notes.create("t", "hello")
    ctx.notes.save(n.id, "t", "hello", [(0, 2, "#aabbcc"), (2, 1, "#AABBCC"), (1, 3, "red"), (4, 99, "#000000")])
    assert ctx.notes.get(n.id).colors == [(0, 3, "#AABBCC"), (4, 1, "#000000")]
    ctx.notes.save(n.id, "t", "hel")                         # colours trimmed with the text
    assert ctx.notes.get(n.id).colors == [(0, 3, "#AABBCC")]
    ctx.db.execute("UPDATE notes SET colors = 'garbage' WHERE id = ?", (n.id,))
    assert ctx.notes.get(n.id).body == "hel" and ctx.notes.get(n.id).colors == []


def test_rate_with_up_to_five_stars_in_any_colour(window, ctx, qapp):
    from PySide6.QtCore import QPoint, Qt
    page = _open(window, ctx, qapp)
    page.new_note()
    mine = page.note_id
    QTest.keyClicks(page.body, "unsaved words")
    r = page.rating

    def click(n):
        QTest.mouseClick(r, Qt.MouseButton.LeftButton, pos=QPoint((n - 1) * (r.STAR + r.GAP) + 5, 8))
        return ctx.notes.get(mine).stars
    assert [click(5), click(3), click(3)] == [5, 3, 0]       # same star again clears
    click(4)
    r.colored.emit("#f08dbb")
    note = ctx.notes.get(mine)
    assert (note.stars, note.star_color, r.color) == (4, "#F08DBB", "#F08DBB")
    assert page.body.toPlainText() == "unsaved words"        # rating never disturbs the typing
    assert page.list.currentItem().data(256 + 3) == (4, "#F08DBB")
    page.new_note()
    assert r.stars == 0                                      # each note has its own
    page.open_note(mine)
    assert r.stars == 4
    r.colored.emit("")
    assert ctx.notes.get(mine).star_color == "" and ctx.notes.get(mine).stars == 4
    for bad in ((6, ""), (-1, ""), (3, "pink")):
        with pytest.raises(ValidationError):
            ctx.notes.set_stars(mine, *bad)
