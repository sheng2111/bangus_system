from datetime import datetime

import config
from db.database import Database

TEST_DB = config.OUTPUTS_DIR / "test_bangus.db"
if TEST_DB.exists():
    TEST_DB.unlink()

db = Database(TEST_DB)
run_a = "run_A"
run_b = "run_B"


def fake_event(track_id, seconds):
    return {
        "track_id": track_id,
        "frame_number": int(seconds * 25),
        "video_seconds": seconds,
        "box": (100.0, 200.0, 140.0, 240.0),
    }


# Three deaths at different times of day
r1 = db.add_event(fake_event(2, 12.0), run_a, source="sim",
                  detected_at=datetime(2026, 11, 2, 7, 30))   # morning
r2 = db.add_event(fake_event(3, 14.0), run_a, source="sim",
                  detected_at=datetime(2026, 11, 2, 14, 15))  # afternoon
r3 = db.add_event(fake_event(5, 20.0), run_a, source="sim",
                  detected_at=datetime(2026, 11, 2, 19, 45))  # evening
print("Inserted row ids:", r1, r2, r3)

# Same fish, same run -> must be rejected
dup = db.add_event(fake_event(2, 30.0), run_a, source="sim")
print("Duplicate in same run:", dup, "(None = rejected, correct)")

# Same track id, different run -> allowed (IDs restart each run)
other = db.add_event(fake_event(2, 12.0), run_b, source="sim",
                     detected_at=datetime(2026, 11, 3, 6, 0))
print("Same ID in a new run:", other, "(a number = accepted, correct)")

print("\nTotal events:", db.count_events())
print("Events since 2026-11-03:", db.count_events(since="2026-11-03"))

print("\nNewest first:")
for e in db.get_events():
    print(f"  #{e['id']}  {e['detected_at']}  hour={e['hour']:>2}  "
          f"fish ID {e['track_id']}  {e['run_id']}")

ok = (
    r1 and r2 and r3
    and dup is None
    and other is not None
    and db.count_events() == 4
    and db.count_events(since="2026-11-03") == 1
)
print("\nTEST PASSED" if ok else "\nTEST FAILED")