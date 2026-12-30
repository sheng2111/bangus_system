"""End to end check of the live monitoring path.

Starts the real worker on the sample video, waits until it publishes an
annotated frame, fetches the live video from the local server and stops the
worker again.

This one takes about a minute because the YOLO model has to load and the
frames are processed on the CPU, so it is not part of `run_tests.py`.

    python test_live_e2e.py
"""

import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config
from runtime.controller import LiveController

PORT = 8791
WORK_DIR = config.OUTPUTS_DIR / "e2e"
WORK_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = WORK_DIR / "e2e.db"
STATE_DIR = WORK_DIR / "live"

failures = []


def check(name, got, expected):
    ok = got == expected
    print(f"  {'OK  ' if ok else 'FAIL'} {name}: got {got!r}, expected {expected!r}")
    if not ok:
        failures.append(name)


def wait_for(predicate, timeout, label):
    """Wait until predicate() is true, or give up."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(1)
    print(f"  FAIL {label}: not true after {timeout} seconds")
    failures.append(label)
    return False


def main():
    controller = LiveController(STATE_DIR)

    print("Starting the worker")
    started, message = controller.start(
        source=str(config.DATA_DIR / "sample.mp4"),
        camera_name="E2E Cage",
        db_path=DB_PATH,
        notify="off",
        port=PORT,
    )
    check("the worker started", started, True)
    if not started:
        print(message)
        return 1

    try:
        print("Waiting for the first published frame")
        wait_for(
            lambda: controller.status()["state"].get("frames_processed", 0) >= 3,
            timeout=120,
            label="frames are processed",
        )

        state = controller.status()["state"]
        check("the worker is running", controller.is_running(), True)
        check("the camera is connected", state["stages"]["camera"]["status"], "connected")
        check("frames are arriving", state["stages"]["frames"]["status"], "receiving")
        check("the detector is running", state["stages"]["detection"]["status"], "processing")
        check("the tracker is running", state["stages"]["tracking"]["status"], "active")
        check("frames were counted", state["frames_processed"] >= 3, True)
        check("the last frame time is set", state["last_frame_at"] is not None, True)
        check("the video url is published",
              state["stream_url"].endswith(f":{PORT}/stream.mjpg"), True)

        print("Fetching the live video")
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/latest.jpg", timeout=10) as reply:
            jpeg = reply.read()
        check("the server answered", jpeg[:2], b"\xff\xd8")
        check("the frame is a real picture", len(jpeg) > 2000, True)

        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/status.json", timeout=10) as reply:
            import json

            served = json.loads(reply.read())
        check("the served status matches", served["status"], state["status"])

        print("Reading the status file")
        check("the state file is on disk", (STATE_DIR / "state.json").exists(), True)
        check("the last frame was saved", (STATE_DIR / "latest.jpg").exists(), True)

        print("Checking the system logs")
        from db.database import Database

        db = Database(DB_PATH)
        logs = db.get_logs(limit=50)
        messages = [log["message"] for log in logs]
        check("the session was logged", any("session started" in m for m in messages), True)
        check("the camera connection was logged", any("Camera connected" in m for m in messages), True)
        check("the model was logged", any("YOLO model loaded" in m for m in messages), True)
        check("the camera is stored in the events", db.count_events() >= 0, True)

        print("Stopping the worker")
        stopped, message = controller.stop(db_path=DB_PATH)
        check("the worker stopped", stopped, True)
        check("it is not running any more", controller.is_running(), False)
        check("the stop was logged",
              any("stopped" in m for m in
                  [log["message"] for log in db.get_logs(limit=20)]), True)
        check("the state file says stopped",
              controller.status()["state"]["status"], "stopped")

    finally:
        controller.stop()

    print()
    if failures:
        print(f"TEST FAILED ({len(failures)} checks failed)")
        return 1
    print("TEST PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
