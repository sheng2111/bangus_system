import argparse
import time
from datetime import datetime, timedelta
from pathlib import Path

import cv2

import config
from capture.video_source import VideoSource
from db.database import Database
from detection.annotator import draw_tracks
from detection.detector import Detector
from logic.mortality import MortalityMonitor
from notifications.notifier import MortalityNotifier


def resolve_tracker(tracker):
    """Use the custom tracker file if it exists and isn't empty."""
    path = Path(str(tracker))
    if path.suffix == ".yaml" and path.is_absolute():
        if not path.exists() or path.stat().st_size == 0:
            print(f"WARNING: {path.name} is missing or empty; "
                  f"using default bytetrack.yaml")
            return "bytetrack.yaml"
    return str(tracker)


def parse_args():
    p = argparse.ArgumentParser(description="Bangus mortality detection")
    p.add_argument("--source", default=None, help="video file, RTSP URL, or webcam index")
    p.add_argument("--db", default=None, help="database file to save events in")
    p.add_argument("--dead-after", type=float, default=None,
                   help="seconds motionless before a fish counts as dead")
    p.add_argument("--motion-px", type=float, default=None,
                   help="pixels of movement still counted as motionless")
    p.add_argument("--notify", choices=["live", "dry", "off"], default="live",
                   help="live = really send, dry = only print messages, off = no alerts")
    p.add_argument("--notify-batch", type=float, default=None,
                   help="seconds to combine deaths into one message")
    p.add_argument("--no-window", action="store_true", help="run without the video window")
    p.add_argument("--max-frames", type=int, default=None, help="stop after N frames")
    return p.parse_args()


def main():
    args = parse_args()

    source = args.source or config.VIDEO_SOURCE
    db_path = args.db or config.DB_PATH
    dead_after = args.dead_after if args.dead_after is not None else config.DEAD_AFTER_SECONDS
    motion_px = args.motion_px if args.motion_px is not None else config.MOTION_THRESHOLD_PX
    show_window = config.SHOW_WINDOW and not args.no_window

    detector = Detector(
        config.MODEL_PATH,
        conf=config.CONF_THRESHOLD,
        tracker=resolve_tracker(config.TRACKER),
    )
    db = Database(db_path)
    run_id = db.new_run_id()
    run_start = datetime.now()
    config.SNAPSHOTS_DIR.mkdir(parents=True, exist_ok=True)

    notifier = None
    if config.NOTIFY_ENABLED and args.notify != "off":
        notifier = MortalityNotifier(
            db=db,
            batch_seconds=args.notify_batch,
            dry_run=(args.notify == "dry"),
        )

    is_file = Path(str(source)).is_file()

    print(f"Run ID      : {run_id}")
    print(f"Source      : {source}")
    print(f"Database    : {db_path}")
    print(f"Dead rule   : motionless {dead_after}s (movement under {motion_px}px)")
    print(f"Notifications: {args.notify if notifier else 'off'}")
    print("Press Q in the video window to quit.\n")

    started = time.time()
    frame_number = 0
    dead_total = 0

    try:
        with VideoSource(source) as src:
            monitor = MortalityMonitor(
                fps=src.fps,
                dead_after_seconds=dead_after,
                motion_threshold_px=motion_px,
            )

            for frame in src.frames():
                frame_number += 1
                if args.max_frames and frame_number > args.max_frames:
                    break

                tracks = detector.track(frame)

                if config.TARGET_CLASSES is not None:
                    tracks = [t for t in tracks if t["label"] in config.TARGET_CLASSES]

                new_dead = monitor.update(tracks)
                draw_tracks(frame, tracks, monitor)

                for event in new_dead:
                    # For a video file, place the event on a timeline starting at
                    # run start. For a live stream, use the real current time.
                    if is_file:
                        when = run_start + timedelta(seconds=event["video_seconds"])
                    else:
                        when = datetime.now()

                    snapshot = config.SNAPSHOTS_DIR / f"{run_id}_ID{event['track_id']}.jpg"
                    cv2.imwrite(str(snapshot), frame)

                    row_id = db.add_event(
                        event, run_id, source=str(source),
                        detected_at=when, snapshot_path=str(snapshot),
                    )
                    print(f"DEAD  fish ID {event['track_id']}  "
                          f"frame {event['frame_number']}  "
                          f"at {event['video_seconds']:.1f}s  "
                          f"saved as row {row_id}")

                    # Only notify for events that were really saved (not duplicates)
                    if notifier and row_id is not None:
                        notifier.add(when)

                if notifier:
                    notifier.poll()

                if show_window:
                    elapsed = max(time.time() - started, 1e-6)
                    cv2.putText(
                        frame,
                        f"Frame {frame_number}  Tracked: {len(tracks)}  "
                        f"DEAD: {monitor.dead_count}  {frame_number / elapsed:.1f} FPS",
                        (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2,
                    )
                    scale = config.DISPLAY_HEIGHT / frame.shape[0]
                    shown = cv2.resize(frame, None, fx=scale, fy=scale)
                    cv2.imshow("Bangus mortality monitor", shown)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break

            dead_total = monitor.dead_count
    finally:
        # Send any alert still waiting, even if the run was stopped early
        if notifier:
            notifier.flush()
        cv2.destroyAllWindows()

    print(f"\nDone. Frames processed: {frame_number}")
    print(f"Confirmed dead this run: {dead_total}")
    print(f"Events saved in: {db_path}")


if __name__ == "__main__":
    main()