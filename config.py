from pathlib import Path

# ---------- Paths ----------
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
MODELS_DIR = BASE_DIR / "models"
OUTPUTS_DIR = BASE_DIR / "outputs"
SNAPSHOTS_DIR = OUTPUTS_DIR / "snapshots"
DB_PATH = BASE_DIR / "db" / "bangus.db"

# ---------- Video source ----------
# Placeholder video for now. Later this can be an RTSP URL, e.g.
# "rtsp://user:pass@192.168.1.10:554/stream1", or 0 for a webcam.
VIDEO_SOURCE = str(DATA_DIR / "sample.mp4")
# Name shown for the camera in the dashboard and in the event records.
CAMERA_NAME = "Camera 1"

# ---------- Live monitoring ----------
# Folder where the worker publishes its status and the annotated frames.
LIVE_STATE_DIR = OUTPUTS_DIR / "live"
# Local port for the live video stream (http://127.0.0.1:PORT/stream.mjpg).
LIVE_STREAM_PORT = 8765
# How often the dashboard reloads the live view, in seconds.
LIVE_REFRESH_SECONDS = 2
# How often the dashboard reloads the other pages, in seconds.
DASHBOARD_REFRESH_SECONDS = 5

# ---------- Model ----------
# Pretrained weights for now; replace with your own trained model later.
MODEL_PATH = str(MODELS_DIR / "yolo11n.pt")
CONF_THRESHOLD = 0.4
TRACKER = str(BASE_DIR / "trackers" / "bytetrack_custom.yaml")

# Only track these class names. None = track everything the model finds.
# After training on bangus, set this to e.g. ["bangus"].
TARGET_CLASSES = None

# ---------- Mortality logic ----------
# A fish counts as dead after being motionless this many seconds.
DEAD_AFTER_SECONDS = 10
# Movement below this many pixels counts as "motionless".
MOTION_THRESHOLD_PX = 5

# ---------- Operator thresholds ----------
# Used by the dashboard to say how worried the operator should be about the
# number of deaths counted today.
STATUS_WATCH_AT = 1
STATUS_ALERT_AT = 10
# Name written in the audit trail when somebody reviews an event.
REVIEWER_NAME = "operator"

# ---------- Time-of-day buckets ----------
MORNING = (5, 12)     # 05:00 to 11:59
AFTERNOON = (12, 18)  # 12:00 to 17:59
EVENING = (18, 24)    # 18:00 to 23:59
# Anything from 00:00 to 04:59 is counted as "night".

# ---------- Notifications ----------
# Secrets (API key, phone numbers, topic) live in the .env file, not here.
NOTIFY_ENABLED = True
NOTIFY_SMS = True
NOTIFY_PUSH = True
# Deaths within this window are combined into ONE message.
NOTIFY_BATCH_SECONDS = 60

# ---------- Display ----------
SHOW_WINDOW = True
DISPLAY_HEIGHT = 720
DASHBOARD_REFRESH_SECONDS = 5