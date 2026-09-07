from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from openpyxl import load_workbook


def cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (dt.datetime, dt.date)):
        return value.isoformat()[:10]
    return re.sub(r"\s+", " ", str(value).strip())


def header_row_index(rows: list[tuple], scan: int = 8) -> int:
    best_i, best = 0, -1.0
    for i, row in enumerate(rows[:scan]):
        filled = [c for c in row if c not in (None, "")]
        texts = [str(c) for c in filled if isinstance(c, str) and len(str(c)) > 2]
        score = len(filled) + 2 * sum(1 for t in texts if re.search(r"[A-Za-z]{3}", t))
        if score > best:
            best_i, best = i, score
    return best_i


def find_col(
    headers: list[str], *parts: str, exclude: tuple[str, ...] = ()
) -> int | None:
    needles = [p.lower() for p in parts]
    skips = [e.lower() for e in exclude]
    for i, header in enumerate(headers):
        hl = header.lower()
        if all(n in hl for n in needles) and not any(skip in hl for skip in skips):
            return i
    return None


def col_text(raw, index: int | None) -> str:
    if index is None or index >= len(raw):
        return ""
    return cell_text(raw[index])


def parse_number(raw) -> tuple[Decimal | None, str]:
    if raw is None or raw == "":
        return None, ""
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return Decimal(str(raw)), str(raw)
    text = cell_text(raw)
    cleaned = text.replace(",", "")
    match = re.search(r"(-?\d+(?:\.\d+)?)", cleaned)
    if not match:
        return None, text
    try:
        return Decimal(match.group(1)), text
    except InvalidOperation:
        return None, text


def parse_pct(raw) -> tuple[Decimal | None, str]:
    value, text = parse_number(raw)
    if value is None:
        return None, "AS_GIVEN"
    if value < 0:
        return value, "AS_GIVEN"
    if value <= 1:
        return value * 100, "RESCALED_FROM_FRACTION"
    if value > 100:
        return Decimal("100"), "AS_GIVEN"
    return value, "AS_GIVEN"


def slug(value: str) -> str:
    value = cell_text(value).lower()
    value = re.sub(r"[^a-z0-9]+", "-", value).strip("-")
    return value or "blank"


def _merged_value_overlay(ws) -> dict[tuple[int, int], object]:
    overlay: dict[tuple[int, int], object] = {}
    merged = getattr(ws, "merged_cells", None)
    ranges = list(getattr(merged, "ranges", []) or [])
    for rng in ranges:
        value = ws.cell(rng.min_row, rng.min_col).value
        if value in (None, ""):
            continue
        for row in range(rng.min_row, rng.max_row + 1):
            for col in range(rng.min_col, rng.max_col + 1):
                overlay[(row, col)] = value
    return overlay


def _sheet_rows_with_merges(ws) -> list[tuple]:
    overlay = _merged_value_overlay(ws)
    max_fill_col = max((col for _, col in overlay), default=0)
    rows: list[tuple] = []
    for excel_row, raw in enumerate(ws.iter_rows(values_only=True), start=1):
        if not overlay:
            rows.append(tuple(raw))
            continue
        width = max(len(raw), max_fill_col)
        cells = list(raw) + [None] * (width - len(raw))
        for col in range(1, width + 1):
            fill = overlay.get((excel_row, col))
            if fill is not None and cells[col - 1] in (None, ""):
                cells[col - 1] = fill
        rows.append(tuple(cells))
    return rows


@dataclass
class ParsedIssue:
    column_name: str
    raw_value: str
    issue_type: str
    severity: str
    suggested_value: str = ""


@dataclass
class ParsedRow:
    source_sheet: str
    source_row: int
    district_raw: str
    constituency_raw: str
    block_raw: str
    location_raw: str
    project_name: str
    fund_raw: str
    aa_raw: str
    aa_value: Decimal | None
    agency_raw: str
    agreement_raw: str
    start_raw: str
    completion_raw: str
    physical_pct: Decimal | None
    financial_pct: Decimal | None
    pct_scale: str
    status_text: str
    remarks: str
    expected_completion_raw: str
    sanction_raw: str = ""
    revised_aa_raw: str = ""
    revised_aa_value: Decimal | None = None
    nit_publish_raw: str = ""
    tec_completed_raw: str = ""
    financial_complete_raw: str = ""
    loa_issued_raw: str = ""
    revised_amount_raw: str = ""
    revised_amount_value: Decimal | None = None
    agreement_date_raw: str = ""
    work_order_date_raw: str = ""
    duration_months_raw: str = ""
    issues: list[ParsedIssue] = field(default_factory=list)


