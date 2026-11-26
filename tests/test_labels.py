"""Focus labels: CRUD, colours, recording sessions under a label, breakdown, UI."""
import sqlite3
from datetime import date

import pytest

from obsidian.core.timeutil import local_today, now_utc
from obsidian.core.validation import ValidationError
from obsidian.services.focus import PomodoroEngine
from obsidian.storage.repositories import FocusRepository


def test_create_rename_recolor_delete(ctx):
    L = ctx.labels
    math = L.create("  Math ")
    assert math.name == "Math" and math.color.startswith("#")
    code = L.create("Coding", "#3fa9f5")
    assert code.color == "#3FA9F5" and code.color != math.color
    with pytest.raises(ValidationError):
        L.create("math")  # names are unique, case-insensitive
    with pytest.raises(ValidationError):
        L.create("")
    with pytest.raises(ValidationError):
        L.create("Bad", "red")
    L.update(math.id, name="Maths", color="#FF0000")
    assert L.get(math.id).name == "Maths" and L.get(math.id).color == "#FF0000"
    with pytest.raises(ValidationError):
        L.update(code.id, name="maths")
    assert [x.name for x in L.all()] == ["Coding", "Maths"]


def test_sessions_are_logged_under_the_selected_label(ctx):
    class Clock:
        t = 0.0

        def __call__(self):
            return self.t
    clock = Clock()
    engine = PomodoroEngine(FocusRepository(ctx.db), ctx.settings, clock=clock,
                            label=lambda: ctx.labels.current_id)
    math = ctx.labels.create("Math")
    ctx.labels.select(math.id)
    engine.start()
    clock.t += 25 * 60
    engine.tick()  # focus complete -> logged under Math
    clock.t += 5 * 60
    engine.tick()  # break complete -> breaks are never labelled
    ctx.labels.select(None)
    engine.start()
    clock.t += 10 * 60
    engine.reset()  # partial, unlabelled
    sessions = FocusRepository(ctx.db).between(local_today(), local_today(), kind=None)
    by_kind = [(s.kind, s.label_id) for s in sessions]
    assert by_kind == [("focus", math.id), ("short_break", None), ("focus", None)]
    minutes = FocusRepository(ctx.db).minutes_by_label(local_today(), local_today())
    assert minutes == {math.id: 25.0, None: 10.0}


def test_deleting_a_label_keeps_its_time(ctx):
    math = ctx.labels.create("Math")
    ctx.labels.select(math.id)
    FocusRepository(ctx.db).add("focus", now_utc(), now_utc(), 1500, 1500, True, local_today(), math.id)
    ctx.labels.delete(math.id)
    assert ctx.labels.all() == [] and ctx.labels.current_id is None
    minutes = FocusRepository(ctx.db).minutes_by_label(local_today(), local_today())
    assert minutes == {None: 25.0}  # the time is still there, now unlabelled


def test_upgrade_from_v2_adds_labels(tmp_path, memory_keyring):
    from obsidian.context import build_context
    from obsidian.integrations.secure_store import SecureStore
    from obsidian.storage.db import MIGRATIONS
    from tests.conftest import FakeStartup
    path = tmp_path / "v2.db"
    raw = sqlite3.connect(path)
    for m in MIGRATIONS[:2]:
        for stmt in m.split(";"):
            if stmt.strip():
                raw.execute(stmt)
    raw.execute("INSERT INTO focus_sessions(kind, started_at, ended_at, planned_seconds, actual_seconds,"
                " completed, local_day) VALUES('focus','2026-11-01T10:00:00Z','2026-11-01T10:25:00Z',1500,1500,1,?)",
                (date.today().isoformat(),))
    raw.execute("PRAGMA user_version = 2")
    raw.commit()
    raw.close()
    ctx = build_context(path, SecureStore("v3"), FakeStartup())
    assert ctx.db.schema_version == len(MIGRATIONS)
    assert ctx.analytics.focus_minutes_on(date.today()) == 25  # old session intact
    assert ctx.labels.create("New").id
    ctx.close()


def test_focus_page_picker_and_breakdown(window, ctx, qapp):
    ctx.settings.set("onboarded", True)
    window._onboarding_done()
    window.navigate("focus")
    page = window.page_widgets["focus"]
    assert "No label" in page.label_picker.text()
    reading = ctx.labels.create("Reading", "#E39AC2")
    menu = page.label_picker.menu()
    next(a for a in menu.actions() if a.text() == "Reading").trigger()
    assert ctx.labels.current_id == reading.id and "Reading" in page.label_picker.text()
    FocusRepository(ctx.db).add("focus", now_utc(), now_utc(), 1500, 1800, True, local_today(), reading.id)
    window.hub.focus_sessions_changed.emit()
    qapp.processEvents()
    texts = [w.text() for w in page.by_label.findChildren(type(page.label_caption))]
    assert "Reading" in texts and any("0h 30m" in t and "100%" in t for t in texts)


def test_manage_dialog(window, ctx, qapp):
    from obsidian.ui.labels import ManageLabelsDialog
    d = ManageLabelsDialog(ctx, window.hub, window)
    d.new_name.setText("Gym")
    d._add()
    assert [x.name for x in ctx.labels.all()] == ["Gym"]
    d.new_name.setText("gym")
    d._add()
    assert not d.error.isHidden() and len(ctx.labels.all()) == 1  # duplicate refused
    d._delete(ctx.labels.all()[0].id)
    assert ctx.labels.all() == []


from tests.test_ui import window  # noqa: E402,F401  (fixture)
