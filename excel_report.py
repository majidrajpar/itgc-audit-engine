"""Executive Excel workpaper generator for ITGC automated testing."""

from datetime import datetime
from pathlib import Path
import re
from typing import List

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, DoughnutChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.series import DataPoint
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from config import ITGCConfig
from controls import ControlResult
from ipe import IPERecord


NAVY = "1B365D"
SLATE = "334E68"
LIGHT_BG = "F0F4F8"
WHITE = "FFFFFF"
BORDER_GRAY = "D9E2EC"

STATUS_FILLS = {
    "PASS": PatternFill("solid", fgColor="D4EDDA"),
    "OBSERVATION": PatternFill("solid", fgColor="FFF3CD"),
    "DEFICIENCY": PatternFill("solid", fgColor="F8D7DA"),
    "INCOMPLETE": PatternFill("solid", fgColor="E2E3E5"),
    "NOT_TESTED": PatternFill("solid", fgColor="E2E3E5"),
    "NOT_PROVIDED": PatternFill("solid", fgColor="E2E3E5"),
    "CRITICAL": PatternFill("solid", fgColor="F5C6CB"),
    "HIGH": PatternFill("solid", fgColor="F8D7DA"),
    "MEDIUM": PatternFill("solid", fgColor="FFF3CD"),
    "LOW": PatternFill("solid", fgColor="E2E3E5"),
    "MISSING": PatternFill("solid", fgColor="F8D7DA"),
    "SCHEMA_DRIFT": PatternFill("solid", fgColor="FFF3CD"),
    "QUARANTINED_ROWS": PatternFill("solid", fgColor="FFF3CD"),
    "SELF_HEALED": PatternFill("solid", fgColor="D1ECF1"),
    "ERROR": PatternFill("solid", fgColor="F8D7DA"),
}

THIN_BORDER = Border(
    left=Side(style="thin", color=BORDER_GRAY),
    right=Side(style="thin", color=BORDER_GRAY),
    top=Side(style="thin", color=BORDER_GRAY),
    bottom=Side(style="thin", color=BORDER_GRAY),
)


ILLEGAL_XML_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _safe_cell_value(val):
    if pd.isna(val):
        return ""
    if isinstance(val, str):
        cleaned = ILLEGAL_XML_RE.sub("", val)
        if cleaned and cleaned[0] in FORMULA_PREFIXES:
            return f"'{cleaned}"
        return cleaned
    return val


def _style_header_row(ws, row_idx: int, col_count: int) -> None:
    fill = PatternFill("solid", fgColor=NAVY)
    font = Font(name="Calibri", size=11, bold=True, color=WHITE)
    for c in range(1, col_count + 1):
        cell = ws.cell(row=row_idx, column=c)
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        cell.border = THIN_BORDER
    ws.row_dimensions[row_idx].height = 24


def _autofit_columns(ws, max_width: int = 44) -> None:
    for col in ws.columns:
        col_letter = get_column_letter(col[0].column)
        max_len = 0
        for cell in col:
            val = "" if cell.value is None else str(cell.value)
            max_len = max(max_len, len(val))
        ws.column_dimensions[col_letter].width = min(max(max_len + 3, 12), max_width)


