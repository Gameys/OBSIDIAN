"""Self-restart and in-place update of the packaged OBSIDIAN.exe.

Windows lets a running exe be *renamed* (not overwritten), so an update renames the running
OBSIDIAN.exe to OBSIDIAN.old-<n>.exe, copies the new build into place and restarts. Leftover
.old files are removed on the next launch.
"""
from __future__ import annotations

import ctypes
import logging
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from obsidian.config import is_frozen, source_interpreter, source_launcher

log = logging.getLogger(__name__)

UPDATE_FOLDER = "new"          # builds dropped here next to the exe are picked up automatically
MIN_EXE_BYTES = 1_000_000
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200


class UpdateError(RuntimeError):
    """User-presentable update failure."""


def current_exe() -> Path | None:
    return Path(sys.executable).resolve() if is_frozen() else None


def looks_like_exe(path: Path) -> bool:
    try:
        if path.suffix.lower() != ".exe" or path.stat().st_size < MIN_EXE_BYTES:
            return False
        with open(path, "rb") as f:
            return f.read(2) == b"MZ"
    except OSError:
        return False


def pending_update(exe: Path | None) -> Path | None:
    """A newer build waiting in <exe folder>\\new\\, if any."""
    if exe is None or not exe.exists():
        return None
    candidate = exe.parent / UPDATE_FOLDER / exe.name
    try:
        if (candidate.is_file() and looks_like_exe(candidate)
                and candidate.stat().st_mtime > exe.stat().st_mtime + 1):
            return candidate
    except OSError:
        pass
    return None


def install(exe: Path, new: Path, remove_source: bool = True) -> None:
    """Replace ``exe`` with ``new``. The running process keeps working until it restarts."""
    if not looks_like_exe(new):
        raise UpdateError("That file is not a valid OBSIDIAN.exe build.")
    if new.resolve() == exe.resolve():
        raise UpdateError("That is the version that is already running.")
    backup = exe.with_name(f"{exe.stem}.old-{int(time.time() * 1000)}.exe")
    try:
        exe.rename(backup)
    except OSError as exc:
        raise UpdateError(f"Could not prepare the update ({exc.strerror or exc}).") from None
    try:
        shutil.copy2(new, exe)
    except OSError as exc:
        try:
            if exe.exists():
                exe.unlink()
            backup.rename(exe)
        except OSError:
            log.exception("Rollback after failed update also failed")
        raise UpdateError(f"Could not copy the new version ({exc.strerror or exc}).") from None
    log.info("Installed update from %s", new)
    if remove_source and new.parent.name.lower() == UPDATE_FOLDER:
        try:
            new.unlink()
            if not any(new.parent.iterdir()):
                new.parent.rmdir()
        except OSError:
            pass


def cleanup_old_versions(exe: Path | None) -> int:
    if exe is None:
        return 0
    removed = 0
    for old in exe.parent.glob(f"{exe.stem}.old-*.exe"):
        try:
            old.unlink()
            removed += 1
        except OSError:
            pass  # still running or locked; try again next launch
    return removed


def restart_command() -> list[str]:
    if is_frozen():
        base = [sys.executable]
    else:
        base = [str(source_interpreter()), str(source_launcher())]
    return base + ["--wait-pid", str(os.getpid()), "--restarted"]


def spawn_restart() -> None:
    """Start a fresh OBSIDIAN that waits for this process to exit before it opens."""
    env = os.environ.copy()
    # Make a PyInstaller one-file child unpack its own copy instead of reusing ours.
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    for key in [k for k in env if k.startswith("_PYI") or k == "_MEIPASS2"]:
        env.pop(key, None)
    flags = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    subprocess.Popen(restart_command(), env=env, close_fds=True, creationflags=flags,
                     cwd=str(Path(restart_command()[0]).parent))
    log.info("Restart scheduled")


def wait_for_pid(pid: int, timeout_ms: int = 20_000) -> None:
    """Block until process ``pid`` exits (used by the restarted instance)."""
    if sys.platform != "win32" or pid <= 0:
        return
    synchronize = 0x00100000
    handle = ctypes.windll.kernel32.OpenProcess(synchronize, False, pid)
    if not handle:
        return  # already gone
    try:
        ctypes.windll.kernel32.WaitForSingleObject(handle, timeout_ms)
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)