def parse_district_wise(path) -> list[ParsedRow]:
    wb = load_workbook(path, data_only=True)
    rows: list[ParsedRow] = []
    try:
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            if re.fullmatch(r"sheet\d+", sheet_name.strip().lower()):
                continue
            sheet_rows = _sheet_rows_with_merges(ws)
            preview = sheet_rows[:8]
            if not preview or not any(
                any(c not in (None, "") for c in r) for r in preview
            ):
                continue
            hr = header_row_index(preview)
            headers = [cell_text(c) for c in preview[hr]]
            i_proj = find_col(headers, "name of project")
            if i_proj is None:
                i_proj = find_col(headers, "project")
            if i_proj is None:
                continue
            i_dist = find_col(headers, "district")
            i_vs = find_col(headers, "vidhan")
            i_block = find_col(headers, "block")
            i_loc = find_col(headers, "location")
            i_fund = find_col(headers, "source")
            i_sanction = find_col(headers, "sanction")
            i_rev_aa = find_col(headers, "revised", "a.a") or find_col(
                headers, "revised", "a. a"
            )
            i_aa = find_col(headers, "a. a", exclude=("revised",))
            if i_aa is None:
                i_aa = find_col(headers, "a.a", exclude=("revised",))
            if i_aa is None:
                i_aa = find_col(headers, "a/a", exclude=("revised",))
            i_nit = find_col(headers, "nit")
            i_tec = find_col(headers, "tec")
            i_fin_complete = find_col(headers, "financial complete")
            i_loa = find_col(headers, "loa")
            i_ag = find_col(headers, "agency")
            i_agr = find_col(headers, "agreement amount")
            if i_agr is None:
                i_agr = find_col(headers, "agreement", exclude=("date",))
            i_rev_amt = find_col(headers, "revised amount")
            i_agr_date = find_col(headers, "agreement date")
            i_wo = find_col(headers, "work order")
            i_start = find_col(headers, "date of start")
            i_duration = find_col(headers, "duration")
            i_end = find_col(headers, "date of completion", exclude=("expected",))
            if i_end is not None and i_start is not None and i_end == i_start:
                i_end = i_start + 1 if i_start + 1 < len(headers) else i_end
            i_phys = find_col(headers, "physical")
            i_fin = find_col(headers, "financial", exclude=("complete",))
            i_stat = find_col(headers, "current status")
            i_rem = find_col(headers, "remarks")
            i_exp = find_col(headers, "expected")
            excel_row = hr + 1
            for raw in sheet_rows[hr + 1 :]:
                excel_row += 1
                project_name = col_text(raw, i_proj)
                if not project_name:
                    continue
                aa_value, aa_raw = parse_number(
                    raw[i_aa] if i_aa is not None and i_aa < len(raw) else None
                )
                rev_aa_value, rev_aa_raw = parse_number(
                    raw[i_rev_aa]
                    if i_rev_aa is not None and i_rev_aa < len(raw)
                    else None
                )
                rev_amt_value, rev_amt_raw = parse_number(
                    raw[i_rev_amt]
                    if i_rev_amt is not None and i_rev_amt < len(raw)
                    else None
                )
                phys, phys_scale = parse_pct(
                    raw[i_phys] if i_phys is not None and i_phys < len(raw) else None
                )
                fin, _ = parse_pct(
                    raw[i_fin] if i_fin is not None and i_fin < len(raw) else None
                )
                parsed = ParsedRow(
                    source_sheet=sheet_name,
                    source_row=excel_row,
                    district_raw=col_text(raw, i_dist) or sheet_name,
                    constituency_raw=col_text(raw, i_vs),
                    block_raw=col_text(raw, i_block),
                    location_raw=col_text(raw, i_loc),
                    project_name=project_name,
                    fund_raw=col_text(raw, i_fund),
                    aa_raw=aa_raw,
                    aa_value=aa_value,
                    agency_raw=col_text(raw, i_ag),
                    agreement_raw=col_text(raw, i_agr),
                    start_raw=col_text(raw, i_start),
                    completion_raw=col_text(raw, i_end),
                    physical_pct=phys,
                    financial_pct=fin,
                    pct_scale=phys_scale,
                    status_text=col_text(raw, i_stat),
                    remarks=col_text(raw, i_rem),
                    expected_completion_raw=col_text(raw, i_exp),
                    sanction_raw=col_text(raw, i_sanction),
                    revised_aa_raw=rev_aa_raw,
                    revised_aa_value=rev_aa_value,
                    nit_publish_raw=col_text(raw, i_nit),
                    tec_completed_raw=col_text(raw, i_tec),
                    financial_complete_raw=col_text(raw, i_fin_complete),
                    loa_issued_raw=col_text(raw, i_loa),
                    revised_amount_raw=rev_amt_raw,
                    revised_amount_value=rev_amt_value,
                    agreement_date_raw=col_text(raw, i_agr_date),
                    work_order_date_raw=col_text(raw, i_wo),
                    duration_months_raw=col_text(raw, i_duration)[:80],
                )
                if "package" in parsed.agreement_raw.lower():
                    parsed.issues.append(
                        ParsedIssue(
                            "Agreement Amount",
                            parsed.agreement_raw,
                            "PACKAGE_AMOUNT",
                            "WARN",
                        )
                    )
                rows.append(parsed)
    finally:
        wb.close()
    return rows
