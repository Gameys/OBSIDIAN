"""Agenda-as-tasks, tasks/overall graphs, and the dashboard pep talk."""
import random
from datetime import datetime, timedelta

import pytest

from obsidian.core.models import CalendarEvent, CalendarInfo
from obsidian.core.timeutil import local_midnight, local_today, now_utc
from obsidian.services import pep_talk
from obsidian.storage.repositories import CalendarRepository, FocusRepository


def put_events(ctx, events):
    repo = CalendarRepository(ctx.db)
    repo.upsert_calendars("google", [CalendarInfo("google", "c", "Work", "#888888")])
    repo.replace_events("google", "c", "2000-01-01T00:00:00Z", "2100-01-01T00:00:00Z", events)


def ev(event_id, title, day_offset, hour=10, minutes=60):
    start = local_midnight(local_today() + timedelta(days=day_offset)) + timedelta(hours=hour)
    return CalendarEvent("google", "c", event_id, title, start, start + timedelta(minutes=minutes))


# ---- agenda as tasks ----------------------------------------------------------------
def test_agenda_links_only_yesterday_and_today(ctx):
    put_events(ctx, [ev("old", "Two days ago", -2), ev("a", "Standup", -1), ev("b", "Gym", 0, 18),
                     ev("c", "Tomorrow", 1), ev("far", "Too far", 40)])
    assert ctx.agenda.sync() == {"added": 0, "updated": 0, "removed": 0}  # off by default
    counts = ctx.agenda.set_enabled(True)
    assert counts["added"] == 2
    tasks = {t.title: t for t in ctx.tasks.all()}
    assert set(tasks) == {"Standup", "Gym"}  # only yesterday and today
    assert tasks["Gym"].notes.startswith("18:00–19:00 · Work") and tasks["Gym"].from_calendar
    assert {t.title for t in ctx.tasks.outstanding()} == {"Standup", "Gym"}
    assert ctx.tasks.today_summary()["overdue"] == 1  # yesterday's, not ticked off


def test_agenda_follows_calendar_changes_but_keeps_completed(ctx):
    put_events(ctx, [ev("a", "Standup", -1), ev("b", "Planning", 0, 9)])
    ctx.agenda.set_enabled(True)
    done = next(t for t in ctx.tasks.all() if t.title == "Standup")
    ctx.tasks.set_completed(done.id, True)
    # completed on the event's day, not today, so graphs stay accurate
    assert done.due_date == local_today() - timedelta(days=1)
    assert ctx.tasks.get(done.id).completed_at.astimezone().date() == local_today() - timedelta(days=1)
    # Planning renamed and moved later today; Standup deleted from the calendar
    put_events(ctx, [ev("b", "Sprint planning", 0, 15)])
    counts = ctx.agenda.sync()
    assert counts == {"added": 0, "updated": 1, "removed": 0}
    titles = {t.title: t for t in ctx.tasks.all()}
    assert "Standup" in titles and titles["Standup"].completed  # history kept
    assert titles["Sprint planning"].notes.startswith("15:00")
    put_events(ctx, [ev("b", "Sprint planning", 2)])  # moved to the day after tomorrow: out of range
    assert ctx.agenda.sync()["removed"] == 1
    # turning it off removes unfinished event tasks, keeps completed
    put_events(ctx, [ev("x", "Call", 0)])
    ctx.agenda.sync()
    ctx.agenda.set_enabled(False)
    assert [t.title for t in ctx.tasks.all()] == ["Standup"]


def test_event_tasks_feed_the_tasks_graph(ctx):
    put_events(ctx, [ev("a", "Write report", 0)])
    ctx.agenda.set_enabled(True)
    ctx.settings.set("daily_task_target", 2)
    t = ctx.tasks.all()[0]
    ctx.tasks.set_completed(t.id, True)
    today = ctx.analytics.activity(1, metric="tasks").days[-1]
    assert today.tasks_completed == 1 and today.tasks_score == pytest.approx(0.5)
    # overall = mean of focus (0) and tasks (0.5); no objectives that day
    assert today.combined_score == pytest.approx(0.25)


def test_tasks_page_agenda_toggle_and_filter(window_ready, ctx, qapp):
    win = window_ready
    put_events(ctx, [ev("a", "Dentist", 0, 15)])
    win.navigate("tasks")
    page = win.page_widgets["tasks"]
    page.agenda_switch.click()
    qapp.processEvents()
    assert ctx.settings.get("agenda_tasks") is True and page.filter.current == "agenda"
    from obsidian.ui.rows import TaskRow
    rows = [page.items.itemAt(i).widget() for i in range(page.items.count())]
    assert [r.task.title for r in rows if isinstance(r, TaskRow)] == ["Dentist"]
    assert page.activity.metric_key == "tasks" and page.activity.goal_spin.suffix() == " tasks"
    analytics = win.page_widgets["analytics"]
    assert analytics.overall_activity.metric_key == "combined"


