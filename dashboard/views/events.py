"""Event History: every recorded mortality event, with the review workflow."""

from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

from dashboard.components import (
    CLASSIFICATION_LABELS,
    REVIEW_LABELS,
    empty_state,
    event_datetime,
    evidence_exists,
    event_dialog,
    kpi,
    kpi_grid,
    note,
    page_header,
    section,
)

CLASSIFICATION_OPTIONS = ["All classifications"] + list(CLASSIFICATION_LABELS)
REVIEW_OPTIONS = ["All review statuses"] + list(REVIEW_LABELS)


def filter_controls(ctx, key_prefix="events"):
    """The search and filter bar."""
    col1, col2, col3, col4, col5 = st.columns([2, 1, 1, 1, 1])

    with col1:
        search = st.text_input(
            "Search",
            placeholder="Event id, tracking id, run id or source",
            key=f"{key_prefix}_search",
        )
    with col2:
        date_from = st.date_input("From", value=None, key=f"{key_prefix}_from")
    with col3:
        date_to = st.date_input("To", value=None, key=f"{key_prefix}_to")
    with col4:
        classification = st.selectbox(
            "Classification", CLASSIFICATION_OPTIONS, key=f"{key_prefix}_class"
        )
    with col5:
        review_status = st.selectbox(
            "Review status", REVIEW_OPTIONS, key=f"{key_prefix}_review"
        )

    cameras = ctx.db.get_cameras()
    camera_options = ["All cameras"] + [c["name"] for c in cameras]
    camera = st.selectbox("Camera", camera_options, key=f"{key_prefix}_camera")

    since = date_from.strftime("%Y-%m-%d") if date_from else None
    until = (date_to + timedelta(days=1)).strftime("%Y-%m-%d") if date_to else None

    filters = {
        "search": search.strip() or None,
        "since": since,
        "until": until,
        "classification": None if classification == "All classifications" else classification,
        "review_status": None if review_status == "All review statuses" else review_status,
        "camera": None if camera == "All cameras" else camera,
    }
    return filters


def fetch(ctx, filters):
    """All the rows that match the filters, and how many there are."""
    total = ctx.db.count_events(
        since=filters["since"],
        until=filters["until"],
        classification=filters["classification"],
        review_status=filters["review_status"],
        camera=filters["camera"],
        search=filters["search"],
    )
    rows = ctx.db.get_events(
        limit=total or 1,
        since=filters["since"],
        until=filters["until"],
        classification=filters["classification"],
        review_status=filters["review_status"],
        camera=filters["camera"],
        search=filters["search"],
    )
    return rows, total


def to_table(rows):
    """The table shown to the operator."""
    table = []
    for event in rows:
        dt = event_datetime(event)
        table.append(
            {
                "Event ID": event["id"],
                "Detection Date and Time": dt.strftime("%d %b %Y, %I:%M %S %p") if dt else "",
                "Tracking ID": event["track_id"],
                "Video Timestamp (s)": round(event.get("video_seconds") or 0, 1),
                "Event Classification": CLASSIFICATION_LABELS.get(
                    event.get("classification"), event.get("classification") or "-"
                ),
                "Review Status": REVIEW_LABELS.get(
                    event.get("review_status", "pending"),
                    event.get("review_status", "pending"),
                ),
                "Camera": event.get("camera_name") or "-",
                "Evidence": "Photo" if evidence_exists(event) else "None",
                "Reviewed by": event.get("reviewed_by") or "",
                "Review Note": event.get("review_note") or "",
            }
        )
    return pd.DataFrame(table)


