import math
import random

import config
from logic.mortality import MortalityMonitor

FPS = 25
TOTAL_FRAMES = 500  # 20 seconds
random.seed(1)


def box_at(cx, cy, size=40):
    return (cx - size / 2, cy - size / 2, cx + size / 2, cy + size / 2)


def jitter():
    """Detection noise: boxes wobble by about 1 pixel even on a still fish."""
    return random.uniform(-1, 1)


def fish_position(fish_id, frame):
    if fish_id == 1:
        # Always swimming
        return 300 + 150 * math.sin(frame / 20), 200 + 50 * math.cos(frame / 15)

    if fish_id == 2:
        # Swims, then stops for good at frame 50 -> should be DEAD
        f = min(frame, 50)
        return 100 + 3 * f + jitter(), 400 + jitter()

    if fish_id == 3:
        # Swims, then stops for good at frame 100 -> should be DEAD
        f = min(frame, 100)
        return 500 + 2 * f + jitter(), 600 + jitter()

    if fish_id == 4:
        # Pauses for 5 s (frames 100-225), then swims again -> NOT dead
        if frame < 100:
            return 100 + 2 * frame, 800
        if frame < 225:
            return 300 + jitter(), 800 + jitter()
        return 300 + 2 * (frame - 225), 800


monitor = MortalityMonitor(
    fps=FPS,
    dead_after_seconds=config.DEAD_AFTER_SECONDS,
    motion_threshold_px=config.MOTION_THRESHOLD_PX,
)

print(f"Rule: dead after {config.DEAD_AFTER_SECONDS}s still "
      f"(= {monitor.dead_after_frames} frames at {FPS} FPS)\n")

all_events = []
for frame in range(TOTAL_FRAMES):
    tracks = []
    for fish_id in (1, 2, 3, 4):
        x, y = fish_position(fish_id, frame)
        tracks.append({"track_id": fish_id, "box": box_at(x, y)})

    for event in monitor.update(tracks):
        all_events.append(event)
        print(f"DEAD  fish ID {event['track_id']}  "
              f"frame {event['frame_number']}  "
              f"at {event['video_seconds']:.1f}s")

print(f"\nTotal dead: {monitor.dead_count}")
print("Status at end:", {i: monitor.get_status(i) for i in (1, 2, 3, 4)})

reported = [e["track_id"] for e in all_events]
passed = set(reported) == {2, 3} and len(reported) == 2
print("\nTEST PASSED" if passed else "\nTEST FAILED")