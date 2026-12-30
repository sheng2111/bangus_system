"""Shared pieces of the dashboard.

Every page uses these helpers so the look stays the same everywhere: the
same cards, the same status colours, the same way of writing a date.
"""

import html
from datetime import datetime, timedelta
from pathlib import Path

import streamlit as st

import config
from logic.trends import PERIODS, period_of_hour

# ---------- Colours ----------
PERIOD_COLORS = {
    "morning": "#F6B93B",
    "afternoon": "#F08A3C",
    "evening": "#4A5BA8",
    "night": "#1F2B4D",
}
PERIOD_TEXT = {
    "morning": "#0B2B3C",
    "afternoon": "#0B2B3C",
    "evening": "#FFFFFF",
    "night": "#FFFFFF",
}
PERIOD_RANGES = {
    "morning": config.MORNING,
    "afternoon": config.AFTERNOON,
    "evening": config.EVENING,
    "night": (0, config.MORNING[0]),
}

# Status of a camera, a stage or a worker.
STATUS_STYLES = {
    "connected": ("#2e9e6b", "#e3f6ee", "Connected"),
    "receiving": ("#2e9e6b", "#e3f6ee", "Receiving"),
    "processing": ("#0b6e8a", "#e3f0f5", "Processing"),
    "active": ("#0b6e8a", "#e3f0f5", "Active"),
    "synced": ("#2e9e6b", "#e3f6ee", "Synced"),
    "idle": ("#5f7a88", "#eef2f4", "Idle"),
    "connecting": ("#f2a541", "#fff3db", "Connecting"),
    "reconnecting": ("#f2a541", "#fff3db", "Reconnecting"),
    "disconnected": ("#5f7a88", "#eef2f4", "Disconnected"),
    "stalled": ("#f2a541", "#fff3db", "Stalled"),
    "stopped": ("#5f7a88", "#eef2f4", "Stopped"),
    "warning": ("#f2a541", "#fff3db", "Warning"),
    "error": ("#e4572e", "#fde6e1", "Error"),
    "critical": ("#b8341a", "#fde6e1", "Critical"),
    "unknown": ("#5f7a88", "#eef2f4", "Unknown"),
}

# Review status of a mortality event.
REVIEW_LABELS = {
    "pending": "Awaiting review",
    "confirmed": "Confirmed",
    "dismissed": "Dismissed",
}
REVIEW_STYLES = {
    "pending": ("#f2a541", "#fff3db"),
    "confirmed": ("#2e9e6b", "#e3f6ee"),
    "dismissed": ("#5f7a88", "#eef2f4"),
}
CLASSIFICATION_LABELS = {
    "suspected_mortality": "Suspected mortality",
    "confirmed_mortality": "Confirmed mortality",
    "false_positive": "False detection",
}


# ---------- Formatting ----------

def fmt_hour(hour):
    hour = hour % 24
    suffix = "AM" if hour < 12 else "PM"
    return f"{hour % 12 or 12} {suffix}"


def hours_text(period):
    start, end = PERIOD_RANGES[period]
    return f"{fmt_hour(start)} to {fmt_hour(end)}"


def parse_time(text):
    return datetime.fromisoformat(text)


def time_text(dt):
    return dt.strftime("%I:%M %p").lstrip("0")


def date_text(dt):
    return dt.strftime("%d %b %Y")


def day_text(dt, now=None):
    now = now or datetime.now()
    today = now.date()
    if dt.date() == today:
        return "Today"
    if dt.date() == today - timedelta(days=1):
        return "Yesterday"
    return f"{dt.strftime('%a, %b')} {dt.day}"


def when_text(dt, now=None):
    return f"{day_text(dt, now)}, {time_text(dt)}"


def ago_text(dt, now=None):
    now = now or datetime.now()
    seconds = (now - dt).total_seconds()
    if seconds < 60:
        return "just now"
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"{minutes} min ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} hour{'s' if hours != 1 else ''} ago"
    days = hours // 24
    return f"{days} day{'s' if days != 1 else ''} ago"


def event_period(event):
    return period_of_hour(event.get("hour", 0))


def event_datetime(event):
    try:
        return parse_time(event["detected_at"])
    except (KeyError, ValueError):
        return None


# ---------- Small HTML pieces ----------

def esc(value):
    return html.escape(str(value), quote=True)


def page_header(title, subtitle=""):
    sub = f'<div class="page-sub">{esc(subtitle)}</div>' if subtitle else ""
    return f'<div class="page-head"><h1>{esc(title)}</h1>{sub}</div>'


