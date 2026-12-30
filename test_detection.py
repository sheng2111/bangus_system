import cv2
import config
from capture.video_source import VideoSource
from detection.detector import Detector

DISPLAY_HEIGHT = 720  # your video is portrait, so shrink it to fit the screen

detector = Detector(config.MODEL_PATH, conf=config.CONF_THRESHOLD)
print("Model classes:", len(detector.class_names))

with VideoSource(config.VIDEO_SOURCE) as source:
    delay = 1
    frame_number = 0

    for frame in source.frames():
        frame_number += 1
        detections = detector.detect(frame)

        # Draw each detection on the frame
        for d in detections:
            x1, y1, x2, y2 = map(int, d["box"])
            text = f'{d["label"]} {d["conf"]:.2f}'
            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
            cv2.putText(frame, text, (x1, max(y1 - 8, 15)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)

        cv2.putText(frame, f"Frame {frame_number}  Detections: {len(detections)}",
                    (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)

        # Resize for display only (detection already ran on the full frame)
        scale = DISPLAY_HEIGHT / frame.shape[0]
        shown = cv2.resize(frame, None, fx=scale, fy=scale)
        cv2.imshow("Bangus - detection test", shown)

        if cv2.waitKey(delay) & 0xFF == ord("q"):
            break

cv2.destroyAllWindows()