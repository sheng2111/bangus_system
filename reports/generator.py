"""Build the Excel and PDF reports for the Bangus Mortality Monitor.

Only the standard library and packages that are already installed are used:
the workbook is written by hand (zipfile + SpreadsheetML) and the PDF is
drawn with matplotlib. No numbers are invented here: every figure comes
from the events and the summary that the caller passes in.
"""

import io
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

import matplotlib

matplotlib.use("Agg")  # reports are generated without a screen

import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config
from logic.analytics import daily_series, period_counts
from logic.trends import PERIODS

# ---------- Visual identity (matches dashboard/style.css) ----------
NAVY = "#08324a"
OCEAN = "#0b6e8a"
TEAL = "#0e8fa3"
MIST = "#eef6f8"
CORAL = "#e4572e"
AMBER = "#f2a541"
KELP = "#2e9e6b"
MUTED = "#5f7a88"
LINE = "#d6e6ec"

PERIOD_COLORS = {
    "morning": "#F6B93B",
    "afternoon": "#F08A3C",
    "evening": "#4A5BA8",
    "night": "#1F2B4D",
}

CLASSIFICATION_LABELS = {
    "suspected_mortality": "Suspected",
    "confirmed_mortality": "Confirmed",
    "false_positive": "False positive",
}
REVIEW_LABELS = {
    "pending": "Pending",
    "confirmed": "Confirmed",
    "dismissed": "Dismissed",
}

SYNTHETIC_NOTE = (
    "DEMO DATA: this report contains synthetic rows and must not be cited "
    "as a research result."
)

QUOTE_ENTITY = chr(38) + "quot" + chr(59)  # " without typing the entity

# Style indexes inside the generated styles.xml
STYLE_DEFAULT = 0
STYLE_HEADER = 1
STYLE_TITLE = 2
STYLE_LABEL = 3
STYLE_WARNING = 4


# =====================================================================
# Small helpers
# =====================================================================

def _escape(text):
    """Escape a value for XML and drop characters XML cannot hold."""
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(text))
    return xml_escape(text).replace(chr(34), QUOTE_ENTITY)


def _column_name(index):
    """1 -> A, 2 -> B, ... 27 -> AA."""
    name = ""
    while index > 0:
        index, remainder = divmod(index - 1, 26)
        name = chr(65 + remainder) + name
    return name


def _period_ranges():
    """The clock range of every time-of-day period, read from config."""
    morning_start, morning_end = config.MORNING
    afternoon_start, afternoon_end = config.AFTERNOON
    evening_start, evening_end = config.EVENING
    return {
        "morning": f"{morning_start:02d}:00 - {morning_end - 1:02d}:59",
        "afternoon": f"{afternoon_start:02d}:00 - {afternoon_end - 1:02d}:59",
        "evening": f"{evening_start:02d}:00 - {evening_end - 1:02d}:59",
        "night": f"00:00 - {morning_start - 1:02d}:59",
    }


def _classification_label(value):
    return CLASSIFICATION_LABELS.get(value, value or "-")


def _review_label(value):
    return REVIEW_LABELS.get(value, value or "-")


def _has_synthetic(events):
    return any(int(e.get("is_synthetic") or 0) for e in events)


def _resolved_range(events, summary, start, end):
    """The date range to report on: the caller's choice, else the data's."""
    if start and end:
        return start, end
    start = start or summary.get("first_date")
    end = end or summary.get("last_date")
    return start, end


# =====================================================================
# Excel workbook
# =====================================================================

def _cell_xml(row, column, value, style):
    reference = f"{_column_name(column)}{row}"
    if value is None or value == "":
        return f'<c r="{reference}" s="{style}"/>'
    if isinstance(value, bool):
        value = int(value)
    if isinstance(value, (int, float)):
        return f'<c r="{reference}" s="{style}"><v>{value}</v></c>'
    return (
        f'<c r="{reference}" s="{style}" t="inlineStr">'
        f'<is><t xml:space="preserve">{_escape(value)}</t></is></c>'
    )


def _row_xml(row, cells):
    """One worksheet row. `cells` is a list of (value, style) pairs."""
    parts = []
    for column, (value, style) in enumerate(cells, start=1):
        parts.append(_cell_xml(row, column, value, style))
    return f'<row r="{row}">{"".join(parts)}</row>'