def section(title, subtitle=""):
    sub = f'<div class="section-sub">{esc(subtitle)}</div>' if subtitle else ""
    return f'<div class="section-head"><div class="section-title">{esc(title)}</div>{sub}</div>'


def status_pill(status, label=None):
    """A small coloured label for a status."""
    color, background, default_label = STATUS_STYLES.get(
        str(status).lower(), STATUS_STYLES["unknown"]
    )
    text = label or default_label
    return (
        f'<span class="pill" style="background:{background};color:{color};'
        f'border-color:{color}">{esc(text)}</span>'
    )


def review_pill(status):
    color, background = REVIEW_STYLES.get(status, REVIEW_STYLES["pending"])
    label = REVIEW_LABELS.get(status, status)
    return (
        f'<span class="pill" style="background:{background};color:{color};'
        f'border-color:{color}">{esc(label)}</span>'
    )


def period_pill(period):
    return (
        f'<span class="pill" style="background:{PERIOD_COLORS[period]};'
        f'color:{PERIOD_TEXT[period]};border-color:{PERIOD_COLORS[period]}">'
        f'{esc(period.capitalize())}</span>'
    )


def kpi(label, value, sub="", accent="#0e8fa3"):
    sub_html = f'<div class="kpi-sub">{sub}</div>' if sub else ""
    return (
        f'<div class="kpi" style="border-left-color:{accent}">'
        f'<div class="kpi-label">{esc(label)}</div>'
        f'<div class="kpi-value">{esc(value)}</div>'
        f"{sub_html}</div>"
    )


def kpi_grid(cards):
    return f'<div class="kpi-grid">{"".join(cards)}</div>'


def empty_state(title, hint=""):
    hint_html = f'<div class="empty-hint">{esc(hint)}</div>' if hint else ""
    return f'<div class="empty"><b>{esc(title)}</b>{hint_html}</div>'


def demo_banner(rows):
    """Shown whenever the table below it contains synthetic rows."""
    if not rows:
        return ""
    if not any(int(r.get("is_synthetic", 0) or 0) for r in rows):
        return ""
    return (
        '<div class="demo-banner"><b>DEMO DATA</b> These rows were made up by the '
        "seeder to show how the system works. They are not research results and "
        "must not be reported as real detections.</div>"
    )


def note(text):
    return f'<div class="note">{text}</div>'


def fish_svg(body="#E6F6F8", line="#9CCBD6", eye="#08324A"):
    return (
        '<svg viewBox="0 0 124 48" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
        f'<path d="M4 24 C20 6 60 4 88 20 L116 6 C110 16 110 32 116 42 L88 28 C60 44 20 42 4 24 Z" fill="{body}"/>'
        f'<path d="M34 24 C52 17 70 18 86 24" stroke="{line}" stroke-width="2" fill="none" stroke-linecap="round"/>'
        f'<circle cx="22" cy="21" r="3" fill="{eye}"/>'
        "</svg>"
    )


def trend_card(label, days, current, previous, biggest):
    """A count card with the comparison against the period before it."""
    diff = current - previous
    compare = "yesterday" if days == 1 else f"the previous {days} days"

    if diff > 0:
        delta = f'<span class="delta up">&#9650; {diff} more than {compare}</span>'
    elif diff < 0:
        delta = f'<span class="delta down">&#9660; {-diff} fewer than {compare}</span>'
    else:
        delta = f'<span class="delta flat">Same as {compare}</span>'

    sub = "since midnight" if days == 1 else f"about {current / days:.1f} per day"

    if biggest == 0:
        fill = 0
    else:
        fill = current / biggest * 100
        if current > 0:
            fill = max(fill, 3)  # keep a visible sliver for small counts

    return (
        '<div class="kpi trend">'
        f'<div class="kpi-label">{esc(label)}</div>'
        f'<div class="kpi-value">{current}</div>'
        f'<div class="kpi-sub">{esc(sub)}</div>'
        f'<div class="bar-track"><div class="bar-fill" style="width:{fill:.0f}%"></div></div>'
        f"{delta}</div>"
    )


