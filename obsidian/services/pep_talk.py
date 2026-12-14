"""Dashboard pep talk: a rotating one-liner that reacts to how much you've focused today.

``mood()`` turns today's numbers into a mood; ``pick()`` chooses a phrase from that mood's pool
(never the one just shown) and fills in live numbers like {focus} or {time}.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime

from obsidian.core.timeutil import format_hours

DAY_START_HOUR = 8    # expected pace ramps from 08:00 ...
DAY_END_HOUR = 20     # ... to the full daily target at 20:00
GRIND_MINUTES = 120   # near-continuous focus that earns a "touch grass"
MARATHON_MINUTES = 600  # 10 hours focused in one day: a league of its own


@dataclass
class FocusState:
    now: datetime            # local, aware
    focus_minutes: float     # focused today
    target_minutes: float    # daily focus target
    recent_minutes: float    # focused in the last 150 minutes (≈ one long stretch)
    running: bool            # a focus session is running right now

    @property
    def expected_minutes(self) -> float:
        """Where you'd be by now if you spread the target evenly over the day."""
        h = self.now.hour + self.now.minute / 60
        frac = min(1.0, max(0.0, (h - DAY_START_HOUR) / (DAY_END_HOUR - DAY_START_HOUR)))
        return self.target_minutes * frac


MOODS = ("marathon", "late_night", "grinder", "target_met", "idle_morning", "idle_late", "behind", "on_track")


def mood(s: FocusState) -> str:
    hour = s.now.hour
    if s.focus_minutes >= MARATHON_MINUTES:
        return "marathon"
    if (hour >= 23 or hour < 4) and (s.running or s.recent_minutes > 0):
        return "late_night"
    if s.recent_minutes >= GRIND_MINUTES or (s.target_minutes and s.focus_minutes >= 1.5 * s.target_minutes):
        return "grinder"
    if s.target_minutes and s.focus_minutes >= s.target_minutes:
        return "target_met"
    if s.focus_minutes < 1:
        return "idle_morning" if hour < 11 else "idle_late"
    if s.focus_minutes < 0.5 * s.expected_minutes:
        return "behind"
    return "on_track"


PHRASES: dict[str, list[str]] = {
    "idle_morning": [
        "Fresh day, zero minutes. Perfect time to change that.",
        "The coffee isn't going to focus for you.",
        "Morning. Your quota called — it's waiting.",
        "Start small: one 25-minute session. Go.",
        "Today's blank page is staring at you.",
        "Every legend starts with session one.",
        "Nothing logged yet. The day is still yours to win.",
        "Warm-up's over before it began. Hit Start.",
        "Early hours are free real estate. Claim some.",
        "The best time to start was an hour ago. The second best is now.",
    ],
    "idle_late": [
        "Feels like you don't want to pursue your dreams.",
        "It's {time} and the focus counter still says zero. Bold strategy.",
        "Your goals left you on read.",
        "Zero minutes. Your future self is filing a complaint.",
        "You've scrolled more today than you've worked.",
        "Dreams don't work unless you do. Neither does this counter.",
        "The timer is right there. It doesn't bite.",
        "Procrastination speedrun, any%. New personal best.",
        "Somewhere, someone with your exact dream just started working.",
        "One session beats zero. Prove it.",
        "Your to-do list is gathering dust.",
        "Plot twist: the work doesn't do itself.",
    ],
    "behind": [
        "You're not working enough — go back and fill your quota.",
        "{focus} down, {left} to go. The clock isn't waiting.",
        "Behind pace. Time for a comeback arc.",
        "Your quota is looking at you like a disappointed parent.",
        "Half-hearted day so far. Make the second half count.",
        "Less planning, more doing.",
        "That's a warm-up, not a work day.",
        "You're leaving minutes on the table.",
        "Lock in. One more session.",
        "Comfort zone detected. Please exit.",
        "{left} left on today's goal. Chop chop.",
        "The gap between you and your goal is just a few sessions wide.",
    ],
    "on_track": [
        "You're actually doing good.",
        "Solid pace. Keep stacking sessions.",
        "On track — don't get cocky.",
        "{focus} in. This is what consistency looks like.",
        "Quietly cooking.",
        "Look at you, being productive.",
        "Steady wins. Keep going.",
        "Momentum's on your side right now.",
        "You're making your past self proud.",
        "Good rhythm. Protect it.",
        "{left} to go and you've got time. Keep the streak honest.",
    ],
    "target_met": [
        "Quota filled. Everything from here is bonus.",
        "Daily goal: destroyed.",
        "{focus} today. Main character energy.",
        "You did what you said you'd do. Respect.",
        "Target hit. Take the win.",
        "That's a full day's work. Well earned.",
        "Certified locked-in.",
        "Future you says thanks.",
        "The streak lives another day.",
        "Goal met. Now don't ruin it by doom-scrolling.",
    ],
    "grinder": [
        "No lifer.",
        "Go touch grass.",
        "{stretch} nearly non-stop? Blink twice if you need help.",
        "Your chair has filed for workers' comp.",
        "Hydrate. Stretch. Then get back to being a machine.",
        "Okay, grindset. Maybe see the sun today.",
        "The grass misses you.",
        "Even robots get maintenance breaks.",
        "Productivity: maxed. Social life: pending.",
        "Respectfully: go outside.",
        "{focus} today. Your keyboard wants a day off.",
    ],
    "marathon": [
        "10 hours. You're not a person anymore, you're a phenomenon.",
        "{focus} today. Somewhere a productivity guru just quit out of shame.",
        "Double-digit hours. Monks are taking notes.",
        "{focus} focused. Your chair has filed for workers' comp.",
        "Ten hours of focus. That's not a workday, that's a legend's origin story.",
        "{focus}. At this point the timer should be timing you breaks.",
        "You've out-focused 99% of the planet today. Respectfully: go eat something.",
        "10+ hours. The grass outside has forgotten what you look like.",
        "{focus} in one day. Save some ambition for tomorrow.",
        "Ten hours deep. Your future self is building you a statue.",
        "Achievement unlocked: Absolute Unit. Hydrate.",
        "{focus} focused and it's {time}. Hall of fame. Now log off.",
        "This is what 'no days off' actually looks like. Respect, and rest.",
        "Ten hours. The dream isn't chasing you — you're chasing it down.",
    ],
    "late_night": [
        "It's {time}. Sleep is also productive.",
        "Grinding at {time}? Bed. Now.",
        "Your brain stops saving progress after midnight.",
        "Night owl mode on — tomorrow still exists.",
        "Close the laptop. The tasks will be here in the morning.",
        "Legends rest too. Go to bed.",
    ],
}


def fill(phrase: str, s: FocusState) -> str:
    left = max(0.0, s.target_minutes - s.focus_minutes)
    return phrase.format(
        focus=format_hours(s.focus_minutes),
        left=format_hours(left),
        target=format_hours(s.target_minutes),
        stretch=format_hours(s.recent_minutes),
        time=s.now.strftime("%H:%M"),
    )


def pick(mood_name: str, rng: random.Random | None = None, avoid: str | None = None) -> str:
    """A raw phrase for the mood, never repeating ``avoid`` when there's a choice."""
    pool = PHRASES.get(mood_name) or PHRASES["on_track"]
    choices = [p for p in pool if p != avoid] or pool
    return (rng or random).choice(choices)
