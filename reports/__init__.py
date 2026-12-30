"""Report generation for the Bangus Mortality Monitor.

Exports recorded mortality events as an Excel workbook and a PDF report.
Both formats are built with the standard library and the packages that are
already installed, so no extra dependency is needed.
"""

from reports.generator import build_excel_report, build_pdf_report

__all__ = ["build_excel_report", "build_pdf_report"]
