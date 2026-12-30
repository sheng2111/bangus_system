"""A tiny local video server so the dashboard can show the live feed.

The worker pushes the newest annotated frame into a `FrameHub`. This server
exposes it as an MJPEG stream that any browser can display in a plain
`<img>` tag, which keeps the whole thing on the standard library.

    GET /stream.mjpg   continuous MJPEG stream
    GET /latest.jpg    the newest frame as a JPEG
    GET /status.json   the live status as JSON
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BOUNDARY = "frame"


class _Handler(BaseHTTPRequestHandler):
    hub = None
    state = None

    def log_message(self, *args):  # keep the console readable
        pass

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/stream.mjpg":
            self._stream()
        elif path == "/latest.jpg":
            self._latest()
        elif path == "/status.json":
            self._status()
        else:
            self.send_error(404, "Not found")

    def _stream(self):
        self.send_response(200)
        self.send_header(
            "Content-Type", f"multipart/x-mixed-replace; boundary={BOUNDARY}"
        )
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.end_headers()

        sequence = -1
        try:
            while True:
                data, sequence = self.hub.wait_for_frame(sequence, timeout=2.0)
                if data is None:
                    continue
                self.wfile.write(f"--{BOUNDARY}\r\n".encode())
                self.wfile.write(b"Content-Type: image/jpeg\r\n")
                self.wfile.write(f"Content-Length: {len(data)}\r\n\r\n".encode())
                self.wfile.write(data)
                self.wfile.write(b"\r\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass  # the browser closed the tab

    def _latest(self):
        data = self.hub.wait_for_frame(self.hub.sequence, timeout=1.0)[0]
        if data is None:
            self.send_error(503, "No frame yet")
            return
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _status(self):
        state = self.state.read() or {}
        body = json.dumps(state, default=str).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


class StreamServer:
    """Serves the live feed on the local machine."""

    def __init__(self, hub, state, host="127.0.0.1", port=8765):
        self.hub = hub
        self.state = state
        self.host = host
        self.port = port
        self._httpd = None
        self._thread = None

    def start(self):
        handler = type(
            "BoundHandler",
            (_Handler,),
            {"hub": self.hub, "state": self.state},
        )
        self._httpd = ThreadingHTTPServer((self.host, self.port), handler)
        self._httpd.daemon_threads = True
        self._thread = threading.Thread(
            target=self._httpd.serve_forever, daemon=True, name="stream-server"
        )
        self._thread.start()
        return self.port

    def stop(self):
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
