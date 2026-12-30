"""Dashboard: the overview an operator sees first."""

from collections import Counter
from datetime import datetime, timedelta

import altair as alt
from dj_database_url import config
import pandas as pd
import streamlit as st

from dashboard.components import (
    REVIEW_LABELS,
    ago_text,
    date_text,
    day_text,
    empty_state,
    event_datetime,
    event_period,
    fish_svg,
    hours_text,
    kpi,
    kpi_grid,
    note,
    page_header,
    period_pill,
    review_pill,
    section,
    status_banner,
    status_pill,
    time_text,
    trend_card,
    when_text,
)
from logic.analytics import (
    busiest_period,
    compare_windows,
    daily_counts,
    daily_series,
    period_counts,
    summarize,
    worst_day,
)
from logic.trends import PERIODS, daily_table

WATCH_AT = config.STATUS_WATCH_AT
ALERT_AT = config.STATUS_ALERT_AT

TREND_WINDOWS = [
    ("Today", 1),
    ("Last 7 days", 7),
    ("Last 14 days", 14),
    ("Last 30 days", 30),
]

WAVES = (
    '<svg class="wave" viewBox="0 0 1200 60" preserveAspectRatio="none" aria-hidden="true">'
    '<path d="M0 28 C150 58 350 0 600 28 C850 56 1050 2 1200 28 L1200 60 L0 60 Z" fill="rgba(255,255,255,0.10)"/>'
    '<path d="M0 40 C200 12 400 60 600 40 C800 20 1000 60 1200 40 L1200 60 L0 60 Z" fill="#EEF6F8"/>'
    "</svg>"
)


def hero(updated):
    return (
        '<div class="hero">'
        '<span class="bubble b1"></span><span class="bubble b2"></span><span class="bubble b3"></span>'
        '<div class="hero-text">'
        '<div class="hero-kicker">Fish cage monitoring</div>'
        '<div class="hero-title">Bangus Mortality Monitor</div>'
        '<div class="hero-sub">Watching over your cages, day and night.</div>'
        f'<div class="hero-meta">Updated {updated}</div>'
        "</div>"
        f'<div class="hero-fish">{fish_svg()}</div>'
        f"{WAVES}"
        "</div>"
    )


def window_count(by_day, now, first_offset, last_offset):
    """Deaths from `first_offset` to `last_offset` days ago (0 = today)."""
    total = 0
    for offset in range(first_offset, last_offset + 1):
        day = (now - timedelta(days=offset)).strftime("%Y-%m-%d")
        total += by_day.get(day, 0)
    return total


def render_system_overview(ctx):
    """The live status block. It refreshes on its own."""
    state = ctx.live_state()
    running = ctx.controller.is_running()

    camera_status = state.get("status", "idle") if running else "disconnected"
    stages = state.get("stages", {}) or {}
    detection = stages.get("detection", {})

    if running:
        camera_label = camera_status.replace("_", " ").title()
    else:
        camera_label = "Not running"

    engine_status = detection.get("status", "idle") if running else "idle"

    last_frame = state.get("last_frame_at")
    if last_frame:
        last_dt = datetime.fromisoformat(last_frame)
        last_frame_text = f"{time_text(last_dt)}·{ago_text(last_dt)}"
    else:
        last_frame_text = "No frame received yet"

    fish_detected = state.get("fish_detected", 0) if running else 0
    fish_tracked = state.get("fish_tracked", 0) if running else 0

    confirmed = ctx.db.count_events(review_status="confirmed")
    last_confirmed = None
    for event in ctx.db.get_events(limit=200, review_status="confirmed"):
        last_confirmed = event
        break

    if last_confirmed:
        dt = event_datetime(last_confirmed)
        last_confirmed_text = (
               f"{dt.strftime('%d %b %Y, %I:%M %p')} · fish #"
            f"{last_confirmed['track_id']}" if dt else "-"
        )
    else:
        last_confirmed_text = "No confirmed mortality yet"

    cards = [
        kpi(
            "Camera",
            camera_label,
            status_pill(camera_status),
            "#0e8fa3" if running else "#9fb4c0",
        ),
        kpi(
            "Detection engine",
            engine_status.replace("_", " ").title(),
            status_pill(engine_status),
            "#2e9e6b" if engine_status in ("processing", "active") else "#f2a541",
        ),
        kpi("Last frame processed", last_frame_text, "Frame reception", "#0b6e8a"),
        kpi("Fish detected now", fish_detected, "In the current frame", "#0b6e8a"),
        kpi("Fish tracked now", fish_tracked, "Identities being followed", "#0b6e8a"),
        kpi("Confirmed mortality events", confirmed, "Events a reviewer confirmed", "#e4572e"),
        kpi("Last confirmed event", last_confirmed_text, "Most recent confirmation", "#e4572e"),
    ]

    st.markdown(
        section(
            "System overview",
            "Camera, detection engine and event counts, kept apart so nothing is mixed up.",
        )
        + kpi_grid(cards),
        unsafe_allow_html=True,
    )