def _write_executive_summary(wb: Workbook, results: List[ControlResult], cfg: ITGCConfig) -> None:
    ws = wb.active
    ws.title = "Executive_Summary"
    ws.views.sheetView[0].showGridLines = False

    ws["A1"] = "IT General Controls (ITGC) Automated Testing Workpaper"
    ws["A1"].font = Font(name="Calibri", size=16, bold=True, color=NAVY)
    ws["A2"] = f"Audit Period: {cfg.audit_period_start} to {cfg.audit_period_end}   |   Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}"
    ws["A2"].font = Font(name="Calibri", size=10, italic=True, color=SLATE)

    total_pop = sum(r.population_size for r in results)
    total_exc = sum(r.exception_count for r in results)
    total_crit = sum(r.critical_count for r in results)
    total_high = sum(r.high_count for r in results)
    deficiencies = sum(1 for r in results if r.status == "DEFICIENCY")
    passed = sum(1 for r in results if r.status == "PASS")
    not_tested = sum(1 for r in results if r.status == "NOT_TESTED")

    kpis = [
        ("Controls in Scope", len(results)),
        ("Controls Tested", len(results) - not_tested),
        ("Not Tested (Data Not Provided)", not_tested),
        ("Controls Passed", passed),
        ("Control Deficiencies", deficiencies),
        ("Total Population Tested", total_pop),
        ("Total Exceptions Flagged", total_exc),
        ("Critical / High Exceptions", f"{total_crit} Critical / {total_high} High"),
    ]

    ws["A4"] = "Key Metrics"
    ws["A4"].font = Font(name="Calibri", size=12, bold=True, color=NAVY)
    _style_header_row(ws, 5, 2)
    ws["A5"], ws["B5"] = "Metric", "Value"

    for idx, (label, val) in enumerate(kpis, start=6):
        c1 = ws.cell(row=idx, column=1, value=label)
        c2 = ws.cell(row=idx, column=2, value=val)
        c1.font = Font(name="Calibri", size=11, bold=True)
        c2.font = Font(name="Calibri", size=11)
        c1.border = THIN_BORDER
        c2.border = THIN_BORDER

    # Domain Rollup
    start_row = 16
    ws.cell(row=start_row, column=1, value="Domain Summary").font = Font(name="Calibri", size=12, bold=True, color=NAVY)
    headers = ["Domain", "Controls", "Passed", "Observations", "Deficiencies", "Not Tested", "Total Exceptions"]
    for c_idx, h in enumerate(headers, start=1):
        ws.cell(row=start_row + 1, column=c_idx, value=h)
    _style_header_row(ws, start_row + 1, len(headers))

    domains = sorted({r.domain for r in results})
    for d_idx, dom in enumerate(domains, start=start_row + 2):
        d_res = [r for r in results if r.domain == dom]
        row_vals = [
            dom,
            len(d_res),
            sum(1 for r in d_res if r.status == "PASS"),
            sum(1 for r in d_res if r.status == "OBSERVATION"),
            sum(1 for r in d_res if r.status == "DEFICIENCY"),
            sum(1 for r in d_res if r.status == "NOT_TESTED"),
            sum(r.exception_count for r in d_res),
        ]
        for c_idx, val in enumerate(row_vals, start=1):
            cell = ws.cell(row=d_idx, column=c_idx, value=val)
            cell.font = Font(name="Calibri", size=10)
            cell.border = THIN_BORDER

    # Compact Board-Pack Chart Data Tables (rows 23-28, cols A-B and D-E)
    total_med = sum(r.medium_count for r in results)
    total_low = sum(r.low_count for r in results)
    observations = sum(1 for r in results if r.status == "OBSERVATION")

    sev_start = start_row + len(domains) + 4
    ws.cell(row=sev_start, column=1, value="Severity").font = Font(name="Calibri", size=10, bold=True, color=WHITE)
    ws.cell(row=sev_start, column=2, value="Count").font = Font(name="Calibri", size=10, bold=True, color=WHITE)
    _style_header_row(ws, sev_start, 2)
    sev_data = [("Critical", total_crit), ("High", total_high), ("Medium", total_med), ("Low", total_low)]
    for i, (lbl, cnt) in enumerate(sev_data, start=sev_start + 1):
        ws.cell(row=i, column=1, value=lbl).border = THIN_BORDER
        ws.cell(row=i, column=2, value=cnt).border = THIN_BORDER

    ws.cell(row=sev_start, column=4, value="Control Rating").font = Font(name="Calibri", size=10, bold=True, color=WHITE)
    ws.cell(row=sev_start, column=5, value="Controls").font = Font(name="Calibri", size=10, bold=True, color=WHITE)
    for c_i in (4, 5):
        cell = ws.cell(row=sev_start, column=c_i)
        cell.fill = PatternFill("solid", fgColor=NAVY)
        cell.border = THIN_BORDER
    rating_data = [("Passed", passed), ("Observation", observations), ("Deficiency", deficiencies), ("Not Tested", not_tested)]
    for i, (lbl, cnt) in enumerate(rating_data, start=sev_start + 1):
        ws.cell(row=i, column=4, value=lbl).border = THIN_BORDER
        ws.cell(row=i, column=5, value=cnt).border = THIN_BORDER

    # Chart 1: Control Rating Breakdown (Doughnut) -> I4
    c_rating = DoughnutChart()
    c_rating.title = "Control Rating Breakdown"
    c_rating.style = 10
    c_rating.width = 14.5
    c_rating.height = 8.2
    c_rating.legend.position = "b"
    data_ref = Reference(ws, min_col=5, min_row=sev_start, max_row=sev_start + 4)
    cats_ref = Reference(ws, min_col=4, min_row=sev_start + 1, max_row=sev_start + 4)
    c_rating.add_data(data_ref, titles_from_data=True)
    c_rating.set_categories(cats_ref)
    c_rating.dataLabels = DataLabelList()
    c_rating.dataLabels.showVal = True
    c_rating.dataLabels.showPercent = True
    slice_colors = ["16A34A", "D97706", "DC2626", "94A3B8"]
    for idx_c, hex_c in enumerate(slice_colors):
        pt = DataPoint(idx=idx_c)
        pt.graphicalProperties.solidFill = hex_c
        c_rating.series[0].dPt.append(pt)
    ws.add_chart(c_rating, "I4")

    # Chart 2: Exceptions by Severity (Column) -> R4
    c_sev = BarChart()
    c_sev.type = "col"
    c_sev.title = "Exceptions by Severity"
    c_sev.y_axis.title = "Count"
    c_sev.legend = None
    c_sev.width = 14.5
    c_sev.height = 8.2
    sev_ref = Reference(ws, min_col=2, min_row=sev_start, max_row=sev_start + 4)
    sev_cats = Reference(ws, min_col=1, min_row=sev_start + 1, max_row=sev_start + 4)
    c_sev.add_data(sev_ref, titles_from_data=True)
    c_sev.set_categories(sev_cats)
    c_sev.dataLabels = DataLabelList()
    c_sev.dataLabels.showVal = True
    sev_colors = ["991B1B", "DC2626", "D97706", "64748B"]
    for idx_c, hex_c in enumerate(sev_colors):
        pt = DataPoint(idx=idx_c)
        pt.graphicalProperties.solidFill = hex_c
        c_sev.series[0].dPt.append(pt)
    ws.add_chart(c_sev, "R4")

    # Chart 3: Exceptions by Domain (Column) -> I21
    c_dom = BarChart()
    c_dom.type = "col"
    c_dom.title = "Exceptions by ITGC Domain"
    c_dom.y_axis.title = "Exceptions"
    c_dom.legend = None
    c_dom.width = 14.5
    c_dom.height = 8.5
    dom_data = Reference(ws, min_col=7, min_row=start_row + 1, max_row=start_row + 1 + len(domains))
    dom_cats = Reference(ws, min_col=1, min_row=start_row + 2, max_row=start_row + 1 + len(domains))
    c_dom.add_data(dom_data, titles_from_data=True)
    c_dom.set_categories(dom_cats)
    c_dom.dataLabels = DataLabelList()
    c_dom.dataLabels.showVal = True
    c_dom.series[0].graphicalProperties.solidFill = NAVY
    ws.add_chart(c_dom, "I21")

    # Chart 4: Exceptions by Control (Horizontal Bar, sourcing Control_Matrix) -> R21
    cm_ws = wb["Control_Matrix"]
    c_ctrl = BarChart()
    c_ctrl.type = "bar"
    c_ctrl.title = "Exceptions by Control"
    c_ctrl.x_axis.title = "Control ID"
    c_ctrl.y_axis.title = "Exceptions"
    c_ctrl.legend = None
    c_ctrl.width = 14.5
    c_ctrl.height = 8.5
    ctrl_data = Reference(cm_ws, min_col=5, min_row=1, max_row=len(results) + 1)
    ctrl_cats = Reference(cm_ws, min_col=1, min_row=2, max_row=len(results) + 1)
    c_ctrl.add_data(ctrl_data, titles_from_data=True)
    c_ctrl.set_categories(ctrl_cats)
    c_ctrl.dataLabels = DataLabelList()
    c_ctrl.dataLabels.showVal = True
    c_ctrl.series[0].graphicalProperties.solidFill = SLATE
    ws.add_chart(c_ctrl, "R21")

    _autofit_columns(ws)