def status_banner(count, watch_at, alert_at):
    """The big coloured banner at the top of the dashboard."""
    verb = "was" if count == 1 else "were"
    if count >= alert_at:
        level, icon, title = "alert", "!", "Take action"
        text = (
            f"{count} dead fish {verb} detected today. "
            "Please check your cages as soon as you can."
        )
    elif count >= watch_at:
        level, icon, title = "watch", "!", "Keep watch"
        text = (
            f"{count} dead fish {verb} detected today. "
            "Look at the photos below and check the affected cage."
        )
    else:
        level, icon, title = "calm", "&#10003;", "All calm"
        text = "No dead fish detected today. Keep up the good work."

    return (
        f'<div class="status status-{level}">'
        f'<div class="status-icon">{icon}</div>'
        f'<div><div class="status-title">{esc(title)}</div>'
        f'<div class="status-text">{esc(text)}</div></div></div>'
    )


# ---------- Evidence ----------

def evidence_exists(event):
    snapshot = event.get("snapshot_path")
    return bool(snapshot) and Path(snapshot).exists()


def show_evidence(event, width=None):
    """Show the photo of an event, or a clear note when there is none."""
    if evidence_exists(event):
        if width:
            st.image(event["snapshot_path"], width=width)
        else:
            st.image(event["snapshot_path"])
        return True
    st.markdown(
        '<div class="nophoto">No photo was saved for this event</div>',
        unsafe_allow_html=True,
    )
    return False


# ---------- Event details ----------

@st.dialog("Event details", width="large")
def event_dialog(event_id, db, reviewer="operator"):
    """Everything known about one mortality event."""
    event = db.get_event(event_id)
    if event is None:
        st.error("This event is no longer in the database.")
        return

    dt = event_datetime(event)
    period = event_period(event)

    left, right = st.columns([3, 2])
    with left:
        show_evidence(event)
    with right:
        st.markdown(
            f"### Event #{event['id']}\n"
            f"**Detected:** {dt.strftime('%d %b %Y, %I:%M %p') if dt else '-'} "
            f"({esc(day_text(dt)) if dt else ''})\n"
            f"**Tracking ID:** {event['track_id']}\n"
            f"**Video timestamp:** {event.get('video_seconds') or '-'} s\n"
            f"**Camera:** {esc(event.get('camera_name') or '-')}\n"
            f"**Run:** {esc(event.get('run_id') or '-')}\n"
            f"**Source:** {esc(event.get('source') or '-')}\n"
            f"**Box:** {event.get('x1')}, {event.get('y1')}, "
            f"{event.get('x2')}, {event.get('y2')}\n"
            f"**Frame:** {event.get('frame_number') if event.get('frame_number') is not None else '-'}",
            unsafe_allow_html=True,
        )
        st.markdown(
            f"{period_pill(period)} {review_pill(event.get('review_status', 'pending'))}",
            unsafe_allow_html=True,
        )
        st.caption(
            "Classification: "
            + CLASSIFICATION_LABELS.get(
                event.get("classification"), event.get("classification") or "-"
            )
        )
        if event.get("reviewed_by"):
            st.caption(
                f"Reviewed by {event['reviewed_by']} on {event.get('reviewed_at')}"
            )
        if event.get("review_note"):
            st.info(f"Review note: {event['review_note']}")

        st.divider()
    if st.session_state.get("role", "admin") != "admin":
        st.info("Only an admin can confirm or dismiss events.")
        return
    note_text = st.text_input(
        "Review note",
        value=event.get("review_note") or "",
        key=f"note_{event_id}",
    )
    col1, col2, col3 = st.columns(3)
    with col1:
        if st.button("Confirm mortality", key=f"confirm_{event_id}", type="primary"):
            db.update_review(event_id, "confirmed", note_text, reviewer)
            st.success("Event confirmed.")
            st.rerun()
    with col2:
        if st.button("Dismiss as false detection", key=f"dismiss_{event_id}"):
            db.update_review(event_id, "dismissed", note_text, reviewer)
            st.success("Event dismissed.")
            st.rerun()
    with col3:
        if st.button("Set back to pending", key=f"pending_{event_id}"):
            db.update_review(event_id, "pending", note_text, reviewer)
            st.success("Event set back to awaiting review.")
            st.rerun()

    audit = db.get_audit(event_id)
    if audit:
        st.markdown("#### Review history")
        st.dataframe(
            [
                {
                    "When": a["created_at"],
                    "Actor": a.get("actor") or "-",
                    "From": a.get("from_status") or "-",
                    "To": a.get("to_status") or "-",
                    "Note": a.get("note") or "",
                }
                for a in audit
            ],
            width="stretch",
            hide_index=True,
        )