def render_trend_cards(ctx):
    now = datetime.now()
    trend_events = ctx.db.get_events(limit=100000, since=(now - timedelta(days=59)).strftime("%Y-%m-%d"))
    by_day = Counter(e["detected_at"][:10] for e in trend_events)

    rows = []
    for label, days in TREND_WINDOWS:
        current = window_count(by_day, now, 0, days - 1)
        previous = window_count(by_day, now, days, 2 * days - 1)
        rows.append((label, days, current, previous))

    biggest = max(row[2] for row in rows)
    cards = "".join(trend_card(*row, biggest) for row in rows)

    st.markdown(
        section(
            "Dead fish count",
            "How many dead fish were found, compared with the period just before.",
        )
        + f'<div class="kpi-grid">{cards}</div>'
        + note(
            "Rolling windows ending today. Early on, the earlier period may be "
            "empty because recording had not started yet."
        ),
        unsafe_allow_html=True,
    )


def render_insights(ctx, events, now):
    cutoff = (now - timedelta(days=29)).strftime("%Y-%m-%d")
    last30 = [e for e in events if e["detected_at"][:10] >= cutoff]
    counts = period_counts(last30)
    peak = busiest_period(last30)

    if peak:
        busiest = kpi(
            "Busiest time of day",
            peak.capitalize(),
            f"{hours_text(peak)} &middot; {counts[peak]} of {len(last30)} deaths in 30 days",
            "#4A5BA8",
        )
    else:
        busiest = kpi("Busiest time of day", "-", "No deaths in the last 30 days", "#9FB4C0")

    if events:
        dt = event_datetime(events[0])
        last_card = kpi(
            "Last mortality event",
            time_text(dt),
            f"{day_text(dt, now)} &middot; {ago_text(dt, now)}",
            "#0E8FA3",
        )
    else:
        last_card = kpi("Last mortality event", "-", "None recorded yet", "#9FB4C0")

    day, count = worst_day(last30)
    if day:
        worst_dt = datetime.strptime(day, "%Y-%m-%d")
        worst = kpi(
            "Worst day (30 days)",
            f"{count} dead",
            day_text(worst_dt, now),
            "#E4572E",
        )
    else:
        worst = kpi("Worst day (30 days)", "-", "No deaths in the last 30 days", "#9FB4C0")

    st.markdown(
        section(
            "What the cameras are telling you",
            "The key facts from the last 30 days, in plain terms.",
        )
        + kpi_grid([busiest, last_card, worst]),
        unsafe_allow_html=True,
    )


def period_chart(events):
    counts = period_counts(events)
    labels = [p.capitalize() for p in PERIODS]
    colors = ["#F6B93B", "#F08A3C", "#4A5BA8", "#1F2B4D"]

    period_df = pd.DataFrame(
        {"period": labels, "deaths": [counts[p] for p in PERIODS]}
    )
    base = alt.Chart(period_df).encode(
        x=alt.X(
            "period:N",
            sort=labels,
            title=None,
            axis=alt.Axis(labelAngle=0, domain=False, ticks=False, labelColor="#5F7A88"),
        )
    )
    bars = base.mark_bar(
        cornerRadiusTopLeft=8, cornerRadiusTopRight=8, size=52
    ).encode(
        y=alt.Y(
            "deaths:Q",
            title=None,
            axis=alt.Axis(
                gridColor="#E1EEF2", domain=False, ticks=False, tickMinStep=1,
                labelColor="#5F7A88",
            ),
        ),
        color=alt.Color(
            "period:N", scale=alt.Scale(domain=labels, range=colors), legend=None
        ),
        tooltip=[
            alt.Tooltip("period:N", title="Time of day"),
            alt.Tooltip("deaths:Q", title="Dead fish"),
        ],
    )
    numbers = base.mark_text(dy=-8, fontWeight="bold", color="#08324A").encode(
        y="deaths:Q", text="deaths:Q"
    )
    return (bars + numbers).properties(height=280).configure_view(strokeWidth=0)


