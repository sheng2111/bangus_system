"""Analytics: the statistics of the recorded mortality events."""

from datetime import datetime, timedelta

import altair as alt
import pandas as pd
import streamlit as st

from dashboard.components import (
    empty_state,
    hours_text,
    kpi,
    kpi_grid,
    note,
    page_header,
    section,
)
from logic.analytics import (
    busiest_period,
    compare_windows,
    daily_series,
    filter_range,
    monthly_counts,
    period_counts,
    summarize,
    weekly_counts,
)
from logic.trends import PERIODS

PERIOD_COLORS = {
    "morning": "#F6B93B",
    "afternoon": "#F08A3C",
    "evening": "#4A5BA8",
    "night": "#1F2B4D",
}

PRESETS = {"Last 7 days": 7, "Last 14 days": 14, "Last 30 days": 30, "All time": None}


def range_controls(ctx):
    col1, col2, col3 = st.columns([2, 2, 2])
    with col1:
        preset = st.selectbox("Period", list(PRESETS), key="analytics_preset")
    with col2:
        date_from = st.date_input("From", value=None, key="analytics_from")
    with col3:
        date_to = st.date_input("To", value=None, key="analytics_to")

    if preset != "All time" and not date_from and not date_to:
        days = PRESETS[preset]
        end = datetime.now()
        start = end - timedelta(days=days - 1)
        date_from = start.date()
        date_to = end.date()

    start = date_from.strftime("%Y-%m-%d") if date_from else None
    end = date_to.strftime("%Y-%m-%d") if date_to else None
    return start, end


def line_chart(series):
    df = pd.DataFrame(series)
    return (
        alt.Chart(df)
        .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, color="#0e8fa3")
        .encode(
            x=alt.X("date:N", title=None, axis=alt.Axis(labelAngle=-30, domain=False, ticks=False, labelColor="#5F7A88")),
            y=alt.Y("count:Q", title=None, axis=alt.Axis(gridColor="#E1EEF2", domain=False, ticks=False, tickMinStep=1, labelColor="#5F7A88")),
            tooltip=[
                alt.Tooltip("date:N", title="Date"),
                alt.Tooltip("count:Q", title="Mortality events"),
            ],
        )
        .properties(height=300)
        .configure_view(strokeWidth=0)
    )


def bar_chart(labels, values, colors, tooltip_title, height=300):
    df = pd.DataFrame({"label": labels, "value": values})
    return (
        alt.Chart(df)
        .mark_bar(cornerRadiusTopLeft=6, cornerRadiusTopRight=6)
        .encode(
            x=alt.X("label:N", title=None, axis=alt.Axis(labelAngle=0, domain=False, ticks=False, labelColor="#5F7A88")),
            y=alt.Y("value:Q", title=None, axis=alt.Axis(gridColor="#E1EEF2", domain=False, ticks=False, tickMinStep=1, labelColor="#5F7A88")),
            color=alt.Color("label:N", scale=alt.Scale(domain=labels, range=colors), legend=None),
            tooltip=[
                alt.Tooltip("label:N", title=tooltip_title),
                alt.Tooltip("value:Q", title="Mortality events"),
            ],
        )
        .properties(height=height)
        .configure_view(strokeWidth=0)
    )


def comparison_chart(events, end):
    rows = []
    for days in (7, 14, 30):
        window = compare_windows(events, days, end)
        rows.append(
            {
                "window": f"Last {days} days",
                "This period": window["current"],
                "Previous period": window["previous"],
            }
        )
    df = pd.DataFrame(rows).melt(id_vars="window", var_name="series", value_name="events")
    return (
        alt.Chart(df)
        .mark_bar(cornerRadiusTopLeft=6, cornerRadiusTopRight=6)
        .encode(
            x=alt.X("window:N", title=None, axis=alt.Axis(labelAngle=0, domain=False, ticks=False)),
            y=alt.Y("events:Q", title=None, axis=alt.Axis(gridColor="#E1EEF2", domain=False, ticks=False, tickMinStep=1)),
            color=alt.Color(
                "series:N",
                scale=alt.Scale(domain=["This period", "Previous period"], range=["#0e8fa3", "#b9cdd4"]),
                legend=alt.Legend(orient="bottom", title=None),
            ),
            tooltip=[
                alt.Tooltip("window:N", title="Window"),
                alt.Tooltip("series:N", title="Period"),
                alt.Tooltip("events:Q", title="Mortality events"),
            ],
        )
        .properties(height=280)
        .configure_view(strokeWidth=0)
    )