def _write_control_matrix(wb: Workbook, results: List[ControlResult]) -> None:
    ws = wb.create_sheet("Control_Matrix")
    headers = [
        "Control ID",
        "Domain",
        "Control Objective",
        "Population",
        "Exceptions",
        "Exception Rate",
        "Critical",
        "High",
        "Medium",
        "Low",
        "Rating",
        "Summary Note",
        "Exception Tab",
    ]
    ws.append(headers)
    _style_header_row(ws, 1, len(headers))
    ws.freeze_panes = "A2"

    for r_idx, r in enumerate(results, start=2):
        rate = (r.exception_count / r.population_size) if r.population_size > 0 else 0.0
        tab_name = f"Exc_{r.control_id.replace('-', '_')}" if r.exception_count > 0 else ""
        row_vals = [
            r.control_id,
            r.domain,
            r.title,
            r.population_size,
            r.exception_count,
            rate,
            r.critical_count,
            r.high_count,
            r.medium_count,
            r.low_count,
            r.status,
            r.summary_note,
            tab_name if tab_name else "None",
        ]
        for c_idx, val in enumerate(row_vals, start=1):
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            cell.font = Font(name="Calibri", size=10)
            cell.border = THIN_BORDER
            if c_idx == 6:
                cell.number_format = "0.00%"
            if c_idx == 11 and r.status in STATUS_FILLS:
                cell.fill = STATUS_FILLS[r.status]
                cell.font = Font(name="Calibri", size=10, bold=True)
            if c_idx == 13 and tab_name:
                cell.hyperlink = f"#{tab_name}!A1"
                cell.font = Font(name="Calibri", size=10, color="0563C1", underline="single")

    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(results) + 1}"
    _autofit_columns(ws)


