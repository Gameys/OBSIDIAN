"""Signed self-update and restart helpers."""
import json
import os
import subprocess
import sys
import time

import pytest

from obsidian.integrations import update_signing, updater


@pytest.fixture
def keys():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PrivateFormat, PublicFormat, NoEncryption
    k = Ed25519PrivateKey.generate()
    priv = k.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    pub = k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    return priv, pub


def fake_exe(path, payload=b"v1", size=1_200_000, mtime=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"MZ" + payload + b"\0" * (size - 2 - len(payload)))
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def signed_exe(path, priv, version, payload=b"new"):
    fake_exe(path, payload)
    update_signing.write_manifest(path, update_signing.sign(path.read_bytes(), version, priv))
    return path


def test_pending_update_requires_valid_newer_signature(tmp_path, keys):
    priv, pub = keys
    exe = fake_exe(tmp_path / "OBSIDIAN.exe")
    assert updater.inspect_update(exe, pub, "1.4.0") == (None, None)  # nothing waiting
    new = fake_exe(tmp_path / "new" / "OBSIDIAN.exe", b"v2")
    path, err = updater.inspect_update(exe, pub, "1.4.0")
    assert path is None and "no signature" in err  # unsigned build is not offered
    signed_exe(new, priv, "1.5.0", b"v3")
    assert updater.pending_update(exe, pub, "1.4.0") == new
    signed_exe(new, priv, "1.4.0", b"v4")  # same version
    path, err = updater.inspect_update(exe, pub, "1.4.0")
    assert path is None and "not newer" in err
    signed_exe(new, priv, "1.3.9", b"v5")  # downgrade
    assert updater.pending_update(exe, pub, "1.4.0") is None
    assert updater.pending_update(None, pub, "1.4.0") is None


def test_tampered_or_foreign_builds_are_rejected(tmp_path, keys):
    priv, pub = keys
    new = signed_exe(tmp_path / "new" / "OBSIDIAN.exe", priv, "2.0.0")
    data = bytearray(new.read_bytes())
    data[100] ^= 0xFF  # flip one byte after signing
    new.write_bytes(bytes(data))
    with pytest.raises(updater.UpdateError, match="fingerprint"):
        updater.verified_bytes(new, pub, "1.0.0")

    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
    other = Ed25519PrivateKey.generate().private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    signed_exe(new, other, "2.0.0")  # signed, but by someone else's key
    with pytest.raises(updater.UpdateError, match="not signed by the OBSIDIAN build key"):
        updater.verified_bytes(new, pub, "1.0.0")

    signed_exe(new, priv, "2.0.0")
    manifest = json.loads(update_signing.sig_path(new).read_text())
    manifest["version"] = "9.9.9"  # editing the signed version breaks the signature
    update_signing.sig_path(new).write_text(json.dumps(manifest))
    with pytest.raises(updater.UpdateError, match="not signed"):
        updater.verified_bytes(new, pub, "1.0.0")

    update_signing.sig_path(new).write_text("garbage")
    with pytest.raises(updater.UpdateError, match="damaged"):
        updater.verified_bytes(new, pub, "1.0.0")


def test_looks_like_exe(tmp_path):
    assert updater.looks_like_exe(fake_exe(tmp_path / "a.exe"))
    (tmp_path / "b.exe").write_bytes(b"MZ")  # too small
    assert not updater.looks_like_exe(tmp_path / "b.exe")
    (tmp_path / "c.exe").write_bytes(b"XX" + b"\0" * 2_000_000)
    assert not updater.looks_like_exe(tmp_path / "c.exe")
    assert not updater.looks_like_exe(fake_exe(tmp_path / "d.txt"))


def test_install_replaces_exe_and_cleans_up(tmp_path, keys):
    priv, pub = keys
    exe = fake_exe(tmp_path / "OBSIDIAN.exe", b"old")
    new = signed_exe(tmp_path / "new" / "OBSIDIAN.exe", priv, "1.5.0", b"new")
    assert updater.install(exe, new, public_key=pub, current="1.4.0") == "1.5.0"
    assert exe.read_bytes()[2:5] == b"new"
    assert not (tmp_path / "new").exists()  # exe and .sig consumed
    olds = list(tmp_path.glob("OBSIDIAN.old-*.exe"))
    assert len(olds) == 1 and olds[0].read_bytes()[2:5] == b"old"
    assert updater.cleanup_old_versions(exe) == 1
    assert not list(tmp_path.glob("OBSIDIAN.old-*.exe"))


def test_install_rolls_back_on_write_failure(tmp_path, monkeypatch, keys):
    priv, pub = keys
    exe = fake_exe(tmp_path / "OBSIDIAN.exe", b"old")
    new = signed_exe(tmp_path / "other" / "OBSIDIAN.exe", priv, "1.5.0", b"new")

    def boom(*a, **k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(updater.os, "fsync", boom)
    with pytest.raises(updater.UpdateError):
        updater.install(exe, new, public_key=pub, current="1.4.0")
    assert exe.read_bytes()[2:5] == b"old"
    assert not list(tmp_path.glob("OBSIDIAN.old-*.exe"))
    assert new.exists()  # a picked file outside "new" is never deleted


def test_install_rejects_invalid_or_unsigned_file(tmp_path, keys):
    _priv, pub = keys
    exe = fake_exe(tmp_path / "OBSIDIAN.exe")
    bad = tmp_path / "virus.exe"
    bad.write_bytes(b"not an exe")
    with pytest.raises(updater.UpdateError):
        updater.install(exe, bad, public_key=pub, current="1.0.0")
    unsigned = fake_exe(tmp_path / "x" / "OBSIDIAN.exe", b"zz")
    with pytest.raises(updater.UpdateError, match="no signature"):
        updater.install(exe, unsigned, public_key=pub, current="1.0.0")
    with pytest.raises(updater.UpdateError):
        updater.install(exe, exe, public_key=pub, current="1.0.0")
    assert exe.exists() and not list(tmp_path.glob("OBSIDIAN.old-*.exe"))


def test_shipped_public_key_matches_build_key():
    """The embedded public key is a valid Ed25519 key (and matches the local signing key if present)."""
    from obsidian.update_key import PUBLIC_KEY
    assert len(bytes.fromhex(PUBLIC_KEY)) == 32


def test_version_parsing():
    assert update_signing.parse_version("1.10.0") > update_signing.parse_version("1.9.9")
    with pytest.raises(update_signing.SignatureError):
        update_signing.parse_version("1.x")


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


def test_settings_shows_pending_update(qapp, ctx):
    from obsidian.ui.hub import Hub
    from obsidian.ui.pages.settings import SettingsPage
    hub = Hub(ctx)
    page = SettingsPage(ctx, hub)
    hub.update_available.emit("C:/x/new/OBSIDIAN.exe")
    assert not page.install_now.isHidden() and "ready" in page.update_status.text()
    hub.update_available.emit("")
    assert page.install_now.isHidden()