def render(ctx):
    st.markdown(
        page_header(
            "Analytics",
            "Trends, time-of-day patterns and comparisons. Every number comes "
            "from the recorded events.",
        ),
        unsafe_allow_html=True,
    )

    start, end = range_controls(ctx)
    all_events = ctx.db.get_events(limit=100000)
    events = filter_range(all_events, start, end)
    summary = summarize(events, start, end)

    if not events:
        st.markdown(
            empty_state(
                "No events in this period",
                "Choose a wider date range, or wait until the system records its "
                "first mortality event.",
            ),
            unsafe_allow_html=True,
        )
        return

    period_label = (
        f"{start} to {end}" if start and end else (start or end or "All recorded events")
    )
    st.markdown(
        note(f"Showing <b>{len(events)}</b> mortality events for <b>{period_label}</b>."),
        unsafe_allow_html=True,
    )

    # ---- Statistical summaries -------------------------------------
    peak = summary["peak_period"]
    worst = summary["worst_day"]
    trend = compare_windows(events, 30, end)

    if trend["diff"] > 0:
        trend_text = f"{trend['diff']} more than the previous 30 days"
    elif trend["diff"] < 0:
        trend_text = f"{abs(trend['diff'])} fewer than the previous 30 days"
    else:
        trend_text = "the same as the previous 30 days"

    st.markdown(
        section("Statistical summary", "The main numbers for the selected period.")
        + kpi_grid(
            [
                kpi("Total mortality events", summary["total"], "Unique recorded events", "#0b6e8a"),
                kpi("Average per day", f"{summary['average_per_day']:.2f}", "Days without events count as zero", "#0b6e8a"),
                kpi("Highest mortality day", f"{summary['worst_day_count']}", worst or "-", "#e4572e"),
                kpi(
                    "Busiest time period",
                    peak.capitalize() if peak else "-",
                    f"{summary['peak_period_count']} events" if peak else "No events",
                    "#4A5BA8",
                ),
                kpi("Trend over 30 days", trend_text, "Against the period before", "#f2a541"),
                kpi("Confirmed by a reviewer", summary["confirmed"], "Awaiting review: %d" % summary["suspected"], "#2e9e6b"),
            ]
        ),
        unsafe_allow_html=True,
    )

    # ---- Trends ---------------------------------------------------
    st.markdown(
        section("Mortality trends", "Daily, weekly and monthly counts."),
        unsafe_allow_html=True,
    )
    col1, col2, col3 = st.columns(3)
    with col1:
        with st.container(border=True):
            st.markdown(section("Daily"), unsafe_allow_html=True)
            st.altair_chart(line_chart(daily_series(events, start, end)))
    with col2:
        with st.container(border=True):
            st.markdown(section("Weekly"), unsafe_allow_html=True)
            weeks = weekly_counts(events)
            st.altair_chart(
                bar_chart(list(weeks), list(weeks.values()), ["#0e8fa3"], "Week", height=300)
            )
    with col3:
        with st.container(border=True):
            st.markdown(section("Monthly"), unsafe_allow_html=True)
            months = monthly_counts(events)
            st.altair_chart(
                bar_chart(list(months), list(months.values()), ["#0b6e8a"], "Month", height=300)
            )

    # ---- Time of day ----------------------------------------------
    counts = period_counts(events)
    labels = [p.capitalize() for p in PERIODS]
    colors = [PERIOD_COLORS[p] for p in PERIODS]

    left, right = st.columns([2, 3])
    with left:
        with st.container(border=True):
            st.markdown(
                section("Time of day", "How the events spread over the four parts of the day."),
                unsafe_allow_html=True,
            )
            st.altair_chart(bar_chart(labels, [counts[p] for p in PERIODS], colors, "Time of day"))
            st.markdown(
                '<div class="section-sub">'
                + " &middot; ".join(f"{p.capitalize()} {hours_text(p)}" for p in PERIODS)
                + "</div>",
                unsafe_allow_html=True,
            )
    with right:
        with st.container(border=True):
            st.markdown(
                section("Comparison with the previous period", "The same window, one period earlier."),
                unsafe_allow_html=True,
            )
            st.altair_chart(comparison_chart(all_events, end or datetime.now().strftime("%Y-%m-%d")))

    # ---- Hourly detail --------------------------------------------
    with st.container(border=True):
        st.markdown(
            section("Events by hour of the day", "The hour each event was detected."),
            unsafe_allow_html=True,
        )
        hourly = {h: 0 for h in range(24)}
        for event in events:
            hourly[event["hour"]] = hourly.get(event["hour"], 0) + 1
        hour_labels = [f"{h:02d}" for h in range(24)]
        st.altair_chart(
            bar_chart(hour_labels, [hourly[h] for h in range(24)], ["#4A5BA8"], "Hour of day")
        )

    st.caption(
        "Times use this computer's clock. A day is counted from 00:00 to 23:59, "
        "and the night bucket covers 00:00 to 04:59."
    )
