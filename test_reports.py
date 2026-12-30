"""Checks for the PDF and Excel report generators.

    python test_reports.py
"""

import io
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from logic.analytics import summarize
from reports.generator import build_excel_report, build_pdf_report

failures = []


def check(name, got, expected):
    ok = got == expected
    print(f"  {'OK  ' if ok else 'FAIL'} {name}: got {got!r}, expected {expected!r}")
    if not ok:
        failures.append(name)


def make_event(event_id, when, synthetic=0, snapshot=None, review_status="pending"):
    return {
        "id": event_id,
        "run_id": "run_T",
        "track_id": event_id,
        "detected_at": when.isoformat(timespec="seconds"),
        "hour": when.hour,
        "frame_number": event_id * 100,
        "video_seconds": float(event_id),
        "x1": 0.0, "y1": 0.0, "x2": 10.0, "y2": 10.0,
        "source": "sim",
        "snapshot_path": snapshot,
        "classification": "suspected_mortality",
        "review_status": review_status,
        "review_note": None,
        "reviewed_by": None,
        "reviewed_at": None,
        "camera_name": "Cage 1",
        "is_synthetic": synthetic,
    }


events = [
    make_event(1, datetime(2026, 11, 2, 7, 30), synthetic=1),
    make_event(2, datetime(2026, 11, 2, 14, 15), snapshot="does_not_exist.jpg"),
    make_event(3, datetime(2026, 11, 3, 19, 45), review_status="confirmed"),
]
summary = summarize(events)
TITLE = "Bangus Mortality Monitoring Report"
PERIOD = "2026-11-02 to 2026-11-03"

print("The Excel file")
xlsx = build_excel_report(events, summary, TITLE, PERIOD)
check("it is a zip file", xlsx[:2], b"PK")

archive = zipfile.ZipFile(io.BytesIO(xlsx))
check("the zip is not damaged", archive.testzip(), None)
check("the workbook is inside", "xl/workbook.xml" in archive.namelist(), True)

names = re.findall(r'name="([^"]+)"', archive.read("xl/workbook.xml").decode("utf-8"))
for sheet in ("Summary", "Daily Summary", "Time of Day", "Events"):
    check(f"the {sheet} sheet is there", sheet in names, True)

sheet_xml = archive.read("xl/worksheets/sheet4.xml").decode("utf-8")
check("every event is in the table", sheet_xml.count("<row"), len(events) + 1)
check("the event id is written", "Event ID" in sheet_xml or "event_id" in sheet_xml.lower(), True)

print("\nThe PDF")
pdf = build_pdf_report(events, summary, TITLE, PERIOD)
check("it is a pdf", pdf[:4], b"%PDF")
check("it is not empty", len(pdf) > 5000, True)
check("it has pages", pdf.count(b"/Type /Page") > 0 or pdf.count(b"/Type/Page") > 0, True)

print("\nAn empty selection")
empty_xlsx = build_excel_report([], summarize([]), TITLE, "No period")
check("the empty workbook is still valid", empty_xlsx[:2], b"PK")
empty_zip = zipfile.ZipFile(io.BytesIO(empty_xlsx))
check("the empty workbook is not damaged", empty_zip.testzip(), None)
empty_pdf = build_pdf_report([], summarize([]), TITLE, "No period")
check("the empty pdf is still valid", empty_pdf[:4], b"%PDF")

print()
if failures:
    print(f"TEST FAILED ({len(failures)} checks failed)")
    sys.exit(1)
print("TEST PASSED")