def _sheet_xml(rows, column_widths, freeze_header=True):
    """Build one worksheet part.

    `rows` is a list of rows; each row is a list of (value, style) pairs.
    """
    body = [_row_xml(index, cells) for index, cells in enumerate(rows, start=1)]

    last_column = _column_name(max((len(r) for r in rows), default=1))
    dimension = f"A1:{last_column}{max(len(rows), 1)}"

    views = '<sheetView workbookViewId="0">'
    if freeze_header and rows:
        views += (
            '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" '
            'state="frozen"/><selection pane="bottomLeft" activeCell="A2" '
            'sqref="A2"/>'
        )
    views += "</sheetView>"

    cols = ""
    if column_widths:
        entries = "".join(
            f'<col min="{i}" max="{i}" width="{width}" customWidth="1"/>'
            for i, width in enumerate(column_widths, start=1)
        )
        cols = f"<cols>{entries}</cols>"

    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<dimension ref="{dimension}"/>'
        f"<sheetViews>{views}</sheetViews>"
        '<sheetFormatPr defaultRowHeight="15"/>'
        f"{cols}"
        f'<sheetData>{"".join(body)}</sheetData>'
        "</worksheet>"
    )


def _styles_xml():
    """A small style sheet: header row, title, bold label, amber warning."""
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="5">'
        '<font><sz val="11"/><name val="Calibri"/><family val="2"/></font>'
        '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/><family val="2"/></font>'
        '<font><b/><sz val="14"/><color rgb="FF08324A"/><name val="Calibri"/><family val="2"/></font>'
        '<font><b/><sz val="11"/><color rgb="FF08324A"/><name val="Calibri"/><family val="2"/></font>'
        '<font><sz val="11"/><color rgb="FF7A3B00"/><name val="Calibri"/><family val="2"/></font>'
        "</fonts>"
        '<fills count="4">'
        '<fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FF08324A"/><bgColor indexed="64"/></patternFill></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFFFF3DB"/><bgColor indexed="64"/></patternFill></fill>'
        "</fills>"
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="5">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="center"/></xf>'
        '<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
        '<xf numFmtId="0" fontId="3" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
        '<xf numFmtId="0" fontId="4" fillId="3" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
        "</cellXfs>"
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        "</styleSheet>"
    )


def _content_types_xml(sheet_count):
    overrides = "".join(
        f'<Override PartName="/xl/worksheets/sheet{index}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.'
        'spreadsheetml.worksheet+xml"/>'
        for index in range(1, sheet_count + 1)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        f"{overrides}"
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        "</Types>"
    )


def _root_rels_xml():
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )


def _workbook_xml(sheet_names):
    sheets = "".join(
        f'<sheet name="{_escape(name)}" sheetId="{index}" r:id="rId{index}"/>'
        for index, name in enumerate(sheet_names, start=1)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<sheets>{sheets}</sheets>"
        "</workbook>"
    )


def _workbook_rels_xml(sheet_count):
    relationships = "".join(
        f'<Relationship Id="rId{index}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        f'Target="worksheets/sheet{index}.xml"/>'
        for index in range(1, sheet_count + 1)
    )
    relationships += (
        f'<Relationship Id="rId{sheet_count + 1}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
        'Target="styles.xml"/>'
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f"{relationships}"
        "</Relationships>"
    )


