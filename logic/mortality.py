import math


class MortalityMonitor:
    """Decides when a tracked fish is dead.

    A fish is confirmed dead when its position stays within
    `motion_threshold_px` of an anchor point for `dead_after_seconds`.
    Each track ID is reported dead only once.

    Time is measured in frames (not wall-clock), so it works the same for
    video files and live streams.
    """

    def __init__(
        self,
        fps,
        dead_after_seconds=10,
        motion_threshold_px=5,
        forget_after_seconds=5,
    ):
        self.fps = fps
        self.dead_after_frames = int(dead_after_seconds * fps)
        self.motion_threshold_px = motion_threshold_px
        self.forget_after_frames = int(forget_after_seconds * fps)

        self.frame_number = 0
        self.tracks = {}       # track_id -> state
        self.dead_ids = set()  # never removed, so no double counting

    @property
    def dead_count(self):
        return len(self.dead_ids)

    def get_status(self, track_id):
        """Return 'dead', 'still', 'moving', or 'unknown' for display."""
        if track_id in self.dead_ids:
            return "dead"
        state = self.tracks.get(track_id)
        if state is None:
            return "unknown"
        if self.frame_number - state["still_since"] > self.fps:  # still > 1 s
            return "still"
        return "moving"

    def update(self, tracks):
        """Call once per frame with the list from Detector.track().

        Returns a list of NEW dead-fish events found in this frame.
        """
        self.frame_number += 1
        new_dead = []

        for t in tracks:
            tid = t["track_id"]
            if tid is None:
                continue

            x1, y1, x2, y2 = t["box"]
            cx, cy = (x1 + x2) / 2, (y1 + y2) / 2

            state = self.tracks.get(tid)
            if state is None:
                # First time we see this ID
                self.tracks[tid] = {
                    "anchor": (cx, cy),
                    "still_since": self.frame_number,
                    "last_seen": self.frame_number,
                }
                continue

            state["last_seen"] = self.frame_number
            ax, ay = state["anchor"]
            distance = math.hypot(cx - ax, cy - ay)

            if distance > self.motion_threshold_px:
                # It moved: restart the stillness timer from here
                state["anchor"] = (cx, cy)
                state["still_since"] = self.frame_number
            elif tid not in self.dead_ids:
                still_frames = self.frame_number - state["still_since"]
                if still_frames >= self.dead_after_frames:
                    self.dead_ids.add(tid)
                    new_dead.append(
                        {
                            "track_id": tid,
                            "frame_number": self.frame_number,
                            "video_seconds": self.frame_number / self.fps,
                            "box": t["box"],
                            "center": (cx, cy),
                        }
                    )

        # Forget tracks that disappeared (dead_ids is kept)
        for tid in list(self.tracks):
            last_seen = self.tracks[tid]["last_seen"]
            if self.frame_number - last_seen > self.forget_after_frames:
                del self.tracks[tid]

        return new_dead