import sys
from pathlib import Path

import pytest

from obsidian.integrations.icloud_caldav import ICloudCalDAVProvider
from obsidian.integrations.base import AuthError
from obsidian.integrations.secure_store import SecureStore


def test_secure_store_chunks_large_values(memory_keyring):
    store = SecureStore("t")
    big = "x" * 5000
    store.set("big", big)
    assert store.get("big") == big
    assert len(memory_keyring.data) > 2  # split across several credential entries
    store.set_json("obj", {"a": [1, 2]})
    assert store.get_json("obj") == {"a": [1, 2]}
    store.delete("big")
    store.delete("obj")
    assert store.get("big") is None and memory_keyring.data == {}


def test_icloud_validates_and_stores_credentials(memory_keyring):
    class FakePrincipal:
        def calendars(self):
            return []

    class FakeClient:
        def principal(self):
            return FakePrincipal()

    p = ICloudCalDAVProvider(SecureStore("t"), client_factory=lambda u, pw: FakeClient())
    with pytest.raises(AuthError):
        p.connect("not-an-email", "abcd-efgh-ijkl-mnop")
    assert p.connect("me@icloud.com", "abcd efgh ijkl mnop") == "me@icloud.com"
    assert p.is_connected() and p.account_label() == "me@icloud.com"
    p.disconnect()
    assert not p.is_connected() and memory_keyring.data == {}


def test_no_secrets_in_source_tree():
    root = Path(__file__).resolve().parents[1] / "obsidian"
    for f in root.rglob("*.py"):
        text = f.read_text(encoding="utf-8")
        assert "GOCSPX-" not in text, f  # Google client secret prefix
        assert "ya29." not in text, f    # Google access token prefix


@pytest.mark.skipif(sys.platform != "win32", reason="Windows registry")
def test_refresh_path_never_hijacks_a_valid_entry(tmp_path):
    from obsidian.integrations.windows import StartupManager, registered_target
    assert registered_target('"C:\\A B\\OBSIDIAN.exe" --minimized') == "C:\\A B\\OBSIDIAN.exe"
    assert registered_target("C:\\x.exe --minimized") == "C:\\x.exe"
    mgr = StartupManager("OBSIDIAN-pytest-refresh")
    real = tmp_path / "OBSIDIAN.exe"
    real.write_bytes(b"MZ")
    try:
        mgr.enable(f'"{real}" --minimized')
        mgr.refresh_path()  # another copy (this test process) is running: entry must stay
        assert mgr.registered_command() == f'"{real}" --minimized'
        real.unlink()  # the registered exe was moved away: entry follows the running copy
        mgr.refresh_path()
        assert str(real) not in mgr.registered_command()
        mgr.disable()
        mgr.refresh_path()  # disabled stays disabled
        assert not mgr.is_enabled()
    finally:
        mgr.disable()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows registry")
def test_startup_registry_roundtrip():
    from obsidian.integrations.windows import StartupManager
    mgr = StartupManager("OBSIDIAN-pytest")
    try:
        mgr.enable('"C:\\fake\\OBSIDIAN.exe" --minimized')
        assert mgr.is_enabled()
        assert mgr.registered_command() == '"C:\\fake\\OBSIDIAN.exe" --minimized'
    finally:
        mgr.disable()
    assert not mgr.is_enabled()
