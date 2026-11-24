"""Filesystem locations and runtime environment helpers."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from obsidian import APP_NAME

PACKAGE_DIR = Path(__file__).resolve().parent


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_path(*parts: str) -> Path:
    """Path to a bundled resource, valid both from source and from the PyInstaller exe."""
    if is_frozen():
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "obsidian"
    else:
        base = PACKAGE_DIR
    return base.joinpath(*parts)


def data_dir() -> Path:
    """Per-user persistent data directory (%LOCALAPPDATA%\\OBSIDIAN).

    ``OBSIDIAN_DATA_DIR`` overrides it (used by tests and portable setups).
    """
    override = os.environ.get("OBSIDIAN_DATA_DIR")
    if override:
        path = Path(override)
    else:
        root = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        path = Path(root) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def db_path() -> Path:
    return data_dir() / "obsidian.db"


def log_dir() -> Path:
    path = data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def launch_command(minimized: bool = True) -> str:
    """Command line Windows should run at login to start OBSIDIAN."""
    flag = " --minimized" if minimized else ""
    if is_frozen():
        return f'"{sys.executable}"{flag}'
    # Running from source: use pythonw so no console window appears.
    return f'"{source_interpreter()}" "{source_launcher()}"{flag}'


def source_interpreter() -> Path:
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    return pythonw if pythonw.exists() else exe


def source_launcher() -> Path:
    return PACKAGE_DIR.parent / "run_obsidian.pyw"
