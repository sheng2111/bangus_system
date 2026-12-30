from collections import defaultdict, deque

import cv2
import config
from capture.video_source import VideoSource
from detection.detector import Detector

DISPLAY_HEIGHT = 720
TRAIL_LENGTH = 30  # how many past positions to remember per ID

detector = Detector(
    config.MODEL_PATH,
    conf=config.CONF_THRESHOLD,
    tracker=config.TRACKER,
)

trails = defaultdict(lambda: deque(maxlen=TRAIL_LENGTH))
seen_ids = set()

with VideoSource(config.VIDEO_SOURCE) as source:
    frame_number = 0

    for frame in source.frames():
        frame_number += 1
        tracks = detector.track(frame)

        for t in tracks:
            if t["track_id"] is None:
                continue

            x1, y1, x2, y2 = map(int, t["box"])
            cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
            tid = t["track_id"]

            seen_ids.add(tid)
            trails[tid].append((cx, cy))

            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
            cv2.putText(frame, f'ID {tid} {t["label"]}', (x1, max(y1 - 8, 15)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)

            # Draw the trail
            points = list(trails[tid])
            for i in range(1, len(points)):
                cv2.line(frame, points[i - 1], points[i], (0, 200, 255), 2)

        cv2.putText(
            frame,
            f"Frame {frame_number}  Tracked now: {len(tracks)}  Unique IDs: {len(seen_ids)}",
            (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2,
        )

        scale = DISPLAY_HEIGHT / frame.shape[0]
        shown = cv2.resize(frame, None, fx=scale, fy=scale)
        cv2.imshow("Bangus - tracking test", shown)

        if cv2.waitKey(1) & 0xFF == ord("q"):
            break

cv2.destroyAllWindows()
print(f"Done. Unique IDs seen: {len(seen_ids)}")