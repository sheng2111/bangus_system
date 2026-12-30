"""Statistics over recorded mortality events.

Every function here works on plain event dictionaries (the rows returned by
`db.database.Database.get_events`). No SQL, no model code, no file I/O, so
the same calculations can be reused by the dashboard, the reports module and
the tests.
"""

from collections import Counter
from datetime import datetime, timedelta

from logic.trends import PERIODS, counts_by_period, period_of_hour


def parse_dt(event):
    """Read the ISO timestamp of an event as a datetime."""
    return datetime.fromisoformat(event["detected_at"])


def event_date(event):
    """The calendar day of an event, as 'YYYY-MM-DD'."""
    return event["detected_at"][:10]


def filter_range(events, start=None, end=None):
    """Keep the events between two dates.

    `start` and `end` are 'YYYY-MM-DD' strings. `end` is inclusive, so the
    whole day is counted.
    """
    out = []
    for e in events:
        day = event_date(e)
        if start and day < start:
            continue
        if end and day > end:
            continue
        out.append(e)
    return out


def daily_counts(events):
    """{date: number of events} for every day that has at least one event."""
    return Counter(event_date(e) for e in events)


def weekly_counts(events):
    """{ISO year-week label: number of events}, oldest first."""
    counts = Counter()
    for e in events:
        dt = parse_dt(e)
        year, week, _ = dt.isocalendar()
        counts[f"{year}-W{week:02d}"] += 1
    return dict(sorted(counts.items()))


def monthly_counts(events):
    """{'YYYY-MM': number of events}, oldest first."""
    counts = Counter()
    for e in events:
        counts[event_date(e)[:7]] += 1
    return dict(sorted(counts.items()))


def hourly_counts(events):
    """{hour 0-23: number of events}."""
    return Counter(e["hour"] for e in events)


def period_counts(events):
    """{morning/afternoon/evening/night: number of events}."""
    return counts_by_period(events)


def busiest_period(events):
    """The time-of-day period with the most events, or None when empty."""
    counts = counts_by_period(events)
    if sum(counts.values()) == 0:
        return None
    return max(PERIODS, key=lambda p: counts[p])


def worst_day(events):
    """(date, count) for the day with the most events, or (None, 0)."""
    counts = daily_counts(events)
    if not counts:
        return None, 0
    # Ties are broken by the most recent day.
    day = max(counts.items(), key=lambda item: (item[1], item[0]))[0]
    return day, counts[day]


def average_per_day(events, start=None, end=None):
    """Average number of events per day in the range.

    Days with no events count as zero, so a quiet stretch lowers the average
    instead of disappearing from it.
    """
    if start and end:
        first = datetime.strptime(start, "%Y-%m-%d").date()
        last = datetime.strptime(end, "%Y-%m-%d").date()
        span = max((last - first).days + 1, 1)
    else:
        if not events:
            return 0.0
        days = daily_counts(events)
        first = datetime.strptime(min(days), "%Y-%m-%d").date()
        last = datetime.strptime(max(days), "%Y-%m-%d").date()
        span = max((last - first).days + 1, 1)
    return len(events) / span


def compare_windows(events, days, end=None):
    """Compare the last `days` days with the `days` days before that.

    Returns a dict with the two counts and the difference.
    """
    end_dt = datetime.strptime(end, "%Y-%m-%d") if end else datetime.now()
    current_start = (end_dt - timedelta(days=days - 1)).strftime("%Y-%m-%d")
    previous_end = (end_dt - timedelta(days=days)).strftime("%Y-%m-%d")
    previous_start = (end_dt - timedelta(days=2 * days - 1)).strftime("%Y-%m-%d")

    current = filter_range(events, current_start, end_dt.strftime("%Y-%m-%d"))
    previous = filter_range(events, previous_start, previous_end)

    diff = len(current) - len(previous)
    pct = None
    if previous:
        pct = diff / len(previous) * 100
    elif current:
        pct = 100.0

    return {
        "days": days,
        "current_start": current_start,
        "current_end": end_dt.strftime("%Y-%m-%d"),
        "previous_start": previous_start,
        "previous_end": previous_end,
        "current": len(current),
        "previous": len(previous),
        "diff": diff,
        "pct": pct,
    }


def summarize(events, start=None, end=None):
    """The statistical summary used by the dashboard and the reports.

    `confirmed` counts events a human reviewer confirmed. `suspected` counts
    events the temporal rules flagged but nobody reviewed yet. They are
    never mixed together silently.
    """
    scoped = filter_range(events, start, end)
    total = len(scoped)

    confirmed = sum(1 for e in scoped if e.get("review_status") == "confirmed")
    dismissed = sum(1 for e in scoped if e.get("review_status") == "dismissed")
    pending = sum(
        1 for e in scoped if e.get("review_status", "pending") == "pending"
    )

    counts = period_counts(scoped)
    peak = busiest_period(scoped)
    day, day_count = worst_day(scoped)

    dates = [event_date(e) for e in scoped]

    return {
        "total": total,
        "confirmed": confirmed,
        "suspected": pending,
        "dismissed": dismissed,
        "unique_track_ids": len({e["track_id"] for e in scoped}),
        "unique_cameras": len({e.get("camera_name") for e in scoped if e.get("camera_name")}),
        "average_per_day": average_per_day(scoped, start, end),
        "peak_period": peak,
        "peak_period_count": counts[peak] if peak else 0,
        "period_counts": counts,
        "worst_day": day,
        "worst_day_count": day_count,
        "first_date": min(dates) if dates else None,
        "last_date": max(dates) if dates else None,
        "daily_counts": dict(daily_counts(scoped)),
    }


def daily_series(events, start=None, end=None):
    """A continuous day-by-day series (days without events are included).

    Returns a list of {'date', 'count'} oldest first.
    """
    scoped = filter_range(events, start, end)
    counts = daily_counts(scoped)

    if start and end:
        first = datetime.strptime(start, "%Y-%m-%d").date()
        last = datetime.strptime(end, "%Y-%m-%d").date()
    elif counts:
        first = datetime.strptime(min(counts), "%Y-%m-%d").date()
        last = datetime.strptime(max(counts), "%Y-%m-%d").date()
    else:
        return []

    series = []
    day = first
    while day <= last:
        key = day.strftime("%Y-%m-%d")
        series.append({"date": key, "count": counts.get(key, 0)})
        day += timedelta(days=1)
    return series
