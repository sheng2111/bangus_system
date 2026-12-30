"""System Logs: everything the cameras, the detector and the database did."""

from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

from dashboard.components import (
    empty_state,
    kpi,
    kpi_grid,
    note,
    page_header,
    section,
)

SEVERITIES = ["All severities", "info", "warning", "error", "critical"]
CATEGORIES = [
    "All categories", "camera", "detection", "tracking", "analysis",
    "database", "notification", "session", "system",
]

SEVERITY_COLORS = {
    "info": "#0b6e8a",
    "warning": "#f2a541",
    "error": "#e4572e",
    "critical": "#b8341a",
}


def filter_controls(ctx):
    col1, col2, col3, col4 = st.columns([2, 1, 1, 1])
    with col1:
        search = st.text_input("Search", placeholder="Message or detail", key="logs_search")
    with col2:
        severity = st.selectbox("Severity", SEVERITIES, key="logs_severity")
    with col3:
        category = st.selectbox("Category", CATEGORIES, key="logs_category")
    with col4:
        date_to = st.date_input("Until", value=None, key="logs_to")

    since = None
    if date_to:
        since = None
    date_from = st.date_input("From", value=None, key="logs_from")

    return {
        "search": search.strip() or None,
        "severity": None if severity == "All severities" else severity,
        "category": None if category == "All categories" else category,
        "since": date_from.strftime("%Y-%m-%d") if date_from else None,
        "until": (date_to + timedelta(days=1)).strftime("%Y-%m-%d") if date_to else None,
    }


def render(ctx):
    st.markdown(
        page_header(
            "System Logs",
            "Camera changes, processing errors and everything else the system recorded.",
        ),
        unsafe_allow_html=True,
    )

    filters = filter_controls(ctx)

    total = ctx.db.count_logs(
        severity=filters["severity"],
        category=filters["category"],
        since=filters["since"],
        until=filters["until"],
        search=filters["search"],
    )

    counts = {}
    for severity in ("info", "warning", "error", "critical"):
        counts[severity] = ctx.db.count_logs(
            severity=severity,
            category=filters["category"],
            since=filters["since"],
            until=filters["until"],
            search=filters["search"],
        )

    st.markdown(
        kpi_grid(
            [
                kpi("Log entries", total, "With the filters above", "#0b6e8a"),
                kpi("Information", counts["info"], "Normal activity", "#0b6e8a"),
                kpi("Warnings", counts["warning"], "Something needs attention", "#f2a541"),
                kpi("Errors", counts["error"], "Processing problems", "#e4572e"),
                kpi("Critical", counts["critical"], "The system could not continue", "#b8341a"),
            ]
        ),
        unsafe_allow_html=True,
    )

    if total == 0:
        st.markdown(
            empty_state(
                "No log entries match these filters",
                "Try another severity, category or date range.",
            ),
            unsafe_allow_html=True,
        )
        return

    logs = ctx.db.get_logs(
        limit=total,
        severity=filters["severity"],
        category=filters["category"],
        since=filters["since"],
        until=filters["until"],
        search=filters["search"],
    )

    rows = [
        {
            "Timestamp": log["logged_at"].replace("T", " "),
            "Severity": log["severity"],
            "Category": log["category"],
            "Message": log["message"],
            "Detail": log.get("detail") or "",
        }
        for log in logs
    ]
    df = pd.DataFrame(rows)

    st.markdown(
        section("Activity", "Newest first."),
        unsafe_allow_html=True,
    )
    st.dataframe(df, width="stretch", hide_index=True)

    st.download_button(
        "Download these logs as CSV",
        data=df.to_csv(index=False).encode("utf-8"),
        file_name="bangus_system_logs.csv",
        mime="text/csv",
    )

    st.markdown(
        note(
            "Entries are written by the monitoring worker and by the dashboard "
            "itself. They are kept in the same database as the events."
        ),
        unsafe_allow_html=True,
    )