# ---- pep talk -----------------------------------------------------------------------
def at(hour, minute=0):
    return datetime.now().astimezone().replace(hour=hour, minute=minute, second=0, microsecond=0)


@pytest.mark.parametrize("hour,focus,recent,running,expected", [
    (9, 0, 0, False, "idle_morning"),
    (15, 0, 0, False, "idle_late"),
    (15, 30, 30, False, "behind"),          # expected by 15:00 is 140 min of 240
    (15, 120, 40, False, "on_track"),
    (17, 240, 30, False, "target_met"),
    (14, 130, 125, True, "grinder"),        # 2h+ nearly non-stop -> touch grass
    (20, 380, 20, False, "grinder"),        # 1.5x the target
    (23, 100, 30, True, "late_night"),
])
def test_moods(hour, focus, recent, running, expected):
    s = pep_talk.FocusState(at(hour), focus, 240, recent, running)
    assert pep_talk.mood(s) == expected


def test_phrases_fill_and_never_repeat_back_to_back():
    s = pep_talk.FocusState(at(15), 30, 240, 30, False)
    rng = random.Random(1)
    last = None
    for _ in range(30):
        raw = pep_talk.pick("behind", rng, avoid=last)
        assert raw != last
        text = pep_talk.fill(raw, s)
        assert "{" not in text and "}" not in text
        last = raw
    assert sum(len(v) for v in pep_talk.PHRASES.values()) >= 60
    assert "No lifer." in pep_talk.PHRASES["grinder"] and "Go touch grass." in pep_talk.PHRASES["grinder"]
    assert any("pursue your dreams" in p for p in pep_talk.PHRASES["idle_late"])


def test_banner_reacts_to_focus(window_ready, ctx, qapp):
    dash = window_ready.page_widgets["dashboard"]
    banner = dash.pep
    assert banner.isVisible() and banner.text.text()
    FocusRepository(ctx.db).add("focus", now_utc() - timedelta(minutes=130), now_utc(), 7800, 7800, True,
                                local_today())
    window_ready.hub.focus_sessions_changed.emit()
    assert banner.mood in ("grinder", "late_night")
    shown = banner.raw
    banner.shuffle.click()
    assert banner.raw != shown or len(pep_talk.PHRASES[banner.mood]) == 1
    ctx.settings.set("pep_talk", False)
    assert banner.isHidden()


@pytest.fixture
def window_ready(window, ctx, qapp):
    ctx.settings.set("onboarded", True)
    window._onboarding_done()
    qapp.processEvents()
    return window


from tests.test_ui import window  # noqa: E402,F401  (fixture)


def test_ten_hours_of_focus_gets_marathon_phrases():
    import random
    from datetime import datetime
    from obsidian.services import pep_talk as pt

    def state(minutes, hour=15):
        return pt.FocusState(now=datetime(2026, 12, 14, hour, 0).astimezone(), focus_minutes=minutes,
                             target_minutes=240, recent_minutes=30, running=False)
    assert pt.mood(state(599)) != "marathon"
    assert pt.mood(state(600)) == "marathon"
    assert pt.mood(state(700, hour=1)) == "marathon"   # even at night
    assert len(pt.PHRASES["marathon"]) >= 10
    for phrase in pt.PHRASES["marathon"]:
        text = pt.fill(phrase, state(615))
        assert "{" not in text and "}" not in text      # every placeholder fills in
    assert pt.pick("marathon", random.Random(1)) in pt.PHRASES["marathon"]


def test_nights_only_motivate():
    import re
    from datetime import datetime
    from obsidian.services import pep_talk as pt

    def mood(hour, focus, recent=0, running=False):
        return pt.mood(pt.FocusState(now=datetime(2026, 12, 18, hour, 0).astimezone(), focus_minutes=focus,
                                     target_minutes=240, recent_minutes=recent, running=running))
    for hour in (21, 22, 23, 0, 2, 4):                 # idle, behind, grinding or done: never a roast
        assert {mood(hour, f, r) for f, r in ((0, 0), (20, 0), (200, 150), (300, 0))} == {"late_night"}
        assert mood(hour, 600) == "marathon"
    assert mood(20, 0) == "idle_late" and mood(5, 0) == "idle_morning"
    nag = re.compile(r"\b(bed|rest|log off|close the laptop|go outside|tomorrow still)\b", re.I)
    for phrase in pt.PHRASES["late_night"] + pt.PHRASES["marathon"]:
        assert not nag.search(phrase), phrase
