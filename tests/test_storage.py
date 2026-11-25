import sqlite3
from datetime import date, timedelta

from obsidian.core.timeutil import local_today
from obsidian.storage.db import MIGRATIONS, Database
from obsidian.storage.repositories import SettingsRepository


def test_database_created_and_migrated(tmp_path):
    path = tmp_path / "db.sqlite"
    db = Database(path)
    assert db.created
    assert db.schema_version == len(MIGRATIONS)
    db.close()
    db2 = Database(path)
    assert not db2.created  # second launch reuses existing database
    db2.close()


def test_upgrade_from_v1_keeps_data_and_adds_event_link(tmp_path, memory_keyring):
    """A v1 database (as shipped up to 1.7.0) upgrades in place, encrypted, without losing tasks."""
    from obsidian.context import build_context
    from obsidian.integrations.secure_store import SecureStore
    from obsidian.storage.db import MIGRATIONS
    from tests.conftest import FakeStartup

    path = tmp_path / "old.db"
    raw = sqlite3.connect(path)
    for stmt in MIGRATIONS[0].split(";"):
        if stmt.strip():
            raw.execute(stmt)
    raw.execute("INSERT INTO tasks(title, notes, priority, created_at, updated_at) "
                "VALUES('Old task', '', 2, '2026-11-01T10:00:00Z', '2026-11-01T10:00:00Z')")
    raw.execute("PRAGMA user_version = 1")
    raw.commit()
    raw.close()

    ctx = build_context(path, SecureStore("up"), FakeStartup())  # encrypts + migrates v1 -> v2
    assert ctx.db.schema_version == len(MIGRATIONS)
    tasks = ctx.tasks.all()
    assert [t.title for t in tasks] == ["Old task"] and tasks[0].event_key is None
    ctx.tasks.repo.add_event_task("google|c|e1", "Linked", "", date.today())
    ctx.tasks.repo.add_event_task("google|c|e1", "Duplicate", "", date.today())  # unique: ignored
    assert len(ctx.tasks.repo.event_tasks()) == 1
    ctx.close()


def test_settings_roundtrip_persists_across_reopen(tmp_path):
    path = tmp_path / "db.sqlite"
    db = Database(path)
    SettingsRepository(db).set("geom", {"x": 1, "list": [1, 2]})
    db.close()
    db = Database(path)
    assert SettingsRepository(db).get("geom") == {"x": 1, "list": [1, 2]}
    assert SettingsRepository(db).get("missing", 42) == 42
    db.close()


def test_tasks_and_goals_persist_across_reopen(tmp_path):
    from obsidian.context import build_context
    from obsidian.integrations.secure_store import SecureStore
    from tests.conftest import FakeStartup

    path = tmp_path / "p.db"
    ctx = build_context(path, SecureStore("t"), FakeStartup())
    assert ctx.first_run
    ctx.tasks.create("Write report", priority=2, due=local_today() + timedelta(days=1))
    ctx.goals.add("Ship v1")
    ctx.settings.set("onboarded", True)
    ctx.settings.set("focus_minutes", 50)
    ctx.close()

    ctx = build_context(path, SecureStore("t"), FakeStartup())
    assert not ctx.first_run
    assert [t.title for t in ctx.tasks.all()] == ["Write report"]
    assert ctx.goals.primary().title == "Ship v1"
    assert ctx.settings.get("focus_minutes") == 50
    ctx.close()


def test_task_ordering(ctx):
    t = local_today()
    ctx.tasks.create("low", priority=0)
    ctx.tasks.create("high-later", priority=2, due=t + timedelta(days=5))
    ctx.tasks.create("high-soon", priority=2, due=t)
    done = ctx.tasks.create("urgent-done", priority=3)
    ctx.tasks.set_completed(done.id, True)
    assert [x.title for x in ctx.tasks.all()] == ["high-soon", "high-later", "low", "urgent-done"]
    assert date.today()  # sanity
