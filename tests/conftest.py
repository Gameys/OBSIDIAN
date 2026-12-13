import os
import sys
from pathlib import Path

import keyring
import pytest
from keyring.backend import KeyringBackend

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class MemoryKeyring(KeyringBackend):
    """In-memory keyring so tests never touch the real Windows Credential Manager."""
    priority = 1

    def __init__(self):
        super().__init__()
        self.data: dict[tuple[str, str], str] = {}

    def get_password(self, service, username):
        return self.data.get((service, username))

    def set_password(self, service, username, password):
        if len(password.encode("utf-16-le")) > 2560:
            raise keyring.errors.PasswordSetError("blob too large")  # mimic Windows limit
        self.data[(service, username)] = password

    def delete_password(self, service, username):
        if (service, username) not in self.data:
            raise keyring.errors.PasswordDeleteError("missing")
        del self.data[(service, username)]


@pytest.fixture(autouse=True)
def memory_keyring(tmp_path, monkeypatch):
    backend = MemoryKeyring()
    previous = keyring.get_keyring()
    keyring.set_keyring(backend)
    monkeypatch.setenv("OBSIDIAN_DATA_DIR", str(tmp_path / "data"))
    yield backend
    keyring.set_keyring(previous)


class FakeStartup:
    def __init__(self):
        self.enabled = False

    def is_enabled(self):
        return self.enabled

    def set_enabled(self, value):
        self.enabled = bool(value)

    def enable(self, command=None):
        self.enabled = True

    def disable(self):
        self.enabled = False

    def refresh_path(self):
        pass


@pytest.fixture(scope="session")
def qapp():
    """One themed QApplication for every Qt test (style must be set before any widget exists)."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from obsidian.ui import theme
    theme.apply(app)
    return app


@pytest.fixture
def ctx(tmp_path):
    from obsidian.context import build_context
    from obsidian.integrations.secure_store import SecureStore
    context = build_context(tmp_path / "test.db", SecureStore("OBSIDIAN-test"), FakeStartup())
    yield context
    context.close()


class FakeMediaWatcher:
    """Stands in for Windows' media sessions: tests push states and read the commands sent."""

    def __init__(self, on_change, wanted):
        self.on_change = on_change
        self.wanted = wanted
        self.started = False
        self.commands = []

    def start(self):
        self.started = True
        return True

    def stop(self):
        self.started = False

    def poke(self):
        pass

    def command(self, name):
        self.commands.append(name)


@pytest.fixture(autouse=True)
def music_hub():
    """Never touch the real media sessions (or the user's music) from tests."""
    from obsidian.ui import music
    hub = music.MusicHub(watcher_factory=FakeMediaWatcher, available=True)
    music.set_music_hub(hub)
    yield hub
    music.set_music_hub(None)


@pytest.fixture(autouse=True)
def _silent_sounds(monkeypatch):
    """Tests never play sounds on the user's speakers, and start with no chime in progress."""
    from obsidian.ui import sounds
    monkeypatch.setattr(sounds, "_play", lambda name, loop=False, beep_if_missing=False: True)
    monkeypatch.setattr(sounds, "_stop", lambda: None)
    monkeypatch.setattr(sounds, "_last_chime", 0.0)
    monkeypatch.setattr(sounds, "_looping", False)
