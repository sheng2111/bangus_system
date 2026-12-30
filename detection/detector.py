from ultralytics import YOLO


class Detector:
    """Wraps a YOLO model. Takes a frame, returns detections or tracks."""

    def __init__(self, model_path, conf=0.4, tracker="bytetrack.yaml"):
        self.model = YOLO(model_path)
        self.conf = conf
        self.tracker = tracker
        self.class_names = self.model.names  # {0: 'person', 1: 'bicycle', ...}

    def _parse(self, results, with_ids):
        detections = []
        boxes = results.boxes

        # When nothing is tracked yet, boxes.id is None
        ids = None
        if with_ids and boxes.id is not None:
            ids = boxes.id.int().tolist()

        for i, box in enumerate(boxes):
            x1, y1, x2, y2 = box.xyxy[0].tolist()
            class_id = int(box.cls[0])
            detections.append(
                {
                    "box": (x1, y1, x2, y2),
                    "conf": float(box.conf[0]),
                    "class_id": class_id,
                    "label": self.class_names[class_id],
                    "track_id": ids[i] if ids is not None else None,
                }
            )
        return detections

    def detect(self, frame):
        """Detect objects in one frame (no IDs)."""
        results = self.model.predict(frame, conf=self.conf, verbose=False)[0]
        return self._parse(results, with_ids=False)

    def track(self, frame):
        """Detect AND track objects. Call once per frame, in order.

        Each detection has a "track_id" that stays the same for the same
        object across frames.
        """
        results = self.model.track(
            frame,
            conf=self.conf,
            tracker=self.tracker,
            persist=True,  # keep tracker memory between frames
            verbose=False,
        )[0]
        return self._parse(results, with_ids=True)