def _write_ipe_check(wb: Workbook, ipe_records: List[IPERecord], quarantine_df: pd.DataFrame) -> None:
    ws = wb.create_sheet("IPE_Check")
    headers = [
        "Table",
        "File",
        "Status",
        "SHA-256 (16)",
        "Valid Rows",
        "Quarantined",
        "Null Key Rows",
        "Date Min",
        "Date Max",
        "Missing Columns",
        "Extra Columns",
        "Notes",
    ]
    ws.append(headers)
    _style_header_row(ws, 1, len(headers))
    ws.freeze_panes = "A2"

    for r_idx, rec in enumerate(ipe_records, start=2):
        vals = [
            rec.table_name,
            rec.file_path,
            rec.status,
            rec.sha256,
            rec.row_count,
            rec.quarantined_rows,
            rec.null_key_rows,
            rec.date_min,
            rec.date_max,
            rec.missing_columns,
            rec.extra_columns,
            rec.notes,
        ]
        for c_idx, val in enumerate(vals, start=1):
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            cell.font = Font(name="Calibri", size=10)
            cell.border = THIN_BORDER
            if c_idx == 3 and rec.status in STATUS_FILLS:
                cell.fill = STATUS_FILLS[rec.status]
                cell.font = Font(name="Calibri", size=10, bold=True)

    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(ipe_records) + 1}"
    _autofit_columns(ws)

    if not quarantine_df.empty:
        qws = wb.create_sheet("Quarantined_Rows")
        q_headers = list(quarantine_df.columns)
        qws.append(q_headers)
        _style_header_row(qws, 1, len(q_headers))
        qws.freeze_panes = "A2"
        for r_idx, row in enumerate(quarantine_df.itertuples(index=False), start=2):
            for c_idx, val in enumerate(row, start=1):
                cell = qws.cell(row=r_idx, column=c_idx, value=_safe_cell_value(str(val)))
                cell.font = Font(name="Calibri", size=10)
                cell.border = THIN_BORDER
        _autofit_columns(qws)


def _write_exception_tabs(wb: Workbook, results: List[ControlResult]) -> None:
    for r in results:
        if r.exceptions_df.empty:
            continue
        tab_name = f"Exc_{r.control_id.replace('-', '_')}"[:31]
        ws = wb.create_sheet(tab_name)
        headers = list(r.exceptions_df.columns)
        ws.append(headers)
        _style_header_row(ws, 1, len(headers))
        ws.freeze_panes = "A2"

        sev_col_idx = headers.index("severity") + 1 if "severity" in headers else None

        for r_idx, row in enumerate(r.exceptions_df.itertuples(index=False), start=2):
            for c_idx, val in enumerate(row, start=1):
                cell = ws.cell(row=r_idx, column=c_idx, value=_safe_cell_value(val))
                cell.font = Font(name="Calibri", size=10)
                cell.border = THIN_BORDER
                if sev_col_idx and c_idx == sev_col_idx:
                    sev_key = str(val).strip().upper()
                    if sev_key in STATUS_FILLS:
                        cell.fill = STATUS_FILLS[sev_key]
                        cell.font = Font(name="Calibri", size=10, bold=True)

        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(r.exceptions_df) + 1}"
        _autofit_columns(ws)


def generate_excel_report(
    out_path: Path,
    results: List[ControlResult],
    ipe_records: List[IPERecord],
    quarantine_df: pd.DataFrame,
    cfg: ITGCConfig,
) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    _write_control_matrix(wb, results)
    _write_executive_summary(wb, results, cfg)
    _write_ipe_check(wb, ipe_records, quarantine_df)
    _write_exception_tabs(wb, results)
    wb.save(out_path)
    return out_path
