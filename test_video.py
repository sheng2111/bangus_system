import cv2
import config
from capture.video_source import VideoSource

with VideoSource(config.VIDEO_SOURCE) as source:
    print(f"Source : {source.source}")
    print(f"Size   : {source.width} x {source.height}")
    print(f"FPS    : {source.fps}")
    print(f"Frames : {source.frame_count}")
    print("Press Q in the video window to quit.")

    delay = int(1000 / source.fps)

    for frame in source.frames():
        cv2.imshow("Bangus - video test", frame)
        if cv2.waitKey(delay) & 0xFF == ord("q"):
            break

cv2.destroyAllWindows()
