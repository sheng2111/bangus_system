"""Checks for the review workflow, the system logs and the stored settings.

    python test_review.py
"""

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config
from db.database import Database

TEST_DB = config.OUTPUTS_DIR / "test_review.db"
if TEST_DB.exists():
    TEST_DB.unlink()

db = Database(TEST_DB)

failures = []


def check(name, got, expected):
    ok = got == expected
    print(f"  {'OK  ' if ok else 'FAIL'} {name}: got {got!r}, expected {expected!r}")
    if not ok:
        failures.append(name)


def fake_event(track_id, seconds=1.0):
    return {
        "track_id": track_id,
        "frame_number": int(seconds * 25),
        "video_seconds": seconds,
        "box": (100.0, 200.0, 140.0, 240.0),
    }


print("Saving events")
row_id = db.add_event(
    fake_event(1), "run_R", source="cam", detected_at=datetime(2026, 11, 3, 7, 30),
    snapshot_path="snap.jpg", camera_name="Cage 1",
)
check("a new event gets a row id", row_id is not None, True)
check("the same fish is not saved twice",
      db.add_event(fake_event(1), "run_R", source="cam"), None)
check("the event count", db.count_events(), 1)

event = db.get_event(row_id)
check("classification starts as suspected", event["classification"], "suspected_mortality")
check("review status starts as pending", event["review_status"], "pending")
check("the camera is stored", event["camera_name"], "Cage 1")

print("\nConfirming an event")
updated = db.update_review(row_id, "confirmed", "The fish is floating on its side.", "tester")
check("the review status changed", updated["review_status"], "confirmed")
check("the classification followed", updated["classification"], "confirmed_mortality")
check("the note was saved", updated["review_note"], "The fish is floating on its side.")
check("the reviewer was saved", updated["reviewed_by"], "tester")
check("the review time was saved", updated["reviewed_at"] is not None, True)
check("the detection itself did not change", updated["track_id"], event["track_id"])
check("the detection time did not change", updated["detected_at"], event["detected_at"])
check("the photo did not change", updated["snapshot_path"], "snap.jpg")

print("\nDismissing an event")
second = db.add_event(fake_event(2), "run_R", source="cam")
updated = db.update_review(second, "dismissed", "A shadow, not a fish.", "tester")
check("the review status changed", updated["review_status"], "dismissed")
check("the classification followed", updated["classification"], "false_positive")
check("confirmed count", db.count_events(review_status="confirmed"), 1)
check("dismissed count", db.count_events(review_status="dismissed"), 1)
check("pending count", db.count_events(review_status="pending"), 0)

print("\nThe audit trail")
audit = db.get_audit(row_id)
check("one audit entry", len(audit), 1)
check("the old status was kept", audit[0]["from_status"], "pending")
check("the new status was kept", audit[0]["to_status"], "confirmed")
check("the actor was kept", audit[0]["actor"], "tester")

try:
    db.update_review(row_id, "banana")
    check("an unknown status is refused", "no error", "ValueError")
except ValueError:
    check("an unknown status is refused", "ValueError", "ValueError")

print("\nFilters")
db.add_event(fake_event(3), "run_S", source="other",
             detected_at=datetime(2026, 10, 1, 9, 0))
check("since a date", db.count_events(since="2026-11-01"), 2)
check("until a date", db.count_events(until="2026-11-01"), 1)
check("by camera", db.count_events(camera="Cage 1"), 1)
check("by search", db.count_events(search="run_S"), 1)
check("by classification", db.count_events(classification="false_positive"), 1)
check("paging", len(db.get_events(limit=1, offset=1)), 1)

print("\nSystem logs")
db.add_log("Camera connected", "info", "camera", "fps=25")
db.add_log("YOLO failed", "error", "detection")
db.add_log("Camera is offline", "warning", "camera")
check("all logs", db.count_logs(), 3)
check("error logs", db.count_logs(severity="error"), 1)
check("camera logs", db.count_logs(category="camera"), 2)
check("search", db.count_logs(search="YOLO"), 1)
try:
    db.add_log("x", "shouty", "camera")
    check("an unknown severity is refused", "no error", "ValueError")
except ValueError:
    check("an unknown severity is refused", "ValueError", "ValueError")

print("\nCameras")
db.upsert_camera("Cage 1", "rtsp://one", "North")
db.upsert_camera("Cage 2", "rtsp://two", "South")
check("two cameras", len(db.get_cameras()), 2)
db.upsert_camera("Cage 1", "rtsp://one-new")
check("saving again updates the camera", db.get_camera("Cage 1")["source"], "rtsp://one-new")
check("the camera can be removed", db.delete_camera("Cage 2"), True)
check("one camera left", len(db.get_cameras()), 1)

print("\nSettings")
db.set_settings({"conf": "0.55", "dead_after": "12"})
settings = db.get_settings()
check("confidence saved", settings["conf"], "0.55")
check("dead after saved", settings["dead_after"], "12")
db.set_settings({"conf": "0.6"})
check("saving again replaces the value", db.get_settings()["conf"], "0.6")
check("the other value is kept", db.get_settings()["dead_after"], "12")

print()
if failures:
    print(f"TEST FAILED ({len(failures)} checks failed)")
    sys.exit(1)
print("TEST PASSED")
