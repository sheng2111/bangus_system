"""Fill a demo database with made-up events so the pages have something to show.

Every row written here is marked `is_synthetic = 1`. The dashboard shows a
DEMO DATA banner when synthetic rows are on screen, so they can never be
mistaken for real detection results.

    python seed_demo_events.py
"""

import random
from datetime import datetime, timedelta

import config
from db.database import Database

DEMO_DB = config.OUTPUTS_DIR / "demo_trends.db"
if DEMO_DB.exists():
    DEMO_DB.unlink()

db = Database(DEMO_DB)
random.seed(7)
now = datetime.now()
track_id = 0

for days_ago in range(40, -1, -1):
    # More deaths in the last 14 days, so the trend arrows have something to show
    most = 3 if days_ago <= 14 else 1
    for _ in range(random.randint(0, most + 2)):
        when = (now - timedelta(days=days_ago)).replace(
            hour=random.randint(0, 23),
            minute=random.randint(0, 59),
            second=0,
            microsecond=0,
        )
        if when > now:
            continue
        track_id += 1
        event = {
            "track_id": track_id,
            "frame_number": track_id * 100,
            "video_seconds": float(track_id),
            "box": (0.0, 0.0, 10.0, 10.0),
        }
        # Most events wait for a reviewer, some are already looked at.
        roll = random.random()
        if roll < 0.15:
            review_status = "confirmed"
        elif roll < 0.25:
            review_status = "dismissed"
        else:
            review_status = "pending"

        db.add_event(
            event, "run_demo", source="demo", detected_at=when,
            camera_name="Demo Cage", review_status=review_status,
            is_synthetic=1,
        )

print("Demo database:", DEMO_DB)
print("Events saved:", db.count_events())
print("All of them are marked as synthetic demo data.")
