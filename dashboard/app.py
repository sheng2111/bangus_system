"""Bangus Mortality Monitor - dashboard entry point.

Run it with:

    streamlit run dashboard/app.py

The dashboard only reads the database and the live state folder. The
detection work happens in `runtime/worker.py`, which is a separate process.
"""

import sys
from datetime import datetime
from pathlib import Path

import streamlit as st

# Let this file import config, db, logic from the project root
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config
from db.database import Database
from runtime.controller import LiveController

st.set_page_config(
    page_title="Bangus Mortality Monitor", page_icon="🐟", layout="wide"
)

from dashboard import components  # noqa: E402  (needs the path above)
from dashboard.auth_gate import require_login, sign_out_button  # noqa: E402
from dashboard.views import (  # noqa: E402
    analytics,
    events,
    live,
    logs,
    overview,
    reports,
    settings,
)

# All colors, fonts, and spacing live in style.css next to this file
STYLE_FILE = Path(__file__).with_name("style.css")
st.markdown(f"<style>{STYLE_FILE.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)

PAGES = [
    ("Dashboard", overview.render),
    ("Live Monitoring", live.render),
    ("Event History", events.render),
    ("Analytics", analytics.render),
    ("Reports", reports.render),
    ("System Logs", logs.render),
    ("Settings", settings.render),
]

# Pages a "viewer" login may open. Admins can open everything.
VIEWER_PAGES = ("Dashboard", "Event History", "Analytics", "Reports")


class Context:
    """Everything the pages need from the application shell."""

    def __init__(self, db, db_path, controller, range_choice,
                 refresh_seconds, live_refresh_seconds, role="admin"):
        self.db = db
        self.db_path = db_path
        self.controller = controller
        self.range_choice = range_choice
        self.refresh_seconds = refresh_seconds
        self.live_refresh_seconds = live_refresh_seconds
        self.reviewer = config.REVIEWER_NAME
        self.role = role

    def live_state(self):
        state = dict(self.controller.status()["state"])
        frame = Path(config.LIVE_STATE_DIR) / "latest.jpg"
        state["frame_available"] = str(frame) if frame.exists() else None
        return state

    def seconds_since(self, iso_text):
        try:
            return int((datetime.now() - datetime.fromisoformat(iso_text)).total_seconds())
        except (TypeError, ValueError):
            return 0

    def save_camera_settings(self, name, source):
        if name and source:
            self.db.upsert_camera(name, source)
        self.db.set_settings({"active_camera": name, "camera_source": source})

    def detection_overrides(self):
        """The detection values the worker should use for this session."""
        settings = self.db.get_settings()
        overrides = {}
        if settings.get("conf"):
            overrides["conf"] = settings["conf"]
        if settings.get("dead_after"):
            overrides["dead_after"] = settings["dead_after"]
        if settings.get("motion_px"):
            overrides["motion_px"] = settings["motion_px"]
        return overrides


class ReadOnlyDatabase:
    """What a viewer gets: every read works, every change is refused.

    This is the safety net behind the hidden buttons. Even if a page forgets
    to hide a "confirm" or "save" button, a viewer's click cannot change data.
    """

    REFUSED = {
        "add_event", "update_review", "upsert_camera",
        "delete_camera", "set_settings", "delete_setting",
    }

    def __init__(self, db):
        self._db = db

    def __getattr__(self, name):
        if name in self.REFUSED:
            def refuse(*args, **kwargs):
                raise PermissionError("Viewers can only look. Sign in as admin to change this.")
            return refuse
        return getattr(self._db, name)


class HideDemoData:
    """Leaves demo (synthetic) rows out of every event list and count.

    Demo rows are made up by the seeder. They must never be mixed into the
    real numbers unless somebody switches them on on purpose.
    """

    def __init__(self, db):
        self._db = db

    def __getattr__(self, name):
        attr = getattr(self._db, name)
        if name in ("get_events", "count_events"):
            def read(*args, **kwargs):
                kwargs.setdefault("include_synthetic", False)
                return attr(*args, **kwargs)
            return read
        return attr


# If admin_password is set in .streamlit/secrets.toml, nothing below is shown
# until a valid password is entered. Without it, everyone is an admin.
role = require_login(components.fish_svg("#0E8FA3", "#7FD0D6", "#08324A"))
available_pages = [p for p in PAGES if role == "admin" or p[0] in VIEWER_PAGES]

# ---------- Sidebar ----------
st.sidebar.markdown(
    f'<div class="brand">{components.fish_svg("#0E8FA3", "#7FD0D6", "#08324A")}'
    '<div><div class="brand-name">Bangus Monitor</div>'
    '<div class="brand-tag">Cage mortality watch</div></div></div>',
    unsafe_allow_html=True,
)

section = st.sidebar.radio(
    "Section",
    [name for name, _ in available_pages],
    label_visibility="collapsed",
)

range_choice = st.sidebar.radio("Charts and photos show", ["All time", "Last 7 days", "Today"])
auto_refresh = st.sidebar.checkbox("Update automatically", value=True)
refresh_seconds = st.sidebar.slider(
    "Update every (seconds)", 2, 60, config.DASHBOARD_REFRESH_SECONDS,
    disabled=not auto_refresh,
)
st.sidebar.caption("The trend cards always use the full history. Times use this computer's clock.")
sign_out_button()

if role == "admin":
    include_demo = st.sidebar.checkbox(
        "Include demo data", value=False,
        help="Demo rows were made up by the seeder. They are never real detections.",
    )
else:
    include_demo = False

test_db = config.OUTPUTS_DIR / "pipeline_test.db"
default_db = test_db if test_db.exists() else config.DB_PATH
if role == "admin":
    with st.sidebar.expander("Advanced"):
        db_path = st.text_input("Database file", value=str(default_db))
else:
    db_path = str(default_db)

if not Path(db_path).exists():
    st.error(f"Database not found: {db_path}")
    st.info("Run main.py first so it creates and fills the database.")
    st.stop()

run_every = refresh_seconds if auto_refresh else None
live_refresh = config.LIVE_REFRESH_SECONDS if auto_refresh else None

db = Database(db_path)
if role != "admin":
    db = ReadOnlyDatabase(db)
if not include_demo:
    db = HideDemoData(db)
controller = LiveController(config.LIVE_STATE_DIR)

ctx = Context(
    db=db,
    db_path=db_path,
    controller=controller,
    range_choice=range_choice,
    refresh_seconds=run_every,
    live_refresh_seconds=live_refresh,
    role=role,
)

# ---------- Run the selected page ----------
page = next(render for name, render in available_pages if name == section)
page(ctx)