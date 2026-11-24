"""Windows shell integration: run-at-login, desktop shortcut, dark title bar, AppUserModelID."""
from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
from pathlib import Path

from obsidian import APP_NAME
from obsidian.config import is_frozen, launch_command, resource_path, source_interpreter, source_launcher

log = logging.getLogger(__name__)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
IS_WINDOWS = sys.platform == "win32"
CREATE_NO_WINDOW = 0x08000000


class StartupManager:
    """Manages the HKCU Run entry. No admin rights required."""

    def __init__(self, value_name: str = APP_NAME) -> None:
        self.value_name = value_name

    def is_enabled(self) -> bool:
        if not IS_WINDOWS:
            return False
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                winreg.QueryValueEx(key, self.value_name)
                return True
        except FileNotFoundError:
            return False
        except OSError:
            return False

    def registered_command(self) -> str | None:
        if not IS_WINDOWS:
            return None
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                return str(winreg.QueryValueEx(key, self.value_name)[0])
        except OSError:
            return None

    def enable(self, command: str | None = None) -> None:
        if not IS_WINDOWS:
            return
        import winreg
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, self.value_name, 0, winreg.REG_SZ, command or launch_command(True))
        log.info("Startup with Windows enabled")

    def disable(self) -> None:
        if not IS_WINDOWS:
            return
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, self.value_name)
        except FileNotFoundError:
            pass
        log.info("Startup with Windows disabled")

    def set_enabled(self, enabled: bool) -> None:
        self.enable() if enabled else self.disable()

    def refresh_path(self) -> None:
        """If the registered exe was moved or deleted, point the entry at this copy.

        A second copy running from another folder never takes over a valid entry.
        """
        command = self.registered_command()
        if not command or command == launch_command(True):
            return
        target = registered_target(command)
        if target is None or not Path(target).exists():
            self.enable()


def registered_target(command: str) -> str | None:
    """The executable path from a Run-key command line."""
    command = command.strip()
    if command.startswith('"'):
        end = command.find('"', 1)
        return command[1:end] if end > 1 else None
    return command.split(" ", 1)[0] or None


def desktop_dir() -> Path:
    if IS_WINDOWS:
        buf = ctypes.create_unicode_buffer(260)
        # CSIDL_DESKTOPDIRECTORY = 0x10 — respects OneDrive-redirected desktops.
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf) == 0:
            return Path(buf.value)
    return Path.home() / "Desktop"


def _display_name() -> str:
    try:
        from obsidian.ui import branding
        return branding.NAME
    except ImportError:
        return APP_NAME


def shortcut_path(name: str | None = None) -> Path:
    return desktop_dir() / f"{name or _display_name()}.lnk"


def create_desktop_shortcut(name: str | None = None, icon: str | None = None,
                            desktop: Path | None = None) -> Path:
    """Create (or refresh) "<display name>.lnk" on the desktop via the WScript.Shell COM object.

    ``icon`` is an .ico file to show instead of the exe's built-in icon (custom logo).
    """
    if not IS_WINDOWS:
        raise OSError("Desktop shortcuts are only supported on Windows.")
    name = name or _display_name()
    link = (desktop / f"{name}.lnk") if desktop else shortcut_path(name)
    if icon is None:
        try:
            from obsidian.ui import branding
            icon = branding.shortcut_icon()
        except ImportError:
            icon = None
    if is_frozen():
        target, args = sys.executable, ""
        workdir = str(Path(sys.executable).parent)
        icon = icon or sys.executable
    else:
        target = str(source_interpreter())
        args = f'"{source_launcher()}"'
        workdir = str(source_launcher().parent)
        icon = icon or str(resource_path("assets", "obsidian.ico"))

    def q(s: str) -> str:  # PowerShell single-quote escaping
        return "'" + s.replace("'", "''") + "'"

    script = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut(" + q(str(link)) + ");"
        f"$s.TargetPath={q(target)};$s.Arguments={q(args)};$s.WorkingDirectory={q(workdir)};"
        f"$s.IconLocation={q(icon)};$s.Description={q(name + ' productivity dashboard')};$s.Save()"
    )
    subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
        check=True, capture_output=True, timeout=30, creationflags=CREATE_NO_WINDOW,
    )
    if not link.exists():
        raise OSError("Shortcut was not created.")
    return link


def set_app_user_model_id() -> None:
    """Groups the taskbar button under OBSIDIAN's own icon instead of python.exe."""
    if IS_WINDOWS:
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Obsidian.Dashboard.1")
        except (AttributeError, OSError):
            pass


def apply_dark_title_bar(hwnd: int, caption_rgb: tuple[int, int, int] = (9, 10, 12), dark: bool = True,
                         text_rgb: tuple[int, int, int] = (242, 243, 245),
                         border_rgb: tuple[int, int, int] = (36, 40, 50)) -> None:
    """Colour-matched native title bar on Windows 10 (20H1+) and 11 (dark or light themes)."""
    if not IS_WINDOWS or not hwnd:
        return

    def colorref(rgb: tuple[int, int, int]) -> ctypes.c_int:
        r, g, b = rgb
        return ctypes.c_int(r | (g << 8) | (b << 16))  # COLORREF 0x00BBGGRR

    try:
        dwm = ctypes.windll.dwmapi
        mode = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (new, old)
            if dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(mode), ctypes.sizeof(mode)) == 0:
                break
        for attr, rgb in ((35, caption_rgb), (34, border_rgb), (36, text_rgb)):  # caption, border, text
            value = colorref(rgb)
            dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(value), ctypes.sizeof(value))
    except (AttributeError, OSError):
        pass


def open_url(url: str) -> None:
    if url.startswith(("https://", "http://")):
        os.startfile(url) if IS_WINDOWS else None  # noqa: S606 — only http(s) URLs