def render_actions(ctx, event):
    """Confirm, dismiss and comment on one event."""
    st.markdown(
        section(
            f"Event #{event['id']}",
            f"Tracking ID {event['track_id']} &middot; "
            f"{event.get('camera_name') or 'Camera'}",
        ),
        unsafe_allow_html=True,
    )

    cols = st.columns([1, 1])
    with cols[0]:
        if evidence_exists(event):
            st.image(event["snapshot_path"])
        else:
            st.markdown(
                '<div class="nophoto">No photo was saved for this event</div>',
                unsafe_allow_html=True,
            )

    with cols[1]:
        dt = event_datetime(event)
        st.markdown(
            f"**Detected:** {dt.strftime('%d %b %Y, %I:%M %p') if dt else '-'}\n\n"
            f"**Classification:** "
            f"{CLASSIFICATION_LABELS.get(event.get('classification'), '-')}\n\n"
            f"**Review status:** "
            f"{REVIEW_LABELS.get(event.get('review_status', 'pending'), '-')}\n\n"
            f"**Video timestamp:** {event.get('video_seconds') or 0:.1f} s\n\n"
            f"**Run:** {event.get('run_id') or '-'}\n\n"
            f"**Source:** {event.get('source') or '-'}",
            unsafe_allow_html=True,
        )
        if event.get("reviewed_by"):
            st.caption(f"Reviewed by {event['reviewed_by']} on {event.get('reviewed_at')}")

    note_text = st.text_input(
        "Review note",
        value=event.get("review_note") or "",
        key=f"action_note_{event['id']}",
        placeholder="What did you see in the photo?",
    )

    b1, b2, b3 = st.columns(3)
    with b1:
        if st.button("Confirm mortality", key=f"act_confirm_{event['id']}", type="primary"):
            ctx.db.update_review(event["id"], "confirmed", note_text, ctx.reviewer)
            st.success("Event confirmed.")
            st.rerun()
    with b2:
        if st.button("Dismiss as false detection", key=f"act_dismiss_{event['id']}"):
            ctx.db.update_review(event["id"], "dismissed", note_text, ctx.reviewer)
            st.success("Event dismissed.")
            st.rerun()
    with b3:
        if st.button("Set back to pending", key=f"act_pending_{event['id']}"):
            ctx.db.update_review(event["id"], "pending", note_text, ctx.reviewer)
            st.success("Event set back to awaiting review.")
            st.rerun()

    audit = ctx.db.get_audit(event["id"])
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


def render(ctx):
    st.markdown(
        page_header(
            "Event History",
            "Every mortality event that was recorded, with the review trail.",
        ),
        unsafe_allow_html=True,
    )

    filters = filter_controls(ctx)
    rows, total = fetch(ctx, filters)

    confirmed = sum(1 for e in rows if e.get("review_status") == "confirmed")
    pending = sum(1 for e in rows if e.get("review_status", "pending") == "pending")
    dismissed = sum(1 for e in rows if e.get("review_status") == "dismissed")

    st.markdown(
        kpi_grid(
            [
                kpi("Matching events", total, "With the filters above", "#0b6e8a"),
                kpi("Confirmed", confirmed, "Reviewed as real mortality", "#2e9e6b"),
                kpi("Awaiting review", pending, "Not looked at yet", "#f2a541"),
                kpi("Dismissed", dismissed, "Reviewed as false detections", "#5f7a88"),
            ]
        ),
        unsafe_allow_html=True,
    )

    if total == 0:
        st.markdown(
            empty_state(
                "No events match these filters",
                "Try a wider date range or clear the search box.",
            ),
            unsafe_allow_html=True,
        )
        return

    st.markdown(
        note(
            "Select a row to review it. The original detection record is never "
            "changed; every review is added to the audit trail."
        ),
        unsafe_allow_html=True,
    )

    page_size = st.selectbox("Rows per page", [10, 25, 50, 100], index=1, key="events_page_size")
    pages = max((total + page_size - 1) // page_size, 1)
    page = st.number_input(
        f"Page (1 to {pages})", min_value=1, max_value=pages, value=1, step=1,
        key="events_page",
    )
    page = min(int(page), pages)
    start = (page - 1) * page_size
    page_rows = rows[start:start + page_size]

    df = to_table(page_rows)
    st.dataframe(
        df,
        width="stretch",
        hide_index=True,
        on_select="rerun",
        selection_mode="single-row",
        key="events_table",
    )

    selection = st.session_state.get("events_table", {}).get("selection", {}).get("rows", [])
    if selection:
        event = page_rows[selection[0]]
        st.divider()
        render_actions(ctx, event)
    else:
        st.caption("Select a row in the table to confirm it, dismiss it or add a note.")

    # Export the same rows that are on screen.
    csv = df.to_csv(index=False).encode("utf-8")
    st.download_button(
        "Download these rows as CSV",
        data=csv,
        file_name="bangus_events.csv",
        mime="text/csv",
    )
