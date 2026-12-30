from datetime import datetime

import config
from db.database import Database
from logic.trends import counts_by_period, daily_table, peak_period

TEST_DB = config.OUTPUTS_DIR / "test_trends.db"
if TEST_DB.exists():
    TEST_DB.unlink()

db = Database(TEST_DB)

# (day, hour) of each made-up death
deaths = [
    (1, 6), (1, 8), (1, 9), (1, 15),
    (2, 7), (2, 13), (2, 14), (2, 19),
    (3, 2), (3, 6), (3, 10), (3, 20), (3, 21), (3, 22),
]

for i, (day, hour) in enumerate(deaths, start=1):
    event = {
        "track_id": i,  # unique per fish
        "frame_number": i * 100,
        "video_seconds": float(i),
        "box": (0.0, 0.0, 10.0, 10.0),
    }
    db.add_event(event, "run_T", source="sim",
                 detected_at=datetime(2026, 11, day, hour, 0))

events = db.get_events(limit=100000)
print("Events loaded:", len(events))

counts = counts_by_period(events)
print("\nTotals by period:", counts)
print("Peak period:", peak_period(events))

print("\nDaily table:")
print(daily_table(events))

expected = {"morning": 6, "afternoon": 3, "evening": 4, "night": 1}
ok = (
    len(events) == 14
    and counts == expected
    and peak_period(events) == "morning"
    and int(daily_table(events).loc["2026-11-03", "evening"]) == 3
)
print("\nTEST PASSED" if ok else "\nTEST FAILED")