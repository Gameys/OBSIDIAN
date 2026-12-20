"""Render every page with demo data to PNG files for visual inspection.

Uses a temporary database and an in-memory keyring — never touches real user data or credentials.
    python tools/ui_screens.py OUTPUT_DIR
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def seed(ctx) -> None:
    from obsidian.core.models import CalendarEvent, CalendarInfo
    from obsidian.core.timeutil import local_midnight, local_today, now_utc
    from obsidian.storage.repositories import CalendarRepository, FocusRepository

    today = local_today()
    t = ctx.tasks
    a = t.create("Review Q4 roadmap with design", priority=2, due=today, notes="Bring the latest metrics deck")
    t.create("Reply to partnership email", priority=1, due=today)
    t.create("Book flights for Lisbon offsite", priority=3, due=today - timedelta(days=1))
    t.create("Refactor sync retry logic", priority=1, due=today + timedelta(days=3))
    t.create("Read 'Deep Work' chapter 4", priority=0)
    done = t.create("Prepare weekly update", priority=2, due=today)
    t.set_completed(done.id, True)
    t.set_completed(t.create("Expense report", priority=1).id, True)
    _ = a

    g = ctx.goals
    p = g.add("Ship the calendar sync release", primary=True)
    g.add("45 minutes of focused reading")
    g.set_completed(g.add("Plan tomorrow before 6pm").id, True)
    for i in range(1, 22):
        day = today - timedelta(days=i)
        n = 1 + (i % 3)
        for j in range(n):
            goal = g.add(["Write proposal", "Gym session", "Inbox zero", "Design review"][j % 4], day=day)
            if (i + j) % 4 != 0:
                g.set_completed(goal.id, True)
    _ = p

    fr = FocusRepository(ctx.db)
    now = now_utc()
    for i in range(0, 40):
        day = today - timedelta(days=i)
        sessions = [0, 3, 4, 2, 5, 3, 1, 0, 4, 6][i % 10] if i else 2
        for s in range(sessions):
            fr.add("focus", now - timedelta(days=i, hours=s + 1), now - timedelta(days=i, hours=s), 1500,
                   1500 if s % 4 != 3 else 900, s % 4 != 3, day)
    for i in range(1, 14):
        if i % 3:
            done = t.create(f"Archived task {i}")
            t.repo.set_completed(done.id, True, now - timedelta(days=i))

    if ctx.labels is not None:  # spread the demo focus sessions over a few labels
        ids = [ctx.labels.create(n, c).id for n, c in (("Math", "#3FA9F5"), ("Coding", "#7FB59A"),
                                                         ("Reading", "#E39AC2"))]
        ctx.db.execute("UPDATE focus_sessions SET label_id = CASE id % 4 WHEN 0 THEN NULL WHEN 1 THEN ? "
                       "WHEN 2 THEN ? ELSE ? END WHERE kind = 'focus'", tuple(ids))
        ctx.labels.select(ids[1])

    if ctx.ratings is not None:
        for i, score in enumerate((8, 6, 7, 4, 9, 7)):
            ctx.ratings.rate(today - timedelta(days=i), score)
    if ctx.notes is not None:
        for title, body in (
            ("Books to read", "Deep Work\nThe Pragmatic Programmer\nFour Thousand Weeks"),
            ("", "Ask Alex about the Q4 budget before Thursday"),
            ("Lisbon offsite", "Flights: Tuesday morning\nHotel near Cais do Sodré\n\nPack: charger, passport, "
                               "running shoes"),
            ("Sync release ideas", "What went well\n- Offline cache held up all week\n- Retry logic is finally "
                                   "boring\n\nNext\n- Show which calendar failed, not just that one did\n"
                                   "- Let people pause syncing on battery\n\nQuestion for the team: do we still "
                                   "need the old importer?"),
        ):
            n = ctx.notes.create(title, body)
            if title == "Books to read":
                ctx.notes.set_pinned(n.id, True)
                ctx.notes.set_stars(n.id, 4)
            elif title == "Lisbon offsite":
                ctx.notes.set_stars(n.id, 2, "#6FA8FF")
            elif title == "Sync release ideas":
                ctx.notes.set_stars(n.id, 5, "#F08DBB")
                ctx.notes.save(n.id, title, body, [
                    (body.index(text), len(text), color) for text, color in
                    (("What went well", "#7FC88F"), ("finally boring", "#E8C76A"), ("Next", "#6FA8FF"),
                     ("do we still need the old importer?", "#F07178"))])

    cr = CalendarRepository(ctx.db)
    cals = [CalendarInfo("google", "me@example.com", "Work", "#8FA6C8", True, "me@example.com"),
            CalendarInfo("google", "personal", "Personal", "#7FB59A", True, "me@example.com"),
            CalendarInfo("google", "holidays", "Holidays", "#C3A57A", False, "me@example.com")]
    cr.upsert_calendars("google", cals)
    base = now.replace(minute=0, second=0)
    evs = {
        "me@example.com": [("Design sync", 1, 45), ("1:1 with Alex", 3, 30), ("Roadmap review", 26, 60),
                           ("Customer call — Northwind", 50, 45), ("Sprint planning", 74, 90)],
        "personal": [("Gym", 6, 60), ("Dinner with Sam", 30, 120)],
    }
    for cal_id, items in evs.items():
        out = [CalendarEvent("google", cal_id, f"{cal_id}{i}", title, base + timedelta(hours=h),
                             base + timedelta(hours=h, minutes=m), location="Room 4" if i == 0 else "")
               for i, (title, h, m) in enumerate(items)]
        if cal_id == "personal":
            d = today + timedelta(days=2)
            out.append(CalendarEvent("google", cal_id, "allday", "Mum's birthday", local_midnight(d),
                                     local_midnight(d + timedelta(days=1)), all_day=True))
        cr.replace_events("google", cal_id, "2000-01-01T00:00:00Z", "2100-01-01T00:00:00Z", out)
    cr.record_sync("google", success=True)


def main(out_dir: str) -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    tmp = tempfile.mkdtemp(prefix="obsidian-ui-")
    os.environ["OBSIDIAN_DATA_DIR"] = tmp
    import keyring
    from tests.conftest import FakeStartup, MemoryKeyring
    keyring.set_keyring(MemoryKeyring())

    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from obsidian.context import build_context
    from obsidian.integrations.secure_store import SecureStore
    from obsidian.ui import branding, theme
    # Optional personalisation for screenshots: OBS_PRESET, OBS_ACCENT, OBS_NAME, OBS_LOGO
    overrides = {"ACCENT": os.environ["OBS_ACCENT"]} if os.environ.get("OBS_ACCENT") else {}
    theme.configure(os.environ.get("OBS_PRESET"), overrides)
    if os.environ.get("OBS_NAME"):
        branding.NAME = os.environ["OBS_NAME"]
    if os.environ.get("OBS_LOGO"):
        branding.save_logo(branding.load_logo_image(os.environ["OBS_LOGO"]))
        branding.CUSTOM_LOGO = True
    from obsidian.ui.hub import Hub
    from obsidian.ui.main_window import MainWindow

    theme.apply(app)
    # A made-up song: never whatever is really playing on this PC.
    import time
    from obsidian.integrations.media_session import APPLE_MUSIC_AUMID, PLAYING, NowPlaying
    from obsidian.ui import music
    from tests.conftest import FakeMediaWatcher
    player = music.MusicHub(watcher_factory=FakeMediaWatcher, available=True)
    player.state = NowPlaying(app_id=APPLE_MUSIC_AUMID, title="Golden Hour", artist="Demo Artist",
                              album="Sunset Sessions", status=PLAYING, position=83, duration=211,
                              sampled_at=time.monotonic(), can_prev=True, can_next=True, can_toggle=True)
    music.set_music_hub(player)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    # onboarding
    ctx0 = build_context(Path(tmp) / "first.db", SecureStore("ui-test"), FakeStartup())
    win0 = MainWindow(ctx0, Hub(ctx0))
    win0.resize(1360, 860)
    win0.show()
    for i in range(3):
        win0.onboarding._go(i)
        app.processEvents()
        win0.grab().save(str(out / f"onboarding_{i}.png"))
    win0.quit()
    music.set_music_hub(player)

    ctx = build_context(Path(tmp) / "demo.db", SecureStore("ui-test"), FakeStartup())
    ctx.settings.set("onboarded", True)
    ctx.first_run = False
    seed(ctx)
    if os.environ.get("OBS_GRAPH"):
        ctx.settings.set("heatmap_style", os.environ["OBS_GRAPH"])
    if os.environ.get("OBS_AGENDA"):
        ctx.settings.set("agenda_tasks", True)
    hub = Hub(ctx)
    win = MainWindow(ctx, hub)
    win.resize(1360, 860)
    win.show()
    ctx.focus.start()
    for key in ("dashboard", "calendar", "tasks", "goals", "focus", "analytics", "notes", "settings"):
        win.navigate(key)
        for _ in range(5):
            app.processEvents()
        win.grab().save(str(out / f"{key}.png"))
        print("saved", key)
    if os.environ.get("OBS_AGENDA"):
        win.navigate("tasks")
        win.page_widgets["tasks"].filter.select("agenda")
        for _ in range(5):
            app.processEvents()
        win.grab().save(str(out / "tasks_agenda.png"))
        print("saved tasks_agenda")
    for size, tag in (((980, 820), "medium"), ((440, 820), "compact")):
        win.resize(*size)
        for key in ("dashboard", "focus", "tasks", "analytics", "goals", "calendar", "notes"):
            win.navigate(key)
            for _ in range(5):
                app.processEvents()
            win.grab().save(str(out / f"{tag}_{key}.png"))
        print("saved", tag)
    win.resize(1360, 860)
    ctx.settings.set("widget_enabled", True)
    for _ in range(5):
        app.processEvents()
    win.widget.grab().save(str(out / "widget.png"))
    print("saved widget")
    win.quit()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "screens")
