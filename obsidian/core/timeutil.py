"""Time helpers. All persisted timestamps are UTC strings in a fixed sortable format."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

UTC = timezone.utc
_FMT = "%Y-%m-%dT%H:%M:%SZ"


def now_utc() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def to_utc_str(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.astimezone()  # naive -> assume local
    return dt.astimezone(UTC).strftime(_FMT)


def from_utc_str(value: str) -> datetime:
    return datetime.strptime(value, _FMT).replace(tzinfo=UTC)


def local_today() -> date:
    return datetime.now().astimezone().date()


def local_midnight(d: date) -> datetime:
    """Aware datetime for local midnight at the start of ``d``."""
    return datetime.combine(d, time.min).astimezone()


def local_day_bounds_utc(d: date) -> tuple[str, str]:
    start = local_midnight(d)
    end = local_midnight(d + timedelta(days=1))
    return to_utc_str(start), to_utc_str(end)


def parse_rfc3339(value: str) -> datetime:
    """Parse Google-style RFC3339 timestamps (e.g. 2026-01-02T10:00:00-08:00 / ...Z)."""
    v = value.strip()
    if v.endswith("Z"):
        v = v[:-1] + "+00:00"
    dt = datetime.fromisoformat(v)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def format_duration(seconds: float) -> str:
    """Human countdown text: '2d 3h', '1h 05m', '12m', '45s'."""
    s = max(0, int(seconds))
    days, rem = divmod(s, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes:02d}m"
    if minutes:
        return f"{minutes}m"
    return f"{secs}s"


def format_hours(minutes: float) -> str:
    """Focus time label: '0h 25m', '3h 10m'."""
    m = max(0, int(round(minutes)))
    return f"{m // 60}h {m % 60:02d}m"


def clock_text(seconds: float) -> str:
    """Countdown display: '25:00', or '1:30:00' once it reaches an hour."""
    s = max(0, int(round(seconds)))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"


def duration_text(seconds: float) -> str:
    """Human length: '25 min', '1 h 30 min', '45 s', '2 h 5 min 10 s'."""
    s = max(0, int(round(seconds)))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    parts = [f"{h} h"] if h else []
    if m:
        parts.append(f"{m} min")
    if sec or not parts:
        parts.append(f"{sec} s")
    return " ".join(parts)
