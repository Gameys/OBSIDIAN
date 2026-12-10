"""Where startup time goes: seconds since the launcher process started, per milestone.

The single-file exe starts as a small launcher that unpacks the app and then starts Python in a
child process, so the launcher's creation time is the moment you double-clicked.
"""
from __future__ import annotations

import ctypes
import os
import sys
import time

_marks: list[tuple[str, float]] = []


def _process_created(pid: int | None = None) -> float | None:
    """Creation time of a process as a time.time() value (Windows only)."""
    if sys.platform != "win32":
        return None
    try:
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)  # private copy: our argtypes stay local
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k32.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(ctypes.c_ulonglong),) * 4
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = k32.GetCurrentProcess() if pid is None else k32.OpenProcess(0x1000, False, pid)
        if not handle:
            return None
        times = [ctypes.c_ulonglong() for _ in range(4)]
        ok = k32.GetProcessTimes(handle, *(ctypes.byref(t) for t in times))
        if pid is not None:
            k32.CloseHandle(handle)
        if not ok:
            return None
        return times[0].value / 1e7 - 11644473600  # FILETIME (100 ns since 1601) → Unix seconds
    except (AttributeError, OSError):
        return None


def _origin() -> float:
    own = _process_created()
    if own is None:
        return _marks[0][1] if _marks else time.time()
    if getattr(sys, "frozen", False):  # include the launcher that unpacked us
        parent = _process_created(os.getppid())
        if parent is not None and 0 <= own - parent < 120:
            return parent
    return own


def mark(name: str) -> None:
    _marks.append((name, time.time()))


def summary() -> str:
    """e.g. 'launcher→python 1.42s, qt 1.71s, db 1.90s, window 2.38s, shown 2.61s'."""
    if not _marks:
        return ""
    origin = _origin()
    return ", ".join(f"{name} {t - origin:.2f}s" for name, t in _marks)
