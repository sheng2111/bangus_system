"""Reports: filtered statistics, PDF reports and Excel exports."""

from datetime import datetime, timedelta

import streamlit as st

from dashboard.components import (
    CLASSIFICATION_LABELS,
    REVIEW_LABELS,
    empty_state,
    kpi,
    kpi_grid,
    note,
    page_header,
    section,
)
from logic.analytics import filter_range, summarize

CLASSIFICATION_OPTIONS = ["All classifications"] + list(CLASSIFICATION_LABELS)
REVIEW_OPTIONS = ["All review statuses"] + list(REVIEW_LABELS)

TITLE = "Bangus Mortality Monitoring Report"


def filter_controls(ctx):
    col1, col2, col3, col4 = st.columns([2, 2, 2, 2])
    with col1:
        date_from = st.date_input("From", value=None, key="reports_from")
    with col2:
        date_to = st.date_input("To", value=None, key="reports_to")
    with col3:
        cameras = ctx.db.get_cameras()
        camera = st.selectbox(
            "Camera", ["All cameras"] + [c["name"] for c in cameras], key="reports_camera"
        )
    with col4:
        classification = st.selectbox(
            "Classification", CLASSIFICATION_OPTIONS, key="reports_class"
        )

    review_status = st.selectbox(
        "Review status", REVIEW_OPTIONS, key="reports_review"
    )

    since = date_from.strftime("%Y-%m-%d") if date_from else None
    until = (date_to + timedelta(days=1)).strftime("%Y-%m-%d") if date_to else None

    return {
        "since": since,
        "until": until,
        "camera": None if camera == "All cameras" else camera,
        "classification": None if classification == "All classifications" else classification,
        "review_status": None if review_status == "All review statuses" else review_status,
    }


def fetch(ctx, filters):
    rows = ctx.db.get_events(
        limit=100000,
        since=filters["since"],
        until=filters["until"],
        classification=filters["classification"],
        review_status=filters["review_status"],
        camera=filters["camera"],
    )
    return rows


def period_text(filters, rows):
    if filters["since"] and filters["until"]:
        end = (
            datetime.strptime(filters["until"], "%Y-%m-%d") - timedelta(days=1)
        ).strftime("%Y-%m-%d")
        return f"{filters['since']} to {end}"
    if rows:
        return f"{summary_first(rows)} to {summary_last(rows)}"
    return "All recorded events"


def summary_first(rows):
    return min(r["detected_at"][:10] for r in rows)


def summary_last(rows):
    return max(r["detected_at"][:10] for r in rows)


def render(ctx):
    st.markdown(
        page_header(
            "Reports",
            "Build a report for a chosen period and download it as PDF or Excel.",
        ),
        unsafe_allow_html=True,
    )

    filters = filter_controls(ctx)
    rows = fetch(ctx, filters)
    summary = summarize(rows, filters["since"], filters["until"])
    period = period_text(filters, rows)

    st.markdown(
        section("Report preview", "These are the numbers the report will contain.")
        + kpi_grid(
            [
                kpi("Total mortality events", summary["total"], "In the filtered set", "#0b6e8a"),
                kpi("Confirmed", summary["confirmed"], "Reviewed as real mortality", "#2e9e6b"),
                kpi("Awaiting review", summary["suspected"], "Not reviewed yet", "#f2a541"),
                kpi("Dismissed", summary["dismissed"], "False detections", "#5f7a88"),
                kpi("Average per day", f"{summary['average_per_day']:.2f}", "Across the period", "#0b6e8a"),
                kpi(
                    "Busiest time",
                    summary["peak_period"].capitalize() if summary["peak_period"] else "-",
                    f"{summary['peak_period_count']} events" if summary["peak_period"] else "-",
                    "#4A5BA8",
                ),
            ]
        ),
        unsafe_allow_html=True,
    )

    st.markdown(
        note(
            f"Reporting period: <b>{period}</b>. The report is generated on request "
            "so the page stays fast."
        ),
        unsafe_allow_html=True,
    )

    if not rows:
        st.markdown(
            empty_state(
                "No events in this selection",
                "Change the date range or the filters to build a report.",
            ),
            unsafe_allow_html=True,
        )
        return

    col1, col2 = st.columns(2)
    with col1:
        if st.button("Build PDF report", type="primary", key="reports_pdf"):
            from reports.generator import build_pdf_report

            with st.spinner("Building the PDF report..."):
                st.session_state["report_pdf"] = build_pdf_report(
                    rows, summary, TITLE, period
                )
            st.session_state["report_pdf_name"] = f"bangus_report_{datetime.now():%Y%m%d_%H%M}.pdf"
    with col2:
        if st.button("Build Excel file", key="reports_xlsx"):
            from reports.generator import build_excel_report

            with st.spinner("Building the Excel file..."):
                st.session_state["report_xlsx"] = build_excel_report(
                    rows, summary, TITLE, period
                )
            st.session_state["report_xlsx_name"] = f"bangus_report_{datetime.now():%Y%m%d_%H%M}.xlsx"

    if st.session_state.get("report_pdf"):
        st.download_button(
            "Download PDF report",
            data=st.session_state["report_pdf"],
            file_name=st.session_state.get("report_pdf_name", "bangus_report.pdf"),
            mime="application/pdf",
            type="primary",
        )
    if st.session_state.get("report_xlsx"):
        st.download_button(
            "Download Excel file",
            data=st.session_state["report_xlsx"],
            file_name=st.session_state.get("report_xlsx_name", "bangus_report.xlsx"),
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    # ---- What the report contains ---------------------------------
    with st.expander("What is inside the report"):
        st.markdown(
            "- Report generation date and the selected reporting period\n"
            "- Total mortality events, confirmed, awaiting review and dismissed\n"
            "- Daily mortality summary, including days without events\n"
            "- Mortality by time of day (morning, afternoon, evening, night)\n"
            "- Mortality trend charts\n"
            "- The full detection event table\n"
            "- The detection photographs that were saved with the events\n"
            "- A warning when the selection contains demo data"
        )

    with st.expander("Environmental factors worth checking by hand"):
        st.markdown(
            "This system watches the cages with cameras. It does **not** measure "
            "water quality, so the readings below are things to check with your "
            "own instruments. They are common reasons why bangus die, and they "
            "help you understand what the camera is showing you.\n\n"
            "- **Dissolved oxygen:** low oxygen is one of the most common causes "
            "of sudden deaths, especially at night or after heavy rain.\n"
            "- **Temperature:** sudden changes stress fish and reduce the oxygen "
            "they can hold.\n"
            "- **pH, salinity and conductivity:** sudden changes are usually worse "
            "than a steady value that is a little off.\n"
            "- **Turbidity and water colour:** green or brown water can mean an "
            "algal bloom.\n"
            "- **Crowding and feeding:** too much feed uses up oxygen.\n"
            "- **Nets and current:** clogged nets reduce the flow through the cage.\n\n"
            "If you want these readings in the system, they have to come from "
            "real sensors. That would be a separate module with its own data "
            "source, not something to guess at."
        )
