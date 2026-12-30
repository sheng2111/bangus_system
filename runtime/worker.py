"""The live monitoring worker.

Run it on its own and it watches a camera (RTSP URL, webcam index, or a
video file), runs YOLO tracking on every frame, applies the temporal
mortality rules and publishes what it sees so the dashboard can show it.

    python -m runtime.worker --source rtsp://user:pass@192.168.1.10:554/stream1

Everything it does is written to the database (events and system logs) and
to the live state folder (status and the annotated video).
"""

import argparse
import os
import signal
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config
from capture.video_source import VideoSource
from db.database import Database
from detection.annotator import draw_tracks
from detection.detector import Detector
from logic.mortality import MortalityMonitor
from main import resolve_tracker
from notifications.notifier import MortalityNotifier
from runtime.state import FrameHub, LiveState
from runtime.stream_server import StreamServer

# How many consecutive failed reads mean the camera is really gone.
MISSED_FRAME_LIMIT = 30
# How many consecutive YOLO failures mean the detector needs a restart.
DETECTION_ERROR_LIMIT = 10
# Seconds between two writes of the live status file.
STATE_INTERVAL = 0.5


def source_kind(source):
    """Tell a file, a webcam index and a network stream apart."""
    text = str(source)
    if text.isdigit():
        return "webcam"
    if text.startswith(("rtsp://", "rtmp://", "http://", "https://")):
        return "stream"
    try:
        if Path(text).is_file():
            return "file"
    except OSError:
        pass
    return "stream"