def _summary_sheet(title, period, generated_at, summary, events):
    rows = [[(title, STYLE_TITLE)], []]
    rows.append([("Report generated", STYLE_LABEL), (generated_at.strftime("%Y-%m-%d %H:%M"), STYLE_DEFAULT)])
    rows.append([("Reporting period", STYLE_LABEL), (period, STYLE_DEFAULT)])
    rows.append([("Total mortality events", STYLE_LABEL), (summary.get("total", 0), STYLE_DEFAULT)])
    rows.append([("Confirmed", STYLE_LABEL), (summary.get("confirmed", 0), STYLE_DEFAULT)])
    rows.append([("Pending review", STYLE_LABEL), (summary.get("suspected", 0), STYLE_DEFAULT)])
    rows.append([("Dismissed", STYLE_LABEL), (summary.get("dismissed", 0), STYLE_DEFAULT)])
    rows.append([("Average per day", STYLE_LABEL), (round(summary.get("average_per_day", 0.0), 2), STYLE_DEFAULT)])
    peak = summary.get("peak_period")
    rows.append([
        ("Busiest time period", STYLE_LABEL),
        (f"{peak} ({summary.get('peak_period_count', 0)} events)" if peak else "-", STYLE_DEFAULT),
    ])
    worst_day = summary.get("worst_day")
    rows.append([
        ("Worst day", STYLE_LABEL),
        (f"{worst_day} ({summary.get('worst_day_count', 0)} events)" if worst_day else "-", STYLE_DEFAULT),
    ])
    rows.append([("Unique tracking IDs", STYLE_LABEL), (summary.get("unique_track_ids", 0), STYLE_DEFAULT)])
    rows.append([("Cameras in report", STYLE_LABEL), (summary.get("unique_cameras", 0), STYLE_DEFAULT)])
    rows.append([("First event", STYLE_LABEL), (summary.get("first_date") or "-", STYLE_DEFAULT)])
    rows.append([("Last event", STYLE_LABEL), (summary.get("last_date") or "-", STYLE_DEFAULT)])
    rows.append([])
    if _has_synthetic(events):
        rows.append([(SYNTHETIC_NOTE, STYLE_WARNING)])
    return rows


def _daily_sheet(events, start, end):
    rows = [[("Date", STYLE_HEADER), ("Mortality events", STYLE_HEADER)]]
    series = daily_series(events, start, end)
    for row in series:
        rows.append([(row["date"], STYLE_DEFAULT), (row["count"], STYLE_DEFAULT)])
    if len(rows) == 1:
        rows.append([("No events in the selected period", STYLE_DEFAULT), (0, STYLE_DEFAULT)])
    return rows


def _period_sheet(summary, events):
    ranges = _period_ranges()
    counts = summary.get("period_counts") or period_counts(events)
    rows = [[("Time of day", STYLE_HEADER), ("Clock range", STYLE_HEADER), ("Mortality events", STYLE_HEADER)]]
    for period in PERIODS:
        rows.append([
            (period.capitalize(), STYLE_DEFAULT),
            (ranges[period], STYLE_DEFAULT),
            (counts.get(period, 0), STYLE_DEFAULT),
        ])
    rows.append([("Total", STYLE_LABEL), ("", STYLE_DEFAULT), (sum(counts.get(p, 0) for p in PERIODS), STYLE_DEFAULT)])
    return rows


def _events_sheet(events):
    headers = [
        "Event ID", "Detection date and time", "Tracking ID", "Video timestamp (s)",
        "Classification", "Review status", "Camera", "Reviewed by",
        "Reviewed at", "Review note", "Evidence file",
    ]
    rows = [[(header, STYLE_HEADER) for header in headers]]
    for event in events:
        rows.append([
            (event.get("id"), STYLE_DEFAULT),
            (event.get("detected_at"), STYLE_DEFAULT),
            (event.get("track_id"), STYLE_DEFAULT),
            (event.get("video_seconds"), STYLE_DEFAULT),
            (_classification_label(event.get("classification")), STYLE_DEFAULT),
            (_review_label(event.get("review_status")), STYLE_DEFAULT),
            (event.get("camera_name") or "-", STYLE_DEFAULT),
            (event.get("reviewed_by") or "-", STYLE_DEFAULT),
            (event.get("reviewed_at") or "-", STYLE_DEFAULT),
            (event.get("review_note") or "-", STYLE_DEFAULT),
            (event.get("snapshot_path") or "-", STYLE_DEFAULT),
        ])
    if len(rows) == 1:
        rows.append([("No events in the selected period", STYLE_DEFAULT)] + [("", STYLE_DEFAULT)] * 10)
    return rows


