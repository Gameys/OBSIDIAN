"""Self-update and restart helpers."""
import os
import subprocess
import sys
import time

import pytest

from obsidian.integrations import updater


def fake_exe(path, payload=b"v1", size=1_200_000, mtime=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"MZ" + payload + b"\0" * (size - 2 - len(payload)))
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def test_pending_update_detection(tmp_path):
    exe = fake_exe(tmp_path / "OBSIDIAN.exe", mtime=time.time() - 100)
    assert updater.pending_update(exe) is None
    new = fake_exe(tmp_path / "new" / "OBSIDIAN.exe", b"v2")
    assert updater.pending_update(exe) == new
    os.utime(new, (time.time() - 1000, time.time() - 1000))  # older build is ignored
    assert updater.pending_update(exe) is None
    assert updater.pending_update(None) is None


def test_looks_like_exe(tmp_path):
    assert updater.looks_like_exe(fake_exe(tmp_path / "a.exe"))
    (tmp_path / "b.exe").write_bytes(b"MZ")  # too small
    assert not updater.looks_like_exe(tmp_path / "b.exe")
    (tmp_path / "c.exe").write_bytes(b"XX" + b"\0" * 2_000_000)
    assert not updater.looks_like_exe(tmp_path / "c.exe")
    assert not updater.looks_like_exe(fake_exe(tmp_path / "d.txt"))


def test_install_replaces_exe_and_cleans_up(tmp_path):
    exe = fake_exe(tmp_path / "OBSIDIAN.exe", b"old", mtime=time.time() - 100)
    new = fake_exe(tmp_path / "new" / "OBSIDIAN.exe", b"new")
    updater.install(exe, new)
    assert exe.read_bytes()[2:5] == b"new"
    assert not (tmp_path / "new").exists()  # consumed
    olds = list(tmp_path.glob("OBSIDIAN.old-*.exe"))
    assert len(olds) == 1 and olds[0].read_bytes()[2:5] == b"old"
    assert updater.cleanup_old_versions(exe) == 1
    assert not list(tmp_path.glob("OBSIDIAN.old-*.exe"))


def test_install_rolls_back_on_copy_failure(tmp_path, monkeypatch):
    exe = fake_exe(tmp_path / "OBSIDIAN.exe", b"old")
    new = fake_exe(tmp_path / "other" / "OBSIDIAN.exe", b"new")

    def boom(*a, **k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(updater.shutil, "copy2", boom)
    with pytest.raises(updater.UpdateError):
        updater.install(exe, new)
    assert exe.read_bytes()[2:5] == b"old"
    assert not list(tmp_path.glob("OBSIDIAN.old-*.exe"))
    assert new.exists()  # a picked file outside "new" is never deleted


def test_install_rejects_invalid_file(tmp_path):
    exe = fake_exe(tmp_path / "OBSIDIAN.exe")
    bad = tmp_path / "virus.exe"
    bad.write_bytes(b"not an exe")
    with pytest.raises(updater.UpdateError):
        updater.install(exe, bad)
    with pytest.raises(updater.UpdateError):
        updater.install(exe, exe)
    assert exe.exists()


def test_restart_command_waits_for_this_process():
    cmd = updater.restart_command()
    assert cmd[-3:] == ["--wait-pid", str(os.getpid()), "--restarted"]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows process API")
def test_wait_for_pid():
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1.2)"])
    t0 = time.monotonic()
    updater.wait_for_pid(p.pid, 10_000)
    assert 0.8 < time.monotonic() - t0 < 8
    p.wait()
    t0 = time.monotonic()
    updater.wait_for_pid(p.pid, 10_000)  # already exited: returns immediately
    assert time.monotonic() - t0 < 1


def test_settings_shows_pending_update(qapp_upd, ctx):
    from obsidian.ui.hub import Hub
    from obsidian.ui.pages.settings import SettingsPage
    hub = Hub(ctx)
    page = SettingsPage(ctx, hub)
    hub.update_available.emit("C:/x/new/OBSIDIAN.exe")
    assert not page.install_now.isHidden() and "ready" in page.update_status.text()
    hub.update_available.emit("")
    assert page.install_now.isHidden()


@pytest.fixture
def qapp_upd():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])