class LiveWorker:
    """Runs the capture -> detection -> tracking -> analysis loop."""

    def __init__(self, source, camera_name="Camera 1", db_path=None,
                 state_dir=None, model_path=None, conf=None, tracker=None,
                 dead_after=None, motion_px=None, notify="live", port=None,
                 target_classes=None, max_frames=None):
        self.source = str(source)
        self.camera_name = camera_name
        self.db_path = Path(db_path or config.DB_PATH)
        self.state = LiveState(state_dir or (config.OUTPUTS_DIR / "live"))
        self.model_path = model_path or config.MODEL_PATH
        self.conf = config.CONF_THRESHOLD if conf is None else conf
        self.tracker = tracker or config.TRACKER
        self.dead_after = (
            config.DEAD_AFTER_SECONDS if dead_after is None else dead_after
        )
        self.motion_px = (
            config.MOTION_THRESHOLD_PX if motion_px is None else motion_px
        )
        self.notify_mode = notify
        self.port = config.LIVE_STREAM_PORT if port is None else port
        self.target_classes = (
            config.TARGET_CLASSES if target_classes is None else target_classes
        )
        self.max_frames = max_frames

        self.source_type = source_kind(self.source)
        self.hub = FrameHub()
        self.stop_event = threading.Event()
        self.server = None
        self.db = None

        self.run_id = None
        self.run_start = datetime.now()
        self.frame_number = 0
        self.fish_detected = 0
        self.fish_tracked = 0
        self.seen_track_ids = set()
        self.session_events = 0
        self.fps_avg = 0.0
        self.latency_avg = 0.0
        self.last_frame_at = None
        self.reconnect_attempts = 0
        self._last_publish = 0.0
        self._last_frame_write = 0.0
        self._stage_status = {
            "camera": {"status": "idle", "message": "Not started"},
            "frames": {"status": "idle", "message": "Not started"},
            "detection": {"status": "idle", "message": "Not started"},
            "tracking": {"status": "idle", "message": "Not started"},
            "analysis": {"status": "idle", "message": "Not started"},
            "database": {"status": "idle", "message": "Not started"},
        }

    # ------------------------------------------------------------------
    # Small helpers
    # ------------------------------------------------------------------

    def _log(self, message, severity="info", category="system", detail=None):
        """Write to the database. A log problem must never stop the worker."""
        if self.db is None:
            return
        try:
            self.db.add_log(message, severity=severity, category=category, detail=detail)
        except Exception:
            pass

    def _set_stage(self, key, status, message):
        self._stage_status[key] = {"status": status, "message": message}

    def _publish(self, status, message, force=False, **extra):
        now = time.time()
        if not force and now - self._last_publish < STATE_INTERVAL:
            return
        self._last_publish = now

        confirmed = None
        if self.db is not None:
            try:
                confirmed = self.db.count_events(review_status="confirmed")
            except Exception:
                confirmed = None

        payload = {
            "run_id": self.run_id,
            "pid": os.getpid(),
            "camera_name": self.camera_name,
            "source": self.source,
            "source_type": self.source_type,
            "status": status,
            "message": message,
            "frames_processed": self.frame_number,
            "fish_detected": self.fish_detected,
            "fish_tracked": self.fish_tracked,
            "unique_tracks": len(self.seen_track_ids),
            "suspected_events": self.session_events,
            "confirmed_events": confirmed,
            "fps": round(self.fps_avg, 2),
            "latency_ms": round(self.latency_avg, 1),
            "last_frame_at": (
                self.last_frame_at.isoformat(timespec="seconds")
                if self.last_frame_at else None
            ),
            "started_at": self.run_start.isoformat(timespec="seconds"),
            "stream_port": self.port,
            "stream_url": f"http://127.0.0.1:{self.port}/stream.mjpg",
            "reconnect_attempts": self.reconnect_attempts,
            "stages": self._stage_status,
        }
        payload.update(extra)
        try:
            self.state.publish(payload)
        except Exception:
            pass

    def _draw_hud(self, frame, monitor):
        """The information strip drawn on top of the published frame."""
        lines = [
            f"{self.camera_name}  frame {self.frame_number}",
            f"detected {self.fish_detected}  tracked {self.fish_tracked}  "
            f"deaths {monitor.dead_count}",
            f"{self.fps_avg:.1f} FPS  {self.latency_avg:.0f} ms  "
            f"{datetime.now().strftime('%H:%M:%S')}",
        ]
        for i, text in enumerate(lines):
            y = 26 + i * 24
            cv2.putText(frame, text, (12, y), cv2.FONT_HERSHEY_SIMPLEX,
                        0.6, (0, 0, 0), 4, cv2.LINE_AA)
            cv2.putText(frame, text, (12, y), cv2.FONT_HERSHEY_SIMPLEX,
                        0.6, (255, 255, 255), 2, cv2.LINE_AA)
        return frame

    # ------------------------------------------------------------------
    # The loop
    # ------------------------------------------------------------------

    def run(self):
        self.db = Database(self.db_path)
        self.run_id = self.db.new_run_id()
        self.run_start = datetime.now()
        self._set_stage("database", "synced", "Ready to save events")
        self._log(
            "Live monitoring session started",
            "info", "session",
            f"camera={self.camera_name} source={self.source} type={self.source_type}",
        )

        try:
            self.server = StreamServer(self.hub, self.state, port=self.port)
            self.server.start()
            self._log(f"Live video server started on port {self.port}", "info", "system")
        except OSError as error:
            self._log(f"Could not start the video server: {error}", "warning", "system")

        try:
            detector = Detector(
                self.model_path, conf=self.conf, tracker=resolve_tracker(self.tracker)
            )
            self._log(
                f"YOLO model loaded: {Path(self.model_path).name}",
                "info", "detection",
                f"confidence={self.conf}",
            )
        except Exception as error:
            self._log(f"Could not load the YOLO model: {error}", "error", "detection")
            self._set_stage("detection", "error", str(error))
            self._publish("error", "The YOLO model could not be loaded", force=True)
            self._shutdown()
            return

        attempt = 0
        try:
            while not self.stop_event.is_set():
                try:
                    self._session(detector)
                    attempt = 0
                except Exception as error:
                    attempt += 1
                    self.reconnect_attempts = attempt
                    self._log(f"Camera session failed: {error}", "error", "camera")
                    self._set_stage("camera", "error", str(error))

                if self.source_type == "file":
                    # A file cannot be reconnected. Stop after the first problem.
                    if attempt:
                        break
                    break

                delay = min(2 ** attempt, 30)
                self._publish(
                    "reconnecting",
                    f"Camera problem, retrying in {delay} seconds",
                    force=True,
                )
                self._set_stage("camera", "reconnecting", f"Retry in {delay}s")
                self.stop_event.wait(delay)
        finally:
            self._shutdown()

    def _session(self, detector):
        """One connection to the camera. Returns when the source ends."""
        self._log(f"Connecting to {self.camera_name} ({self.source})",
                  "info", "camera")
        self._set_stage("camera", "connecting", "Opening the video source")
        self._publish("connecting", "Opening the video source", force=True)

        cap = VideoSource(self.source)
        self._log(
            f"Camera connected: {cap.width}x{cap.height} at {cap.fps:.2f} fps",
            "info", "camera",
        )
        self._set_stage("camera", "connected", f"{cap.width}x{cap.height}")

        monitor = MortalityMonitor(
            fps=cap.fps,
            dead_after_seconds=self.dead_after,
            motion_threshold_px=self.motion_px,
        )
        notifier = None
        saved = {}
        try:
            saved = self.db.get_settings()
        except Exception:
            pass

        def saved_flag(key, default):
            value = saved.get(key)
            return default if value is None else str(value).lower() == "true"

        notify_enabled = saved_flag("notify_enabled", config.NOTIFY_ENABLED)
        use_sms = saved_flag("notify_sms", config.NOTIFY_SMS)
        use_push = saved_flag("notify_push", config.NOTIFY_PUSH)
        try:
            batch_seconds = float(saved.get("notify_batch", config.NOTIFY_BATCH_SECONDS))
        except (TypeError, ValueError):
            batch_seconds = config.NOTIFY_BATCH_SECONDS

        if notify_enabled and self.notify_mode != "off":
            notifier = MortalityNotifier(
                db=self.db,
                batch_seconds=batch_seconds,
                sms=use_sms,
                push=use_push,
                dry_run=(self.notify_mode == "dry"),
            )
        self._log(
            "Notifications " + ("on" if notifier else "off"),
            "info", "notification",
            f"mode={self.notify_mode} sms={use_sms} push={use_push} batch={batch_seconds}s",
        )
        missed = 0
        detection_errors = 0
        started = time.time()

        try:
            while not self.stop_event.is_set():
                if self.max_frames and self.frame_number >= self.max_frames:
                    break

                t0 = time.perf_counter()
                frame = cap.read()

                if frame is None:
                    missed += 1
                    if self.source_type == "file":
                        self._set_stage("frames", "idle", "The video file ended")
                        self._publish("idle", "The video file ended", force=True)
                        break
                    if missed >= MISSED_FRAME_LIMIT:
                        raise ConnectionError(
                            f"no frames received in {MISSED_FRAME_LIMIT} tries"
                        )
                    self._set_stage("frames", "stalled", "Waiting for the next frame")
                    self._publish("disconnected", "Waiting for frames", force=True)
                    time.sleep(0.2)
                    continue

                missed = 0
                self.frame_number += 1
                self.last_frame_at = datetime.now()
                self._set_stage("frames", "receiving", "Frames are arriving")

                try:
                    tracks = detector.track(frame)
                    detection_errors = 0
                    self._set_stage("detection", "processing", "YOLO is running")
                except Exception as error:
                    detection_errors += 1
                    self._set_stage("detection", "error", str(error))
                    self._log(
                        f"YOLO processing error on frame {self.frame_number}: {error}",
                        "error", "detection",
                    )
                    if detection_errors >= DETECTION_ERROR_LIMIT:
                        raise RuntimeError(
                            f"YOLO failed {DETECTION_ERROR_LIMIT} times in a row"
                        ) from error
                    time.sleep(0.1)
                    continue

                if self.target_classes is not None:
                    tracks = [t for t in tracks if t["label"] in self.target_classes]

                self.fish_detected = len(tracks)
                for t in tracks:
                    if t["track_id"] is not None:
                        self.seen_track_ids.add(t["track_id"])

                new_dead = monitor.update(tracks)
                self.fish_tracked = len(monitor.tracks)
                self._set_stage(
                    "tracking", "active", f"{self.fish_tracked} fish being followed"
                )
                self._set_stage(
                    "analysis", "active", f"{monitor.dead_count} mortality events"
                )

                annotated = draw_tracks(frame.copy(), tracks, monitor, show_conf=True)
                elapsed = max(time.time() - started, 1e-6)
                self.fps_avg = 0.9 * self.fps_avg + 0.1 * (self.frame_number / elapsed)
                self.latency_avg = (
                    0.9 * self.latency_avg + 0.1 * ((time.perf_counter() - t0) * 1000)
                )
                self._draw_hud(annotated, monitor)

                ok, jpeg = cv2.imencode(
                    ".jpg", annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 80]
                )
                if ok:
                    data = jpeg.tobytes()
                    self.hub.put(data)
                    if time.time() - self._last_frame_write > 1.0:
                        self.state.write_frame(data)
                        self._last_frame_write = time.time()

                for event in new_dead:
                    self._record_event(event, annotated, monitor, notifier)

                if notifier:
                    notifier.poll()

                self._publish("processing", "Monitoring live")
        finally:
            try:
                cap.release()
            except Exception:
                pass
            if notifier:
                notifier.flush()
            self._set_stage("camera", "disconnected", "The camera was closed")

    def _record_event(self, event, annotated, monitor, notifier):
        """Save one confirmed mortality event."""
        if self.source_type == "file":
            when = self.run_start + timedelta(seconds=event["video_seconds"])
        else:
            when = datetime.now()

        snapshot = config.SNAPSHOTS_DIR / f"{self.run_id}_ID{event['track_id']}.jpg"
        snapshot_path = None
        try:
            config.SNAPSHOTS_DIR.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(snapshot), annotated)
            snapshot_path = str(snapshot)
        except Exception as error:
            self._log(f"Could not save the snapshot: {error}", "warning", "detection")

        try:
            row_id = self.db.add_event(
                event, self.run_id, source=str(self.source),
                detected_at=when, snapshot_path=snapshot_path,
                camera_name=self.camera_name,
            )
        except Exception as error:
            self._log(f"Could not save the event: {error}", "error", "database")
            self._set_stage("database", "error", str(error))
            return

        if row_id is None:
            # Already saved in this run. Never count the same fish twice.
            return

        self.session_events += 1
        self._set_stage("database", "synced", f"{self.session_events} events saved")
        self._log(
            f"Mortality event #{row_id} confirmed for track {event['track_id']}",
            "warning", "analysis",
            f"video_seconds={event.get('video_seconds')}",
        )

        if notifier:
            notifier.add(when)

    def _shutdown(self):
        self._set_stage("camera", "disconnected", "The worker stopped")
        self._set_stage("frames", "idle", "No frames are arriving")
        self._publish("stopped", "Live monitoring stopped", force=True)
        if self.server is not None:
            try:
                self.server.stop()
            except Exception:
                pass
        self._log("Live monitoring session stopped", "info", "session")


