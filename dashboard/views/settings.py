"""Settings: cameras, detection, temporal rules and notifications."""

from pathlib import Path

import streamlit as st

import config
from dashboard.components import empty_state, note, page_header, section


def read_settings(ctx):
    return ctx.db.get_settings()


def camera_section(ctx, settings):
    st.markdown(
        section("Camera settings", "The cameras the system can watch."),
        unsafe_allow_html=True,
    )

    cameras = ctx.db.get_cameras()
    if not cameras:
        st.markdown(
            empty_state(
                "No cameras configured yet",
                "Add the first camera below so the live monitoring page can use it.",
            ),
            unsafe_allow_html=True,
        )

    for camera in cameras:
        with st.container(border=True):
            col1, col2, col3 = st.columns([2, 3, 1])
            with col1:
                st.markdown(f"**{camera['name']}**")
                st.caption(camera.get("location") or "No location given")
            with col2:
                st.code(camera["source"], language=None)
            with col3:
                if st.button("Remove", key=f"del_cam_{camera['id']}"):
                    ctx.db.delete_camera(camera["name"])
                    st.rerun()

    with st.expander("Add or update a camera", expanded=not cameras):
        col1, col2, col3 = st.columns([1, 2, 1])
        with col1:
            name = st.text_input("Camera name", value="Cage 1", key="settings_cam_name")
        with col2:
            source = st.text_input(
                "Connection",
                value="rtsp://user:password@192.168.1.10:554/stream1",
                key="settings_cam_source",
                help="An RTSP URL, a webcam number such as 0, or a path to a video file.",
            )
        with col3:
            enabled = st.checkbox("Enabled", value=True, key="settings_cam_enabled")
        location = st.text_input("Location (optional)", value="", key="settings_cam_location")

        if st.button("Save camera", type="primary", key="settings_cam_save"):
            if not name.strip() or not source.strip():
                st.error("A camera needs a name and a connection.")
            else:
                ctx.db.upsert_camera(
                    name.strip(), source.strip(), location.strip(), enabled
                )
                st.success(f"Camera {name.strip()} saved.")
                st.rerun()


def detection_section(ctx, settings):
    st.markdown(
        section(
            "Detection settings",
            "The YOLO model and how confident it has to be before it counts a fish.",
        ),
        unsafe_allow_html=True,
    )

    model_path = Path(config.MODEL_PATH)
    col1, col2, col3 = st.columns(3)
    with col1:
        st.markdown("**YOLO model**")
        st.code(config.MODEL_PATH, language=None)
        st.caption(
            "Loaded" if model_path.exists() else "File not found"
        )
    with col2:
        st.markdown("**Tracker**")
        st.code(config.TRACKER, language=None)
        st.caption("ByteTrack configuration")
    with col3:
        st.markdown("**Tracked classes**")
        if config.TARGET_CLASSES:
            st.write(", ".join(config.TARGET_CLASSES))
        else:
            st.write("Everything the model finds")
        st.caption(
            "No bangus model has been trained yet, so the placeholder weights "
            "are used and no detection accuracy can be claimed."
        )

    conf = st.number_input(
        "Confidence threshold",
        min_value=0.05,
        max_value=0.95,
        value=float(settings.get("conf", config.CONF_THRESHOLD)),
        step=0.05,
        key="settings_conf",
    )
    st.caption(
        f"The current default in config.py is {config.CONF_THRESHOLD}. "
        "A change here is used the next time monitoring starts."
    )
    return {"conf": str(conf)}


def temporal_section(ctx, settings):
    st.markdown(
        section(
            "Temporal analysis settings",
            "How long a fish has to stay still before it counts as dead.",
        ),
        unsafe_allow_html=True,
    )

    st.markdown(
        "The rules below are the research method of this project. Changing them "
        "changes what the system counts, so keep the values that were agreed "
        "with your adviser."
    )

    col1, col2 = st.columns(2)
    with col1:
        dead_after = st.number_input(
            "Seconds motionless before a fish counts as dead",
            min_value=1.0,
            max_value=300.0,
            value=float(settings.get("dead_after", config.DEAD_AFTER_SECONDS)),
            step=1.0,
            key="settings_dead_after",
        )
    with col2:
        motion_px = st.number_input(
            "Movement still counted as motionless (pixels)",
            min_value=0.0,
            max_value=100.0,
            value=float(settings.get("motion_px", config.MOTION_THRESHOLD_PX)),
            step=1.0,
            key="settings_motion_px",
        )

    st.markdown(
        "**Time of day buckets**\n\n"
        f"- Morning: {config.MORNING[0]:02d}:00 to {config.MORNING[1] - 1:02d}:59\n"
        f"- Afternoon: {config.AFTERNOON[0]:02d}:00 to {config.AFTERNOON[1] - 1:02d}:59\n"
        f"- Evening: {config.EVENING[0]:02d}:00 to {config.EVENING[1] - 1:02d}:59\n"
        "- Night: 00:00 to 04:59"
    )

    return {
        "dead_after": str(dead_after),
        "motion_px": str(motion_px),
    }


def notification_section(ctx, settings):
    st.markdown(
        section("Notification settings", "How the system tells you about deaths."),
        unsafe_allow_html=True,
    )

    col1, col2, col3 = st.columns(3)
    with col1:
        enabled = st.checkbox(
            "Notifications enabled",
            value=settings.get("notify_enabled", str(config.NOTIFY_ENABLED)).lower() == "true",
            key="settings_notify_enabled",
        )
    with col2:
        sms = st.checkbox(
            "Send SMS",
            value=settings.get("notify_sms", str(config.NOTIFY_SMS)).lower() == "true",
            key="settings_notify_sms",
        )
    with col3:
        push = st.checkbox(
            "Send push notification",
            value=settings.get("notify_push", str(config.NOTIFY_PUSH)).lower() == "true",
            key="settings_notify_push",
        )

    batch = st.number_input(
        "Combine deaths into one message within (seconds)",
        min_value=0,
        max_value=3600,
        value=int(settings.get("notify_batch", config.NOTIFY_BATCH_SECONDS)),
        step=5,
        key="settings_notify_batch",
    )
    st.caption(
        "The SMS provider and the push topic are read from the .env file, so no "
        "secret is ever shown here."
    )

    return {
        "notify_enabled": str(enabled),
        "notify_sms": str(sms),
        "notify_push": str(push),
        "notify_batch": str(batch),
    }


def render(ctx):
    st.markdown(
        page_header(
            "Settings",
            "Cameras, detection, the temporal rules and notifications.",
        ),
        unsafe_allow_html=True,
    )

    settings = read_settings(ctx)

    camera_section(ctx, settings)
    detection = detection_section(ctx, settings)
    temporal = temporal_section(ctx, settings)
    notifications = notification_section(ctx, settings)

    st.divider()
    col1, col2 = st.columns([1, 3])
    with col1:
        if st.button("Save settings", type="primary", key="settings_save"):
            values = {}
            values.update(detection)
            values.update(temporal)
            values.update(notifications)
            ctx.db.set_settings(values)
            st.success("Settings saved. They are used the next time monitoring starts.")
            st.rerun()
    with col2:
        st.markdown(
            note(
                "The defaults in <b>config.py</b> are never overwritten. The values "
                "saved here only apply while the monitoring worker is running."
            ),
            unsafe_allow_html=True,
        )
