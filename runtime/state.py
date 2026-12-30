"""Where the live worker publishes what it is doing.

The worker process writes:
  - `state.json`  : the current status and the live counters
  - `latest.jpg`  : the most recent annotated frame

The dashboard process reads those files. Nothing else is shared, so the two
processes can run on the same machine without any framework in between.
"""

import json
import os
import threading
from datetime import datetime
from pathlib import Path

STATE_FILE = "state.json"
FRAME_FILE = "latest.jpg"


class LiveState:
    """Reads and writes the live status folder."""

    def __init__(self, directory):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / STATE_FILE
        self.frame_path = self.dir / FRAME_FILE

    def publish(self, state):
        """Save the current status. The write is atomic so the dashboard
        never reads half a file."""
        payload = dict(state)
        payload["updated_at"] = datetime.now().isoformat(timespec="seconds")
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
        os.replace(tmp, self.path)
        return payload

    def read(self):
        """The last published status, or None when the worker never ran."""
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def write_frame(self, jpeg_bytes):
        """Save the most recent annotated frame."""
        tmp = self.frame_path.with_name(self.frame_path.name + ".tmp")
        tmp.write_bytes(jpeg_bytes)
        os.replace(tmp, self.frame_path)

    def read_frame(self):
        """The most recent annotated frame as bytes, or None."""
        try:
            return self.frame_path.read_bytes()
        except OSError:
            return None


class FrameHub:
    """Keeps the newest encoded frame in memory for the video server.

    The dashboard cannot read the worker's memory, so the worker also copies
    every frame to disk. This hub only feeds the local video server.
    """

    def __init__(self):
        self._condition = threading.Condition()
        self._data = None
        self._sequence = 0

    def put(self, jpeg_bytes):
        with self._condition:
            self._data = jpeg_bytes
            self._sequence += 1
            self._condition.notify_all()

    def wait_for_frame(self, last_sequence, timeout=1.0):
        """Wait until a frame newer than `last_sequence` is available.

        Returns (data, sequence). data is None when the timeout passed with
        no new frame.
        """
        with self._condition:
            if self._sequence == last_sequence:
                self._condition.wait(timeout)
            return self._data, self._sequence

    @property
    def sequence(self):
        with self._condition:
            return self._sequence
