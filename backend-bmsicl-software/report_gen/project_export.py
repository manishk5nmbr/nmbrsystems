"""The "Download full data" workbook.

Every project the user can see, one row each, keyed by Project Code and laid
out with the same headers as the import sheet — so the file can be edited in
Excel and uploaded back through Import to update those exact projects.

The district-wise layout holds the same rows split into one sheet per
district; import reads every sheet, so it round-trips the same way.
"""

from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from decimal import Decimal, InvalidOperation
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .models import assign_missing_project_codes
from .parser import (
    ALL_PROJECTS_SHEET_NAMES,
    IMPORT_TEMPLATE_COLUMNS,
    NO_DISTRICT_SHEET_TITLE,
)

EXPORT_SHEET_TITLE = "All Projects"
NOTES_SHEET_TITLE = "Notes"

# Excel sheet names: at most 31 characters, none of []:*?/\
_SHEET_TITLE_MAX = 31
_SHEET_TITLE_BAD_CHARS = re.compile(r"[\[\]:*?/\\]")

# Import-template key -> master grid row key, where they differ.
_ROW_KEY = {"ward": "ward_no"}

# Months before the system's fund-requirement window (Sep'26 onwards). Kept
# so the sheet matches the register layout; always blank.
EARLY_FUND_MONTHS = [
    ("fund_requirement_2026_06", "Fund requirement for June'26 (In Cr)"),
    ("fund_requirement_2026_07", "Fund requirement for July'26 (In Cr)"),
    ("fund_requirement_2026_08", "Fund requirement for August'26 (In Cr)"),
]


def _register_layout() -> list[tuple[str, str]]:
    """Import-template columns in the register sheet's order: Name of Project
    before Facility Type, and fund requirement from June'26. Import reads
    headers by name, so this order never affects upload."""
    relabel = {"subdivision": "Sub Division"}
    columns = [
        (key, relabel.get(key, label))
        for key, label in IMPORT_TEMPLATE_COLUMNS
        if key != "sl_no"
    ]
    keys = [key for key, _label in columns]
    name, facility = keys.index("project_name"), keys.index("facility_type")
    if facility < name:
        columns.insert(facility, columns.pop(name))
    first_month = [key for key, _label in columns].index("fund_requirement_2026_09")
    columns[first_month:first_month] = EARLY_FUND_MONTHS
    return columns


EXPORT_COLUMNS: list[tuple[str, str]] = [
    ("project_code", "Project Code"),
    ("sl_no", "Sl. No."),
    *_register_layout(),
]

# Shown for reference only: import ignores them (computed, or not saved by
# import), so edits there do nothing. Grey headers flag this in the sheet.
READ_ONLY_KEYS = {
    "project_code",
    "sl_no",
    "previous_physical_pct",
    "previous_financial_pct",
    "difference_physical_pct",
    "difference_financial_pct",
    "fund_requirement",
    *(key for key, _label in EARLY_FUND_MONTHS),
    "fund_requirement_2026_09",
    "fund_requirement_2026_10",
    "fund_requirement_2026_11",
    "fund_requirement_2026_12",
}

DATE_KEYS = {
    "nit_publish_date",
    "tec_completed",
    "financial_complete",
    "agreement_date",
    "work_order_date",
    "start_date",
    "completion_date",
    "expected_completion",
    "bill_submitted_date",
}

NUMBER_KEYS = {
    "aa_amount",
    "revised_aa_amount",
    "agreement_amount",
    "revised_amount",
    "physical_pct",
    "financial_pct",
    "previous_physical_pct",
    "previous_financial_pct",
    "difference_physical_pct",
    "difference_financial_pct",
    "bill_amount_hq",
    "expenditure",
    "fund_requirement",
    "fund_requirement_2026_09",
    "fund_requirement_2026_10",
    "fund_requirement_2026_11",
    "fund_requirement_2026_12",
}

# Kept as text so Excel never drops leading zeros or reformats them.
TEXT_KEYS = {"project_code", "ward"}