def parse_args():
    p = argparse.ArgumentParser(description="Bangus live mortality monitoring")
    p.add_argument("--source", default=None, help="video file, RTSP URL, or webcam index")
    p.add_argument("--camera", default="Camera 1", help="name of the camera")
    p.add_argument("--db", default=None, help="database file to save events in")
    p.add_argument("--state-dir", default=None, help="folder for the live status")
    p.add_argument("--model", default=None, help="YOLO model file")
    p.add_argument("--conf", type=float, default=None, help="detection confidence")
    p.add_argument("--tracker", default=None, help="tracker config file")
    p.add_argument("--dead-after", type=float, default=None,
                   help="seconds motionless before a fish counts as dead")
    p.add_argument("--motion-px", type=float, default=None,
                   help="pixels of movement still counted as motionless")
    p.add_argument("--notify", choices=["live", "dry", "off"], default="live")
    p.add_argument("--port", type=int, default=None, help="port for the live video")
    p.add_argument("--max-frames", type=int, default=None, help="stop after N frames")
    return p.parse_args()


def main():
    args = parse_args()

    worker = LiveWorker(
        source=args.source or config.VIDEO_SOURCE,
        camera_name=args.camera,
        db_path=args.db or config.DB_PATH,
        state_dir=args.state_dir,
        model_path=args.model,
        conf=args.conf,
        tracker=args.tracker,
        dead_after=args.dead_after,
        motion_px=args.motion_px,
        notify=args.notify,
        port=args.port,
        max_frames=args.max_frames,
    )

    def request_stop(signum, frame):
        worker.stop_event.set()

    signal.signal(signal.SIGINT, request_stop)
    try:
        signal.signal(signal.SIGTERM, request_stop)
    except (AttributeError, ValueError):
        pass  # not every platform has SIGTERM

    print(f"Live monitoring started for {worker.camera_name} ({worker.source})")
    print(f"Status file: {worker.state.path}")
    print(f"Video stream: http://127.0.0.1:{worker.port}/stream.mjpg")
    worker.run()


if __name__ == "__main__":
    main()
