"""Application bootstrap."""
from __future__ import annotations

import argparse
import getpass
import hashlib
import logging
import sys
import traceback
from logging.handlers import RotatingFileHandler

from obsidian import APP_NAME, __version__, config

log = logging.getLogger("obsidian")


def setup_logging() -> None:
    log_file = config.log_dir() / "obsidian.log"
    # A windowed (no console) exe has no stdout/stderr; route them to a file so nothing crashes.
    if sys.stdout is None or sys.stderr is None:
        stream = open(config.log_dir() / "stderr.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stdout = sys.stdout or stream
        sys.stderr = sys.stderr or stream
    handlers: list[logging.Handler] = [RotatingFileHandler(log_file, maxBytes=1_000_000, backupCount=3,
                                                           encoding="utf-8")]
    if not config.is_frozen():
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # Third-party HTTP/OAuth libraries can log URLs containing tokens at DEBUG; keep them quiet.
    for noisy in ("urllib3", "requests_oauthlib", "oauthlib", "google", "google_auth_oauthlib", "caldav",
                  "niquests"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    def excepthook(exc_type, exc, tb):
        log.critical("Unhandled exception:\n%s", "".join(traceback.format_exception(exc_type, exc, tb)))
    sys.excepthook = excepthook


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog=APP_NAME, add_help=True)
    p.add_argument("--minimized", action="store_true", help="started by Windows at sign-in")
    p.add_argument("--smoke-test", type=float, metavar="SECONDS",
                   help="diagnostics: start, write a report to the data folder and quit after SECONDS")
    p.add_argument("--screenshot", metavar="PNG", help="diagnostics: save a screenshot of the window")
    p.add_argument("--page", default="dashboard", help="diagnostics: page to open")
    p.add_argument("--widget", action="store_true", help="also show the desktop widget for this session")
    p.add_argument("--wait-pid", type=int, default=0, help=argparse.SUPPRESS)
    p.add_argument("--restarted", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--smoke-update", action="store_true", help=argparse.SUPPRESS)  # diagnostics
    p.add_argument("--widget-screenshot", metavar="PNG", help="diagnostics: save a screenshot of the widget")
    args, _unknown = p.parse_known_args(argv)
    return args


def self_check() -> str:
    """Diagnostics for packaged builds: secure storage, bundled integrations and TLS."""
    results = []
    try:
        import keyring

        from obsidian.integrations.secure_store import SecureStore
        store = SecureStore("OBSIDIAN-selftest")
        store.set("probe", "x" * 1500)
        ok = store.get("probe") == "x" * 1500
        store.delete("probe")
        ok = ok and store.get("probe") is None
        results.append(f"keyring={'ok' if ok else 'FAIL'}:{type(keyring.get_keyring()).__name__}")
    except Exception as exc:
        results.append(f"keyring=FAIL:{type(exc).__name__}")
    try:
        import caldav  # noqa: F401
        import google_auth_oauthlib.flow  # noqa: F401
        import icalendar  # noqa: F401
        results.append("integrations=ok")
    except Exception as exc:
        results.append(f"integrations=FAIL:{type(exc).__name__}")
    try:  # Music widget: Windows media controls (read-only: count the sessions)
        import asyncio

        from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as M
        from winrt.windows.storage.streams import Buffer  # noqa: F401  (album art)

        async def _count() -> int:
            return len((await M.request_async()).get_sessions())
        results.append(f"media=ok:{asyncio.run(_count())}")
    except Exception as exc:
        results.append(f"media=FAIL:{type(exc).__name__}")
    try:
        import requests
        r = requests.get("https://www.googleapis.com/discovery/v1/apis?name=calendar&preferred=true", timeout=8)
        results.append(f"tls=ok:{r.status_code}")
    except Exception as exc:
        results.append(f"tls=FAIL:{type(exc).__name__}")
    return " ".join(results)


def _offer_fresh_start(reason: str) -> bool:
    """The encrypted database can't be unlocked. Never delete it: set it aside if the user agrees."""
    import time

    from PySide6.QtWidgets import QMessageBox

    path = config.db_path()
    box = QMessageBox()
    box.setWindowTitle(APP_NAME)
    box.setIcon(QMessageBox.Icon.Warning)
    box.setText("OBSIDIAN can't unlock your saved data.")
    box.setInformativeText(
        f"{reason}\n\nThis can happen after Windows credentials are reset. Your data file is kept; "
        "“Start fresh” renames it and creates a new, empty one.")
    fresh = box.addButton("Start fresh", QMessageBox.ButtonRole.AcceptRole)
    box.addButton("Quit", QMessageBox.ButtonRole.RejectRole)
    box.exec()
    if box.clickedButton() is not fresh:
        return False
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for suffix in ("", "-wal", "-shm"):
        f = path.with_name(path.name + suffix)
        if f.exists():
            f.replace(path.with_name(f"obsidian.locked-{stamp}.db{suffix}"))
    log.warning("Locked database set aside; starting fresh")
    return True


def _instance_key() -> str:
    try:
        user = getpass.getuser()
    except Exception:
        user = "user"
    # Scoped to the data folder: copies using different data never hand off to each other.
    scope = f"{user}|{str(config.data_dir()).lower()}"
    return f"{APP_NAME}-{hashlib.sha1(scope.encode()).hexdigest()[:12]}"


def main(argv: list[str] | None = None) -> int:
    from obsidian import startup_timing
    startup_timing.mark("python")
    args = parse_args(sys.argv[1:] if argv is None else argv)
    setup_logging()
    log.info("Starting %s %s (frozen=%s)", APP_NAME, __version__, config.is_frozen())
    from obsidian.integrations import updater
    if args.wait_pid:
        updater.wait_for_pid(args.wait_pid)  # restart: let the previous instance finish closing
    updater.cleanup_old_versions(updater.current_exe())

    from PySide6.QtCore import QTimer
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from PySide6.QtWidgets import QApplication, QSystemTrayIcon

    from obsidian.integrations.windows import set_app_user_model_id

    set_app_user_model_id()
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setQuitOnLastWindowClosed(False)
    startup_timing.mark("qt")

    # Single instance: if OBSIDIAN is already running, ask it to show itself and exit.
    key = _instance_key()
    if not args.smoke_test:
        probe = QLocalSocket()
        probe.connectToServer(key)
        if probe.waitForConnected(400):
            probe.write(b"show")
            probe.flush()
            probe.waitForBytesWritten(400)
            probe.disconnectFromServer()
            log.info("Another instance is running; activated it")
            return 0
    server = QLocalServer()
    if not args.smoke_test:
        QLocalServer.removeServer(key)
        server.listen(key)

    from obsidian.context import build_context
    from obsidian.storage.db import DatabaseKeyError, is_plaintext
    from obsidian.ui import branding, privacy, theme

    theme.apply(app)  # default look for anything shown before settings load
    try:
        ctx = build_context()
    except DatabaseKeyError as exc:
        log.error("Database locked: %s", exc)
        if not _offer_fresh_start(str(exc)):
            return 2
        ctx = build_context()
    startup_timing.mark("db")
    # Personalisation must be active before UI modules are imported (some read colours at import).
    theme.configure(ctx.settings.get("theme_preset"), ctx.settings.get("theme_overrides"))
    branding.configure(ctx.settings)
    privacy.configure(ctx.settings)
    theme.apply(app)
    app.setApplicationDisplayName(branding.NAME)
    app.setWindowIcon(branding.app_icon())

    from obsidian.ui.hub import Hub
    from obsidian.ui.main_window import MainWindow
    if not args.smoke_test:
        try:
            ctx.startup.refresh_path()
        except OSError:
            log.warning("Could not refresh startup entry")
    hub = Hub(ctx)
    win = MainWindow(ctx, hub)
    startup_timing.mark("window")
    if args.page:
        win.navigate(args.page)
    server.newConnection.connect(lambda: (server.nextPendingConnection(), win.show_and_raise()))
    if not args.smoke_test:  # local pipe for TopBar: focus timer, pep talk, today's numbers
        from obsidian.ui.bar_bridge import BarBridge
        win.bar_bridge = BarBridge(ctx, hub, win, win.page_widgets["dashboard"].pep, parent=win)

    start_hidden = (args.minimized and ctx.settings.get("start_minimized") and not ctx.first_run
                    and QSystemTrayIcon.isSystemTrayAvailable())
    if not start_hidden:
        win.show_and_raise()
    if ctx.settings.get("widget_enabled") or args.widget:
        win.set_widget_visible(True)
    previous = ctx.settings.get("last_run_version")
    if previous and previous != __version__:
        win.toast.show_message(f"OBSIDIAN updated to version {__version__}", "success", 5000)
    elif args.restarted:
        win.toast.show_message("OBSIDIAN restarted", "success")
    ctx.settings.set("last_run_version", __version__)
    hub.sync.start()

    def _shown() -> None:  # runs once the event loop has painted the first frame
        startup_timing.mark("shown")
        log.info("Startup timing: %s", startup_timing.summary())
    QTimer.singleShot(0, _shown)

    if args.smoke_test:
        def finish() -> None:
            if args.screenshot:
                win.grab().save(args.screenshot)
            if args.widget_screenshot and win.widget.isVisible():
                win.widget.grab().save(args.widget_screenshot)
            report = config.data_dir() / "smoke-test.txt"
            report.write_text(
                f"ok version={__version__} frozen={config.is_frozen()} visible={win.isVisible()} "
                f"page={win.current_page()} tray={win.tray is not None} widget={win.widget.isVisible()} "
                f"font={theme.FONT_FAMILY} db={ctx.db.path} schema={ctx.db.schema_version} "
                f"encrypted={ctx.db.encrypted and not is_plaintext(ctx.db.path)} "
                f"sync={hub.sync.state} {self_check()} launch=[{config.launch_command(True)}] "
                f"startup=[{startup_timing.summary()}]\n",
                encoding="utf-8")
            if args.smoke_update and win.check_for_update():
                win.install_pending_update()  # installs, then restarts into the new build
                return
            win.quit()
        QTimer.singleShot(int(args.smoke_test * 1000), finish)

    code = app.exec()
    ctx.close()
    log.info("Exited with code %s", code)
    return code