EXPORT_NOTES = [
    (
        "Project Code",
        "Do not change or copy the Project Code. It is how each row finds its project on "
        "upload, even if you edit the name, block or location. A code used twice, or one "
        "that no longer exists, is skipped and listed under Issues.",
    ),
    (
        "Blank cells",
        "A blank cell keeps the value already saved — it never clears it. To remove a "
        "value, edit that project in Project Master.",
    ),
    (
        "New projects",
        "Add new projects as new rows with the Project Code left blank.",
    ),
    (
        "Grey columns",
        "Grey headers are for reference only (Sl. No., previous / difference %, fund "
        "requirement). Import does not read them, so edits there are ignored.",
    ),
    (
        "As-on date",
        "Physical and financial % are saved for the as-on date you pick in Import. If a "
        "project's % and status are unchanged, no new progress entry is added.",
    ),
    (
        "Fresh copy",
        "Download a fresh copy each time before editing. Uploading an old file puts its "
        "older values back over newer changes made in the system.",
    ),
    (
        "Removing rows",
        "Deleting a row here does not delete the project. Use Cleanup or Project Master.",
    ),
]

DISTRICT_NOTES = [
    (
        "District sheets",
        "One sheet per district, A to Z. Upload this file as it is — every sheet is read. "
        "The District Name column decides a project's district, not the sheet it is on.",
    ),
    (
        NO_DISTRICT_SHEET_TITLE,
        f"The '{NO_DISTRICT_SHEET_TITLE}' sheet (if present) lists projects with no district "
        "saved. Fill District Name there to set one.",
    ),
]

_HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
_READ_ONLY_FILL = PatternFill("solid", fgColor="7F7F7F")
_CODE_FILL = PatternFill("solid", fgColor="EDEDED")
_THIN = Side(style="thin", color="D0D5DD")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


def _as_date(value):
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return dt.date.fromisoformat(text[:10])
    except ValueError:
        return text


def _as_number(value):
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return text


def _as_int(value):
    text = str(value or "").strip()
    return int(text) if text.isdigit() else (text or None)


def _cell_value(key: str, row: dict):
    value = row.get(_ROW_KEY.get(key, key))
    if key in DATE_KEYS:
        return _as_date(value)
    if key == "loa_issued":
        # A date, or a note such as "Yes" / "Under process".
        return _as_date(value)
    if key in NUMBER_KEYS:
        return _as_number(value)
    if key == "duration_tentative":
        return _as_int(value)
    if value in (None, ""):
        return None
    return str(value)


def export_rows(request=None) -> list[dict]:
    from .master_grid import _serialize_master, master_report_qs

    assign_missing_project_codes()
    rows = []
    for sl_no, project in enumerate(master_report_qs(request), 1):
        row = _serialize_master(project, sl_no=sl_no, request=request)
        row["project_code"] = project.project_code or ""
        _use_raw_percents(row, project)
        rows.append(row)
    return rows


def _plain(number: Decimal) -> str:
    """12.50 -> '12.5', 10 -> '10' (never '1E+1')."""
    if number == number.to_integral_value():
        return str(int(number))
    return format(number.normalize(), "f")


def _use_raw_percents(row: dict, project) -> None:
    """The grid rounds % to 1 decimal ("12.3%"); the round-trip file must not,
    or re-uploading would quietly overwrite 12.34 with 12.3."""
    values = {
        "physical_pct": getattr(project, "latest_physical", None),
        "financial_pct": getattr(project, "latest_financial", None),
        "previous_physical_pct": getattr(project, "previous_physical", None),
        "previous_financial_pct": getattr(project, "previous_financial", None),
    }
    for key, value in values.items():
        row[key] = "" if value is None else _plain(Decimal(value))
    for key, current, previous in (
        ("difference_physical_pct", "physical_pct", "previous_physical_pct"),
        ("difference_financial_pct", "financial_pct", "previous_financial_pct"),
    ):
        if row[current] and row[previous]:
            diff = Decimal(row[current]) - Decimal(row[previous])
            row[key] = _plain(diff)
        else:
            row[key] = ""


def _district_title(spellings: Counter) -> str:
    """Saran x179 + saran x61 -> 'Saran': a capitalised spelling first, then
    the most used one."""
    return max(
        spellings.items(), key=lambda item: (item[0][:1].isupper(), item[1])
    )[0]


