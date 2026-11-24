"""Database encryption at rest (SQLCipher)."""
import sqlite3
from datetime import timedelta

import pytest

from obsidian.context import DB_KEY, build_context, database_key
from obsidian.core.timeutil import local_today
from obsidian.integrations.secure_store import SecureStore
from obsidian.storage.db import Database, DatabaseKeyError, is_plaintext
from tests.conftest import FakeStartup


def test_new_database_is_encrypted(tmp_path, memory_keyring):
    path = tmp_path / "obsidian.db"
    ctx = build_context(path, SecureStore("enc"), FakeStartup())
    ctx.tasks.create("Secret task title")
    ctx.close()
    raw = path.read_bytes()
    assert not is_plaintext(path)
    assert b"Secret task title" not in raw and b"SQLite format 3" not in raw
    with pytest.raises(sqlite3.DatabaseError):
        sqlite3.connect(path).execute("SELECT * FROM tasks").fetchall()
    key_hex = SecureStore("enc").get(DB_KEY)
    assert key_hex and len(bytes.fromhex(key_hex)) == 32  # key lives in the credential store


def test_reopen_with_stored_key(tmp_path, memory_keyring):
    path = tmp_path / "obsidian.db"
    ctx = build_context(path, SecureStore("enc"), FakeStartup())
    ctx.goals.add("Persist me")
    ctx.close()
    ctx = build_context(path, SecureStore("enc"), FakeStartup())
    assert ctx.goals.primary().title == "Persist me" and ctx.db.encrypted
    ctx.close()


def test_existing_plaintext_database_is_migrated(tmp_path, memory_keyring):
    path = tmp_path / "obsidian.db"
    old = build_context(path, SecureStore("enc"), FakeStartup(), encrypt=False)  # v1.4-style plaintext
    for i in range(30):
        old.tasks.create(f"task {i}", due=local_today() + timedelta(days=i % 5))
    old.goals.add("Keep me")
    old.settings.set("focus_minutes", 50)
    old.close()
    assert is_plaintext(path)

    ctx = build_context(path, SecureStore("enc"), FakeStartup())  # upgrade
    assert not is_plaintext(path)
    assert len(ctx.tasks.all()) == 30 and ctx.goals.primary().title == "Keep me"
    assert ctx.settings.get("focus_minutes") == 50
    ctx.close()
    leftovers = [p.name for p in tmp_path.iterdir() if p.name != "obsidian.db"]
    assert not any("plaintext" in n or "encrypting" in n for n in leftovers), leftovers


def test_wrong_or_missing_key_is_refused_without_touching_data(tmp_path, memory_keyring):
    path = tmp_path / "obsidian.db"
    ctx = build_context(path, SecureStore("enc"), FakeStartup())
    ctx.tasks.create("keep")
    ctx.close()
    before = path.read_bytes()
    with pytest.raises(DatabaseKeyError):
        Database(path, b"\x01" * 32)
    with pytest.raises(DatabaseKeyError):
        Database(path)  # no key at all
    SecureStore("enc").delete(DB_KEY)  # e.g. credentials wiped
    with pytest.raises(DatabaseKeyError, match="missing"):
        database_key(SecureStore("enc"), path)
    assert path.read_bytes() == before  # never overwritten or replaced


def test_key_is_created_only_for_new_or_plaintext_files(tmp_path, memory_keyring):
    store = SecureStore("enc")
    k1 = database_key(store, tmp_path / "none.db")
    assert database_key(store, tmp_path / "none.db") == k1  # stable
