"""Checks for the statistics in logic/analytics.py.

    python test_analytics.py
"""

import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from logic.analytics import (
    average_per_day,
    busiest_period,
    compare_windows,
    daily_counts,
    daily_series,
    filter_range,
    hourly_counts,
    monthly_counts,
    period_counts,
    summarize,
    weekly_counts,
    worst_day,
)

BASE = datetime(2026, 11, 3, 21, 0, 0)


def make_event(event_id, when, review_status="pending"):
    return {
        "id": event_id,
        "run_id": "run_T",
        "track_id": event_id,
        "detected_at": when.isoformat(timespec="seconds"),
        "hour": when.hour,
        "frame_number": event_id * 100,
        "video_seconds": float(event_id),
        "x1": 0.0, "y1": 0.0, "x2": 10.0, "y2": 10.0,
        "source": "sim",
        "snapshot_path": None,
        "classification": "suspected_mortality",
        "review_status": review_status,
        "review_note": None,
        "reviewed_by": None,
        "reviewed_at": None,
        "camera_name": "Cage 1",
        "is_synthetic": 0,
    }


# Two events on 2 November (morning), two on 31 October (morning + afternoon)
# and three on 24 October (evening, evening and night).
events = [
    make_event(1, datetime(2026, 11, 2, 7, 30), review_status="confirmed"),
    make_event(2, datetime(2026, 11, 2, 9, 15), review_status="confirmed"),
    make_event(3, datetime(2026, 10, 31, 6, 0)),
    make_event(4, datetime(2026, 10, 31, 14, 0)),
    make_event(5, datetime(2026, 10, 24, 19, 0)),
    make_event(6, datetime(2026, 10, 24, 21, 0)),
    make_event(7, datetime(2026, 10, 24, 2, 0)),
]

failures = []


def check(name, got, expected):
    ok = got == expected
    print(f"  {'OK  ' if ok else 'FAIL'} {name}: got {got!r}, expected {expected!r}")
    if not ok:
        failures.append(name)


print("Daily, weekly and monthly counts")
check("daily", dict(daily_counts(events)),
      {"2026-11-02": 2, "2026-10-31": 2, "2026-10-24": 3})
check("weekly total", sum(weekly_counts(events).values()), 7)
check("monthly", dict(monthly_counts(events)), {"2026-10": 5, "2026-11": 2})
check("hourly total", sum(hourly_counts(events).values()), 7)

print("\nTime of day")
counts = period_counts(events)
check("morning", counts["morning"], 3)
check("afternoon", counts["afternoon"], 1)
check("evening", counts["evening"], 2)
check("night", counts["night"], 1)
check("busiest", busiest_period(events), "morning")
check("busiest of nothing", busiest_period([]), None)

print("\nWorst day and averages")
day, count = worst_day(events)
check("worst day count", count, 3)
check("worst day", day, "2026-10-24")
check("worst day of nothing", worst_day([]), (None, 0))
check(
    "average over a range that includes quiet days",
    round(average_per_day(events, "2026-10-24", "2026-11-03"), 2),
    0.64,
)

print("\nDate filtering")
scoped = filter_range(events, "2026-10-31", None)
check("events since 31 October", len(scoped), 4)
series = daily_series(events, "2026-10-31", "2026-11-03")
check("series covers every day", len(series), 4)
check("series counts", [row["count"] for row in series], [2, 0, 2, 0])

print("\nComparison with the previous period")
window = compare_windows(events, 3, "2026-11-03")
check("current three days", window["current"], 2)
check("previous three days", window["previous"], 2)
check("difference", window["diff"], 0)
check("percentage change", window["pct"], 0.0)
empty = compare_windows([], 3, "2026-11-03")
check("percentage is none with nothing to compare", empty["pct"], None)

print("\nSummary")
summary = summarize(events)
check("total", summary["total"], 7)
check("confirmed", summary["confirmed"], 2)
check("awaiting review", summary["suspected"], 5)
check("unique track ids", summary["unique_track_ids"], 7)
check("worst day count in the summary", summary["worst_day_count"], 3)
check("peak period in the summary", summary["peak_period"], "morning")
check("summary of nothing", summarize([])["total"], 0)

print()
if failures:
    print(f"TEST FAILED ({len(failures)} checks failed)")
    sys.exit(1)
print("TEST PASSED")