def district_groups(rows: list[dict]) -> list[tuple[str, list[dict]]]:
    """Rows grouped by district, ignoring case, A to Z; projects with no
    district last. Every row lands in exactly one group, in its original order."""
    groups: dict[str, list[dict]] = {}
    spellings: dict[str, Counter] = {}
    for row in rows:
        name = str(row.get("district") or "").strip()
        key = name.casefold()
        groups.setdefault(key, []).append(row)
        spellings.setdefault(key, Counter())[name] += 1
    ordered = [
        (_district_title(spellings[key]), groups[key])
        for key in sorted(key for key in groups if key)
    ]
    if "" in groups:
        ordered.append((NO_DISTRICT_SHEET_TITLE, groups[""]))
    return ordered


def _sheet_title(name: str, used: set[str]) -> str:
    """A valid, unique (Excel ignores case) sheet name. Kept equal to the
    district name whenever possible: import uses it when District is blank."""
    base = _SHEET_TITLE_BAD_CHARS.sub(" ", name).strip()[:_SHEET_TITLE_MAX].strip()
    base = base or NO_DISTRICT_SHEET_TITLE
    title, n = base, 2
    while title.casefold() in used:
        suffix = f" ({n})"
        title = base[: _SHEET_TITLE_MAX - len(suffix)] + suffix
        n += 1
    used.add(title.casefold())
    return title


def build_project_export_bytes(rows: list[dict], by_district: bool = False) -> bytes:
    workbook = Workbook()
    if by_district:
        workbook.remove(workbook.active)
        # An "All Projects" sheet would make import skip every other sheet.
        used = {NOTES_SHEET_TITLE.casefold(), *ALL_PROJECTS_SHEET_NAMES}
        for name, group in district_groups(rows):
            sheet = workbook.create_sheet(_sheet_title(name, used))
            # Sl. No. restarts on each sheet; import never reads it.
            _write_projects_sheet(
                sheet, [{**row, "sl_no": i} for i, row in enumerate(group, 1)]
            )
    else:
        sheet = workbook.active
        sheet.title = EXPORT_SHEET_TITLE
        _write_projects_sheet(sheet, rows)

    _write_notes_sheet(
        workbook, EXPORT_NOTES + DISTRICT_NOTES if by_district else EXPORT_NOTES
    )
    workbook.active = 0

    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _write_projects_sheet(sheet, rows: list[dict]) -> None:
    header_align = Alignment(wrap_text=True, horizontal="center", vertical="center")

    for col, (key, label) in enumerate(EXPORT_COLUMNS, 1):
        cell = sheet.cell(1, col, label)
        cell.font = Font(bold=True, color="FFFFFF", size=10)
        cell.fill = _READ_ONLY_FILL if key in READ_ONLY_KEYS else _HEADER_FILL
        cell.alignment = header_align
        cell.border = _BORDER
        sheet.column_dimensions[get_column_letter(col)].width = min(
            28, max(14, len(label.replace("\n", " ")) + 2)
        )

    data_font = Font(size=9)
    for excel_row, row in enumerate(rows, 2):
        for col, (key, _label) in enumerate(EXPORT_COLUMNS, 1):
            cell = sheet.cell(excel_row, col, _cell_value(key, row))
            cell.font = data_font
            if isinstance(cell.value, dt.date):
                cell.number_format = "DD-MM-YYYY"
            elif key in TEXT_KEYS:
                cell.number_format = "@"
            if key == "project_code":
                cell.fill = _CODE_FILL

    last_col = get_column_letter(len(EXPORT_COLUMNS))
    sheet.auto_filter.ref = f"A1:{last_col}{max(len(rows) + 1, 2)}"
    sheet.freeze_panes = "B2"
    sheet.row_dimensions[1].height = 36


def _write_notes_sheet(workbook, entries: list[tuple[str, str]]) -> None:
    notes = workbook.create_sheet(NOTES_SHEET_TITLE)
    notes["A1"] = "Topic"
    notes["B1"] = "How to update with this file"
    for cell in (notes["A1"], notes["B1"]):
        cell.font = Font(bold=True, color="FFFFFF", size=10)
        cell.fill = _HEADER_FILL
    notes.column_dimensions["A"].width = 18
    notes.column_dimensions["B"].width = 96
    for index, (topic, detail) in enumerate(entries, 2):
        notes.cell(index, 1, topic)
        notes.cell(index, 2, detail)
        notes.cell(index, 2).alignment = Alignment(wrap_text=True, vertical="center")
        notes.row_dimensions[index].height = 36
    notes.freeze_panes = "A2"
