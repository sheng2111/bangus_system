"""Live Monitoring: the camera, the detections and the events as they happen."""

from datetime import datetime
from pathlib import Path

import streamlit as st

import config
from dashboard.components import (
    empty_state,
    event_datetime,
    event_period,
    kpi,
    kpi_grid,
    note,
    page_header,
    period_pill,
    review_pill,
    section,
    status_pill,
    time_text,
    when_text,
)
from runtime.controller import LiveController

STAGE_LABELS = [
    ("camera", "CCTV connection"),
    ("frames", "Frame reception"),
    ("detection", "YOLO inference"),
    ("tracking", "Object tracking"),
    ("analysis", "Temporal analysis"),
    ("database", "Database sync"),
]


def render_controls(ctx):
    """Start, stop and configure the monitoring worker."""
    cameras = ctx.db.get_cameras()
    settings = ctx.db.get_settings()

    options = [c["name"] for c in cameras]
    active = settings.get("active_camera")
    if active not in options:
        active = options[0] if options else None

    col_a, col_b = st.columns([2, 3])
    with col_a:
        if cameras:
            chosen = st.selectbox(
                "Camera",
                options,
                index=options.index(active) if active in options else 0,
                key="live_camera",
            )
            camera = next(c for c in cameras if c["name"] == chosen)
            default_source = camera["source"]
        else:
            chosen = st.text_input("Camera name", value=config.CAMERA_NAME, key="live_camera")
            camera = None
            default_source = settings.get("camera_source", config.VIDEO_SOURCE)

    with col_b:
        source = st.text_input(
            "Video source (RTSP URL, webcam number, or file path)",
            value=st.session_state.get("live_source", default_source),
            key="live_source",
            help="For a CCTV camera use something like rtsp://user:pass@192.168.1.10:554/stream1",
        )

    notify_mode = st.selectbox(
        "Notifications while monitoring",
        ["live", "dry", "off"],
        index=0,
        key="live_notify",
        help="live really sends the alerts, dry only prints them, off sends nothing.",
    )

    running = ctx.controller.is_running()
    col1, col2, col3 = st.columns([1, 1, 3])
    with col1:
        if not running:
            if st.button("Start monitoring", type="primary", key="live_start"):
                ctx.save_camera_settings(chosen, source)
                started, message = ctx.controller.start(
                    source=source,
                    camera_name=chosen,
                    db_path=ctx.db_path,
                    notify=notify_mode,
                    port=config.LIVE_STREAM_PORT,
                    overrides=ctx.detection_overrides(),
                )
                if started:
                    st.success(message)
                else:
                    st.error(message)
                st.rerun()
        else:
            if st.button("Stop monitoring", key="live_stop"):
                stopped, message = ctx.controller.stop(db_path=ctx.db_path)
                st.info(message) if stopped else st.warning(message)
                st.rerun()
    with col2:
        if running:
            if st.button("Restart connection", key="live_restart"):
                ctx.save_camera_settings(chosen, source)
                started, message = ctx.controller.restart(
                    source=source,
                    camera_name=chosen,
                    db_path=ctx.db_path,
                    notify=notify_mode,
                    port=config.LIVE_STREAM_PORT,
                    overrides=ctx.detection_overrides(),
                )

                st.success(message) if started else st.error(message)
                st.rerun()

    with col3:
        if running:
            st.caption(
                "The worker is running in the background. "
                "It keeps processing even when this tab is closed."
            )


def read_latest_frame(path):
    """The last annotated frame as bytes, or None if it is missing or half-written."""
    if not path:
        return None
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    # A complete JPEG starts with FFD8 and ends with FFD9
    if len(data) < 4 or data[:2] != b"\xff\xd8" or data[-2:] != b"\xff\xd9":
        return None
    return data


def render_video(ctx, state, running):
    """The live picture with the YOLO overlay drawn by the worker.

    The picture is the latest annotated frame the worker saved, shown through
    the dashboard itself. That way it works from any device that can open the
    dashboard (a phone, another computer) and it sits behind the same login.
    """
    frame = read_latest_frame(state.get("frame_available"))

    if running:
        if frame:
            st.image(frame)
        else:
            st.caption("Waiting for the first frame.")
        last = state.get("last_frame_at")
        if last:
            dt = datetime.fromisoformat(last)
            st.caption(
                f"Last frame received {dt.strftime('%I:%M:%S %p').lstrip('0')} "
                f"({ctx.seconds_since(last)} seconds ago). "
                "Boxes, labels and confidences are drawn by the detector itself. "
                f"The picture refreshes every {config.LIVE_REFRESH_SECONDS} seconds."
            )
    else:
        st.markdown(
            empty_state(
                "The camera is not connected",
                "Start the monitoring worker above to see the live feed with the "
                "detection overlay.",
            ),
            unsafe_allow_html=True,
        )
        if frame:
            st.image(frame)
            st.caption("This is the last frame that was received.")