def build_excel_report(events, summary, title, period, generated_at=None,
                       start=None, end=None):
    """Build the Excel workbook and return its bytes.

    The workbook has four sheets: Summary, Daily Summary, Time of Day and
    Events.
    """
    events = list(events or [])
    summary = summary or {}
    generated_at = generated_at or datetime.now()
    start, end = _resolved_range(events, summary, start, end)

    sheets = [
        ("Summary", _summary_sheet(title, period, generated_at, summary, events), [34, 46], False),
        ("Daily Summary", _daily_sheet(events, start, end), [16, 20], True),
        ("Time of Day", _period_sheet(summary, events), [16, 20, 20], True),
        (
            "Events",
            _events_sheet(events),
            [10, 22, 12, 18, 16, 15, 16, 16, 20, 30, 42],
            True,
        ),
    ]

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", _content_types_xml(len(sheets)))
        archive.writestr("_rels/.rels", _root_rels_xml())
        archive.writestr("xl/workbook.xml", _workbook_xml([name for name, _, _, _ in sheets]))
        archive.writestr("xl/_rels/workbook.xml.rels", _workbook_rels_xml(len(sheets)))
        archive.writestr("xl/styles.xml", _styles_xml())
        for index, (_, rows, widths, freeze) in enumerate(sheets, start=1):
            archive.writestr(
                f"xl/worksheets/sheet{index}.xml", _sheet_xml(rows, widths, freeze)
            )

    return buffer.getvalue()


# =====================================================================
# PDF report
# =====================================================================

PAGE_SIZE = (8.27, 11.69)  # A4 portrait, inches
ROWS_PER_TABLE_PAGE = 22
PHOTOS_PER_PAGE = 6


def _new_page():
    figure = plt.figure(figsize=PAGE_SIZE, dpi=150)
    figure.patch.set_facecolor("white")
    return figure


def _add_footer(figure, page_number, total_pages):
    figure.add_artist(
        plt.Line2D(
            [0.08, 0.92], [0.055, 0.055], color=LINE, linewidth=0.8,
            transform=figure.transFigure,
        )
    )
    figure.text(
        0.08, 0.035, "Bangus Mortality Monitor",
        fontsize=8, color=MUTED, ha="left", va="center",
    )
    figure.text(
        0.92, 0.035, f"Page {page_number} of {total_pages}",
        fontsize=8, color=MUTED, ha="right", va="center",
    )


def _add_header(figure, title, period, generated_at):
    figure.text(0.08, 0.945, title, fontsize=19, fontweight="bold", color=NAVY,
                ha="left", va="top")
    figure.text(
        0.08, 0.907,
        f"Generated: {generated_at.strftime('%Y-%m-%d %H:%M')}",
        fontsize=9.5, color=MUTED, ha="left", va="top",
    )
    figure.text(
        0.08, 0.889, f"Reporting period: {period}",
        fontsize=9.5, color=MUTED, ha="left", va="top",
    )
    figure.add_artist(
        plt.Line2D(
            [0.08, 0.92], [0.868, 0.868], color=TEAL, linewidth=2.4,
            transform=figure.transFigure,
        )
    )


def _add_warning_box(figure, message):
    figure.add_artist(
        plt.Rectangle(
            (0.08, 0.812), 0.84, 0.04, transform=figure.transFigure,
            facecolor="#FFF3DB", edgecolor=AMBER, linewidth=1.4, zorder=1,
        )
    )
    figure.text(
        0.10, 0.832, message, fontsize=9.5, color="#7A3B00",
        ha="left", va="center", zorder=2,
    )


def _add_summary_block(figure, summary):
    figure.text(0.08, 0.793, "Summary", fontsize=13, fontweight="bold",
                color=NAVY, ha="left", va="top")

    peak = summary.get("peak_period")
    worst_day = summary.get("worst_day")
    items = [
        ("Total mortality events", str(summary.get("total", 0))),
        ("Confirmed", str(summary.get("confirmed", 0))),
        ("Pending review", str(summary.get("suspected", 0))),
        ("Dismissed", str(summary.get("dismissed", 0))),
        ("Average per day", f"{summary.get('average_per_day', 0.0):.2f}"),
        ("Unique tracking IDs", str(summary.get("unique_track_ids", 0))),
        (
            "Busiest time period",
            f"{peak} ({summary.get('peak_period_count', 0)})" if peak else "-",
        ),
        (
            "Worst day",
            f"{worst_day} ({summary.get('worst_day_count', 0)})" if worst_day else "-",
        ),
    ]

    left = items[:4]
    right = items[4:]
    # Values are right-aligned inside their column so a long date cannot
    # run past the edge of the page.
    for column, value_edge, group in ((0.08, 0.48, left), (0.52, 0.92, right)):
        for index, (label, value) in enumerate(group):
            top = 0.762 - index * 0.028
            figure.text(column, top, label, fontsize=9.5, color=MUTED, ha="left", va="top")
            figure.text(value_edge, top, value, fontsize=9.5, fontweight="bold",
                        color=NAVY, ha="right", va="top")


