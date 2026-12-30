"""Drawing helpers for the annotated frames.

Kept apart from `main.py` so the live worker can draw the exact same
overlays on the frames it publishes.
"""

# BGR colors for each fish status
COLORS = {
    "moving": (0, 255, 0),
    "still": (0, 165, 255),
    "unknown": (200, 200, 200),
    "dead": (0, 0, 255),
}


def draw_tracks(frame, tracks, monitor, show_conf=False):
    """Draw the bounding box, tracking id and status of every fish."""
    import cv2

    for t in tracks:
        tid = t["track_id"]
        if tid is None:
            continue
        status = monitor.get_status(tid)
        color = COLORS[status]
        x1, y1, x2, y2 = map(int, t["box"])
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 3 if status == "dead" else 2)

        label = f"ID {tid} {t['label']} {status.upper()}"
        if show_conf and t.get("conf") is not None:
            label += f" {t['conf']:.0%}"
        cv2.putText(frame, label, (x1, max(y1 - 8, 15)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
    return frame