def daily_chart(events):
    table = daily_table(events)
    daily = (
        table[PERIODS]
        .tail(14)
        .rename_axis(columns=None)
        .reset_index()
        .melt(id_vars="date", var_name="period", value_name="deaths")
    )
    daily["period"] = daily["period"].str.capitalize()
    labels = [p.capitalize() for p in PERIODS]
    colors = ["#F6B93B", "#F08A3C", "#4A5BA8", "#1F2B4D"]

    return (
        alt.Chart(daily)
        .mark_bar(cornerRadius=3)
        .encode(
            x=alt.X(
                "date:N",
                title=None,
                axis=alt.Axis(labelAngle=-30, domain=False, ticks=False, labelColor="#5F7A88"),
            ),
            y=alt.Y(
                "sum(deaths):Q",
                title=None,
                axis=alt.Axis(
                    gridColor="#E1EEF2", domain=False, ticks=False, tickMinStep=1,
                    labelColor="#5F7A88",
                ),
            ),
            color=alt.Color(
                "period:N",
                scale=alt.Scale(domain=labels, range=colors),
                legend=alt.Legend(orient="bottom", title=None),
            ),
            tooltip=[
                alt.Tooltip("date:N", title="Date"),
                alt.Tooltip("period:N", title="Time of day"),
                alt.Tooltip("sum(deaths):Q", title="Dead fish"),
            ],
        )
        .properties(height=280)
        .configure_view(strokeWidth=0)
    )


def comparison_chart(events, now):
    """This period against the one before it."""
    rows = []
    for days in (7, 14, 30):
        window = compare_windows(events, days, now.strftime("%Y-%m-%d"))
        rows.append(
            {
                "window": f"Last {days} days",
                "This period": window["current"],
                "Previous period": window["previous"],
            }
        )
    df = pd.DataFrame(rows).melt(
        id_vars="window", var_name="series", value_name="deaths"
    )

    return (
        alt.Chart(df)
        .mark_bar(cornerRadiusTopLeft=6, cornerRadiusTopRight=6)
        .encode(
            x=alt.X("window:N", title=None, axis=alt.Axis(labelAngle=0, domain=False, ticks=False)),
            y=alt.Y("deaths:Q", title=None, axis=alt.Axis(gridColor="#E1EEF2", domain=False, ticks=False, tickMinStep=1)),
            color=alt.Color(
                "series:N",
                scale=alt.Scale(domain=["This period", "Previous period"], range=["#0e8fa3", "#b9cdd4"]),
                legend=alt.Legend(orient="bottom", title=None),
            ),
            tooltip=[
                alt.Tooltip("window:N", title="Window"),
                alt.Tooltip("series:N", title="Period"),
                alt.Tooltip("deaths:Q", title="Dead fish"),
            ],
        )
        .properties(height=280)
        .configure_view(strokeWidth=0)
    )


def render_charts(events, now):
    left, right = st.columns([2, 3])

    with left:
        with st.container(border=True):
            st.markdown(
                section("When do fish die?", "Dead fish in each part of the day."),
                unsafe_allow_html=True,
            )
            st.altair_chart(period_chart(events))
            st.markdown(
                '<div class="section-sub">'
                + " &middot; ".join(
                    f"{p.capitalize()} {hours_text(p)}" for p in PERIODS
                )
                + "</div>",
                unsafe_allow_html=True,
            )

    with right:
        with st.container(border=True):
            st.markdown(
                section(
                    "Day by day",
                    "Dead fish each day (latest 14 days), colored by time of day.",
                ),
                unsafe_allow_html=True,
            )
            st.altair_chart(daily_chart(events))

    with st.container(border=True):
        st.markdown(
            section(
                "Historical comparison",
                "The selected period against the period right before it.",
            ),
            unsafe_allow_html=True,
        )
        st.altair_chart(comparison_chart(events, now))