def _style_chart_axes(axes):
    axes.set_facecolor("white")
    for spine in ("top", "right"):
        axes.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        axes.spines[spine].set_color(LINE)
    axes.tick_params(colors=MUTED, labelsize=8)
    axes.yaxis.grid(True, color="#E1EEF2", linewidth=0.7)
    axes.set_axisbelow(True)


def _draw_daily_trend(axes, events, start, end):
    series = daily_series(events, start, end)
    axes.set_title("Daily mortality trend", fontsize=11, fontweight="bold",
                   color=NAVY, loc="left", pad=8)
    if series:
        labels = [row["date"][5:] for row in series]
        values = [row["count"] for row in series]
        axes.bar(range(len(values)), values, color=TEAL, width=0.7)
        axes.set_xticks(range(len(labels)))
        if len(labels) > 12:
            axes.set_xticklabels(labels, rotation=45, ha="right")
        else:
            axes.set_xticklabels(labels)
        axes.set_ylabel("Events", fontsize=8, color=MUTED)
        axes.set_ylim(0, max(values) + 1)
    else:
        axes.text(0.5, 0.5, "No events in the selected period",
                  transform=axes.transAxes, ha="center", va="center",
                  fontsize=10, color=MUTED)
        axes.set_xticks([])
        axes.set_yticks([])
    _style_chart_axes(axes)


def _draw_period_distribution(axes, summary, events):
    counts = summary.get("period_counts") or period_counts(events)
    values = [counts.get(period, 0) for period in PERIODS]
    colors = [PERIOD_COLORS[period] for period in PERIODS]

    axes.set_title("Mortality by time of day", fontsize=11, fontweight="bold",
                   color=NAVY, loc="left", pad=8)
    bars = axes.bar(
        [period.capitalize() for period in PERIODS], values, color=colors, width=0.6
    )
    for bar, value in zip(bars, values):
        axes.text(
            bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.08, str(value),
            ha="center", va="bottom", fontsize=9, fontweight="bold", color=NAVY,
        )
    axes.set_ylabel("Events", fontsize=8, color=MUTED)
    axes.set_ylim(0, max(values + [0]) + 1)
    _style_chart_axes(axes)


def _event_table_page(chunk, table_number, title):
    figure = _new_page()
    figure.text(0.08, 0.945, "Detection event records", fontsize=14,
                fontweight="bold", color=NAVY, ha="left", va="top")
    figure.text(
        0.08, 0.918,
        f"{title} - table {table_number} - {len(chunk)} event(s)",
        fontsize=9, color=MUTED, ha="left", va="top",
    )

    axes = figure.add_axes([0.06, 0.075, 0.88, 0.80])
    axes.axis("off")

    columns = ["Event ID", "Date and time", "Track", "Classification", "Review", "Camera"]
    cell_text = []
    for event in chunk:
        cell_text.append([
            str(event.get("id", "")),
            str(event.get("detected_at", "")),
            str(event.get("track_id", "")),
            _classification_label(event.get("classification")),
            _review_label(event.get("review_status")),
            str(event.get("camera_name") or "-"),
        ])

    table = axes.table(
        cellText=cell_text, colLabels=columns, loc="upper center",
        cellLoc="left", colLoc="left",
        colWidths=[0.10, 0.26, 0.08, 0.20, 0.13, 0.17],
    )
    table.auto_set_font_size(False)
    table.set_fontsize(8)
    table.scale(1, 1.7)

    for (row, _column), cell in table.get_celld().items():
        cell.set_edgecolor(LINE)
        cell.set_linewidth(0.6)
        if row == 0:
            cell.set_facecolor(NAVY)
            cell.set_text_props(color="white", fontweight="bold", fontsize=8.5)
        else:
            if row % 2 == 0:
                cell.set_facecolor(MIST)
            cell.set_text_props(color=NAVY, fontsize=8)
    return figure


