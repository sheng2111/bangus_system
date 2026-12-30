"""Checks for the live monitoring runtime.

These do not open a camera and do not load the YOLO model, so they run in a
second. The model and the camera are checked by running the worker itself.

    python test_runtime.py
"""

import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config
from db.database import Database
from runtime.controller import LiveController
from runtime.state import FrameHub, LiveState
from runtime.worker import LiveWorker, source_kind

failures = []


def check(name, got, expected):
    ok = got == expected
    print(f"  {'OK  ' if ok else 'FAIL'} {name}: got {got!r}, expected {expected!r}")
    if not ok:
        failures.append(name)


print("Telling the sources apart")
check("a webcam index", source_kind("0"), "webcam")
check("an rtsp url", source_kind("rtsp://user:pass@10.0.0.1:554/stream1"), "stream")
check("a video file", source_kind(str(config.DATA_DIR / "sample.mp4")), "file")
check("something else", source_kind("weird"), "stream")

print("\nThe live state file")
with tempfile.TemporaryDirectory() as folder:
    state = LiveState(folder)
    check("nothing is published yet", state.read(), None)

    published = state.publish({"status": "processing", "fish_detected": 3})
    check("the status was saved", state.read()["status"], "processing")
    check("the counters were saved", state.read()["fish_detected"], 3)
    check("a timestamp was added", published["updated_at"] is not None, True)

    state.write_frame(b"fake-jpeg")
    check("the frame was saved", state.read_frame(), b"fake-jpeg")

    # A second worker must not be able to read a half written file.
    state.publish({"status": "stopped"})
    check("the file was replaced, not appended", state.read()["status"], "stopped")

print("\nThe frame hub")
hub = FrameHub()
data, sequence = hub.wait_for_frame(-1, timeout=0.2)
check("no frame yet", data, None)
hub.put(b"first")
data, sequence = hub.wait_for_frame(sequence, timeout=0.5)
check("the frame came through", data, b"first")
check("the sequence moved on", sequence >= 1, True)
hub.put(b"second")
data, sequence = hub.wait_for_frame(sequence, timeout=0.5)
check("the next frame came through", data, b"second")

print("\nWhat the worker publishes")
with tempfile.TemporaryDirectory() as folder:
    db_path = Path(folder) / "runtime.db"
    worker = LiveWorker(
        source="rtsp://camera",
        camera_name="Cage 1",
        db_path=db_path,
        state_dir=Path(folder) / "live",
    )
    worker.db = Database(db_path)
    worker.run_id = "run_TEST"
    worker.frame_number = 120
    worker.fish_detected = 7
    worker.fish_tracked = 5
    worker.seen_track_ids = {1, 2, 3, 4, 5}
    worker.session_events = 2
    worker.fps_avg = 4.5
    worker.latency_avg = 210.0
    worker._set_stage("camera", "connected", "1280x720")
    worker._set_stage("detection", "processing", "YOLO is running")

    worker._publish("processing", "Monitoring live", force=True)
    state = worker.state.read()

    check("the status", state["status"], "processing")
    check("the camera stage", state["stages"]["camera"]["status"], "connected")
    check("the detection stage", state["stages"]["detection"]["status"], "processing")
    check("fish detected", state["fish_detected"], 7)
    check("fish tracked", state["fish_tracked"], 5)
    check("unique tracks", state["unique_tracks"], 5)
    check("suspected events", state["suspected_events"], 2)
    check("the fps", state["fps"], 4.5)
    check("the latency", state["latency_ms"], 210.0)
    check("the stream url", state["stream_url"].startswith("http://127.0.0.1:"), True)
    check("the pid", state["pid"] > 0, True)

print("\nThe controller")
with tempfile.TemporaryDirectory() as folder:
    controller = LiveController(folder)
    check("nothing is running", controller.is_running(), False)
    status = controller.status()
    check("the status is returned", status["running"], False)
    check("there is no state yet", status["state"], {})

    stopped, message = controller.stop()
    check("stopping nothing is not an error", stopped, False)
    check("the message explains it", "not running" in message, True)

print()
if failures:
    print(f"TEST FAILED ({len(failures)} checks failed)")
    sys.exit(1)
print("TEST PASSED")