def render_stats(ctx, state, running):
    if not running:
        values = [
            ("Fish detected", "-", "The worker is not running", "#9fb4c0"),
            ("Fish tracked", "-", "The worker is not running", "#9fb4c0"),
            ("Suspected events", "-", "Nothing is being processed", "#9fb4c0"),
            ("Confirmed events", ctx.db.count_events(review_status="confirmed"),
             "Confirmed by a reviewer", "#2e9e6b"),
            ("Latest detection", "-", "No detection yet", "#9fb4c0"),
            ("Processing speed", "-", "FPS", "#9fb4c0"),
            ("Processing latency", "-", "Per frame", "#9fb4c0"),
        ]
    else:
        last = state.get("last_frame_at")
        latest = time_text(datetime.fromisoformat(last)) if last else "-"
        values = [
            ("Fish detected", state.get("fish_detected", 0),
             "In the current frame", "#0b6e8a"),
            ("Fish tracked", state.get("fish_tracked", 0),
             "Identities being followed", "#0b6e8a"),
            ("Suspected events", state.get("suspected_events", 0),
             "Flagged by the temporal rules", "#f2a541"),
            ("Confirmed events", state.get("confirmed_events") or 0,
             "Confirmed by a reviewer", "#2e9e6b"),
            ("Latest detection", latest, "Time of the last frame", "#0b6e8a"),
            ("Processing speed", f"{state.get('fps', 0):.1f} FPS",
             "Frames processed per second", "#0b6e8a"),
            ("Processing latency", f"{state.get('latency_ms', 0):.0f} ms",
             "Time per frame", "#0b6e8a"),
        ]

    st.markdown(
        section(
            "Live statistics",
            "Fish counts come from the detector. Event counts come from the database.",
        )
        + kpi_grid([kpi(label, value, sub, accent) for label, value, sub, accent in values]),
        unsafe_allow_html=True,
    )


def render_stages(state, running):
    """The six steps of the pipeline, each with its own status."""
    stages = state.get("stages", {}) or {}
    cards = []
    for key, label in STAGE_LABELS:
        stage = stages.get(key, {})
        status = stage.get("status", "idle")
        if not running:
            status = "idle"
        cards.append(
            f'<div class="stage-card">'
            f'<div class="stage-name">{label}</div>'
            f'{status_pill(status)}'
            f'<div class="stage-message">{stage.get("message", "-")}</div>'
            "</div>"
        )

    st.markdown(
        section(
            "Monitoring status",
            "A connected camera does not mean the detection engine is working. "
            "Each step is checked on its own.",
        )
        + f'<div class="stage-grid">{"".join(cards)}</div>',
        unsafe_allow_html=True,
    )


def render_activity(ctx, state, running):
    """Events recorded during the current session."""
    st.markdown(
        section(
            "Live mortality activity",
            "Events recorded by the running worker. The list updates on its own.",
        ),
        unsafe_allow_html=True,
    )

    run_id = state.get("run_id")
    if not running or not run_id:
        st.markdown(
            empty_state(
                "Nothing is being monitored",
                "Start the worker to see new mortality events here.",
            ),
            unsafe_allow_html=True,
        )
        return

    events = ctx.db.get_events(limit=50)
    session_events = [e for e in events if e.get("run_id") == run_id]

    if not session_events:
        st.markdown(
            empty_state(
                "No mortality events in this session yet",
                "Every event the temporal rules confirm will show up here.",
            ),
            unsafe_allow_html=True,
        )
        return

    now = datetime.now()
    for event in session_events[:6]:
        cols = st.columns([1, 3])
        with cols[0]:
            snapshot = event.get("snapshot_path")
            if snapshot and Path(snapshot).exists():
                st.image(snapshot)
            else:
                st.markdown('<div class="nophoto">No photo</div>', unsafe_allow_html=True)
        with cols[1]:
            dt = event_datetime(event)
            st.markdown(
                f"**Event #{event['id']}** &middot; {when_text(dt, now)}",
                unsafe_allow_html=True,
            )
            st.markdown(
                f"Tracking ID {event['track_id']} &middot; "
                f"video time {event.get('video_seconds') or 0:.1f}s &middot; "
                f"{event.get('camera_name') or 'Camera'}",
                unsafe_allow_html=True,
            )
            st.markdown(
                f"{period_pill(event_period(event))} "
                f"{review_pill(event.get('review_status', 'pending'))}",
                unsafe_allow_html=True,
            )


def render_body(ctx):
    state = ctx.live_state()
    running = ctx.controller.is_running()

    render_video(ctx, state, running)
    render_stats(ctx, state, running)
    render_stages(state, running)
    render_activity(ctx, state, running)


def render(ctx):
    st.markdown(
        page_header(
            "Live Monitoring",
            "The camera, the detections and the mortality events as they happen.",
        ),
        unsafe_allow_html=True,
    )

    render_controls(ctx)
    st.divider()
    st.fragment(run_every=ctx.live_refresh_seconds)(render_body)(ctx)