def _photo_pages(events):
    """One page per batch of detection photos."""
    photos = []
    for event in events:
        path = event.get("snapshot_path")
        if not path:
            continue
        if not Path(path).exists():
            continue
        photos.append(event)

    pages = []
    for start in range(0, len(photos), PHOTOS_PER_PAGE):
        batch = photos[start:start + PHOTOS_PER_PAGE]
        figure = _new_page()
        figure.text(0.08, 0.945, "Detection evidence", fontsize=14,
                    fontweight="bold", color=NAVY, ha="left", va="top")
        figure.text(
            0.08, 0.918,
            f"Photos {start + 1} to {start + len(batch)} of {len(photos)}",
            fontsize=9, color=MUTED, ha="left", va="top",
        )

        for index, event in enumerate(batch):
            column = index % 2
            row = index // 2
            left = 0.08 + column * 0.44
            top = 0.885 - row * 0.278

            axes = figure.add_axes([left, top - 0.215, 0.40, 0.215])
            axes.set_facecolor(MIST)
            try:
                image = plt.imread(event["snapshot_path"])
                axes.imshow(image, aspect="auto")
            except Exception:
                axes.text(0.5, 0.5, "Photo could not be read", ha="center",
                          va="center", fontsize=9, color=MUTED,
                          transform=axes.transAxes)
            axes.axis("off")

            detected = str(event.get("detected_at", ""))
            caption = (
                f"Event #{event.get('id', '')} - {detected[:16].replace('T', ' ')}"
                f" - Track {event.get('track_id', '')}"
                f" - {_review_label(event.get('review_status'))}"
            )
            figure.text(left, top - 0.222, caption, fontsize=7.5, color=MUTED,
                        ha="left", va="top")
        pages.append(figure)
    return pages


def _cover_page(events, summary, title, period, generated_at, start, end):
    """The first page: header, warning, summary and the two charts."""
    cover = _new_page()
    _add_header(cover, title, period, generated_at)
    if _has_synthetic(events):
        _add_warning_box(cover, SYNTHETIC_NOTE)
    _add_summary_block(cover, summary)

    trend_axes = cover.add_axes([0.075, 0.395, 0.85, 0.20])
    _draw_daily_trend(trend_axes, events, start, end)

    period_axes = cover.add_axes([0.075, 0.145, 0.85, 0.16])
    _draw_period_distribution(period_axes, summary, events)
    return cover


def build_pdf_report(events, summary, title, period, generated_at=None,
                     start=None, end=None):
    """Build the PDF report and return its bytes.

    Page 1 holds the header, the summary and the two charts. The event
    records follow on their own pages, then the detection photographs.
    """
    events = list(events or [])
    summary = summary or {}
    generated_at = generated_at or datetime.now()
    start, end = _resolved_range(events, summary, start, end)

    pages = [_cover_page(events, summary, title, period, generated_at, start, end)]

    ordered = sorted(events, key=lambda e: (e.get("detected_at") or "", e.get("id") or 0))
    table_number = 0
    for start_index in range(0, len(ordered), ROWS_PER_TABLE_PAGE):
        table_number += 1
        chunk = ordered[start_index:start_index + ROWS_PER_TABLE_PAGE]
        pages.append(_event_table_page(chunk, table_number, title))

    if not ordered:
        empty = _new_page()
        empty.text(0.08, 0.945, "Detection event records", fontsize=14,
                   fontweight="bold", color=NAVY, ha="left", va="top")
        empty.text(0.08, 0.55, "No mortality events were recorded in the selected period.",
                   fontsize=11, color=MUTED, ha="left", va="center")
        pages.append(empty)

    pages.extend(_photo_pages(ordered))

    buffer = io.BytesIO()
    with PdfPages(buffer) as pdf:
        total = len(pages)
        for number, figure in enumerate(pages, start=1):
            _add_footer(figure, number, total)
            pdf.savefig(figure)
            plt.close(figure)
        metadata = pdf.infodict()
        metadata["Title"] = title
        metadata["Subject"] = f"Reporting period: {period}"
        metadata["CreationDate"] = generated_at

    return buffer.getvalue()
