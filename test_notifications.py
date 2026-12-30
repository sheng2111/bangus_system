import sys
import time
from datetime import datetime

import config
from db.database import Database
from notifications.notifier import MortalityNotifier

REAL_SEND = "--send" in sys.argv
print("MODE:", "REAL SEND" if REAL_SEND else "dry-run (nothing is sent)", "\n")

TEST_DB = config.OUTPUTS_DIR / "test_notify.db"
if TEST_DB.exists():
    TEST_DB.unlink()
db = Database(TEST_DB)


def save_death(track_id, when):
    event = {
        "track_id": track_id,
        "frame_number": track_id * 100,
        "video_seconds": float(track_id),
        "box": (0.0, 0.0, 10.0, 10.0),
    }
    db.add_event(event, "run_N", source="sim", detected_at=when)


now = datetime.now()
notifier = MortalityNotifier(db=db, batch_seconds=2, dry_run=not REAL_SEND)

print("--- Test 1: one death ---")
save_death(1, now)
notifier.add(now)
notifier.flush()
msg1 = notifier.last_message

print("\n--- Test 2: three deaths in one batch (must be ONE message) ---")
for track_id in (2, 3, 4):
    save_death(track_id, now)
    notifier.add(now)
notifier.flush()
msg2 = notifier.last_message

print("\n--- Test 3: batching by time (2 second window) ---")
save_death(5, now)
notifier.add(now)
notifier.poll()  # too early, must NOT send
pending_early = len(notifier.pending)
print("Waiting 2.2 seconds...")
time.sleep(2.2)
notifier.poll()  # window passed, must send
msg3 = notifier.last_message
pending_late = len(notifier.pending)

ok = (
    "1 bangus died" in msg1
    and "3 bangus died" in msg2
    and "Total today: 4" in msg2
    and pending_early == 1
    and pending_late == 0
    and "Total today: 5" in msg3
    and all(len(m) <= 160 for m in (msg1, msg2, msg3))
)
print("\nTEST PASSED" if ok else "\nTEST FAILED")