def render_evidence(ctx, events, now):
    st.markdown(
        section(
            "Most recent detection evidence",
            "Photos taken when each fish was confirmed dead. Use them to double-check the count.",
        ),
        unsafe_allow_html=True,
    )
    if not events:
        st.markdown(
            empty_state(
                "No mortality events recorded yet",
                "New events appear here as soon as the system confirms them.",
            ),
            unsafe_allow_html=True,
        )
        return

    for start in range(0, min(len(events), 8), 4):
        row = events[start:start + 4]
        cols = st.columns(4)
        for i, event in enumerate(row):
            with cols[i]:
                with st.container(border=True):
                    from dashboard.components import evidence_exists

                    if evidence_exists(event):
                        st.image(event["snapshot_path"])
                    else:
                        st.markdown(
                            '<div class="nophoto">No photo saved</div>',
                            unsafe_allow_html=True,
                        )
                    dt = event_datetime(event)
                    period = event_period(event)
                    st.markdown(
                        f"{period_pill(period)} {review_pill(event.get('review_status', 'pending'))}",
                        unsafe_allow_html=True,
                    )
                    st.markdown(
                        f'<div class="meta"><b>{when_text(dt, now)}</b><br>'
                        f"Fish #{event['track_id']} &middot; "
                        f"{event.get('camera_name') or 'Camera'}</div>",
                        unsafe_allow_html=True,
                    )
                    if st.button("Open event", key=f"open_{event['id']}"):
                        from dashboard.components import event_dialog

                        event_dialog(event["id"], ctx.db, ctx.reviewer)


def render_activity(ctx):
    st.markdown(
        section(
            "Recent system activity",
            "Camera changes, detection activity and errors from the last few hours.",
        ),
        unsafe_allow_html=True,
    )
    logs = ctx.db.get_logs(limit=12)
    if not logs:
        st.markdown(
            empty_state(
                "Nothing logged yet",
                "Camera connections, processing errors and confirmations are recorded here.",
            ),
            unsafe_allow_html=True,
        )
        return

    for log in logs:
        st.markdown(
            f'<div class="log-row">{status_pill(log["severity"])} '
            f'<span class="log-message">{log["message"]}</span>'
            f'<span class="log-time">{log["logged_at"].replace("T", " ")}</span></div>',
            unsafe_allow_html=True,
        )


def events_for_choice(ctx):
    """The events the charts and photos should show, per the sidebar choice."""
    events = ctx.db.get_events(limit=100000)
    choice = ctx.range_choice
    if choice == "All time":
        return events
    now = datetime.now()
    if choice == "Today":
        today = now.strftime("%Y-%m-%d")
        return [e for e in events if e["detected_at"][:10] == today]
    cutoff = (now - timedelta(days=6)).strftime("%Y-%m-%d")
    return [e for e in events if e["detected_at"][:10] >= cutoff]


def render(ctx):
    now = datetime.now()
    all_events = ctx.db.get_events(limit=100000)
    trend_events = ctx.db.get_events(
        limit=100000, since=(now - timedelta(days=59)).strftime("%Y-%m-%d")
    )
    events = events_for_choice(ctx)

    st.markdown(hero(time_text(now)), unsafe_allow_html=True)
    today = now.strftime("%Y-%m-%d")
    deaths_today = sum(1 for e in all_events if e["detected_at"][:10] == today)
    st.markdown(status_banner(deaths_today, WATCH_AT, ALERT_AT), unsafe_allow_html=True)

    st.fragment(run_every=ctx.refresh_seconds)(render_system_overview)(ctx)
    render_trend_cards(ctx)
    render_insights(ctx, trend_events, now)

    if events:
        render_charts(events, now)
    else:
        st.markdown(
            f'<div class="empty">{fish_svg("#9CCBD6", "#D9F2F0", "#08324A")}'
            "<br><b>No dead fish recorded in this time range.</b><br>"
            "The charts appear as soon as the system confirms the first event.</div>",
            unsafe_allow_html=True,
        )

    render_evidence(ctx, events, now)
    render_activity(ctx)

    st.markdown(
        '<div class="foot">Bangus Mortality Monitor &middot; counts come from automatic '
        "detection, so check the photos when in doubt.</div>",
        unsafe_allow_html=True,
    )
