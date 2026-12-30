import cv2


class VideoSource:
    """Reads frames from a video file, webcam index, or RTSP URL."""

    def __init__(self, source):
        # A webcam index like "0" arrives as a string; convert it to int.
        if isinstance(source, str) and source.isdigit():
            source = int(source)

        self.source = source
        self.cap = cv2.VideoCapture(source)

        if not self.cap.isOpened():
            raise RuntimeError(f"Could not open video source: {source}")

        self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 25.0
        self.width = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.height = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self.frame_count = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT))

    def read(self):
        """Return the next frame, or None when the video ends."""
        ok, frame = self.cap.read()
        if not ok:
            return None
        return frame

    def frames(self):
        """Loop over every frame: for frame in source.frames(): ..."""
        while True:
            frame = self.read()
            if frame is None:
                break
            yield frame

    def release(self):
        self.cap.release()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.release()