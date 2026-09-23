from __future__ import annotations

from collections import Counter, defaultdict
from decimal import Decimal
from io import BytesIO

from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from .generators import (HEADER_FILL, R1_SHEETS, THIN, TITLE_FILL, _data_style,
                         _header_style, _save_run, excel_filename)
from .models import District

UNASSIGNED = "Unassigned"
INVALID_SHEET = "".maketrans({c: " " for c in r"\/*?:[]"})

ABS_CODE = "ABS"
ABS_NAME = "Abstract Summary"

COLUMN_LEGEND = [
    {
        "column": "Total No of Projects Approved",
        "description": "Count of projects in the row (Project master where count_in_rollups is true).",
    },
    {
        "column": "Total Cost (Approx)",
        "description": "Sum of A.A. Amount for those projects, in crore.",
    },
    {
        "column": "Unit Cost (In Cr)",
        "description": "A.A. Amount. When amounts differ in the row, this is Total Cost ÷ count.",
    },
    {
        "column": "Completed",
        "description": "Count of completed projects, from Status as of the as-on date.",
    },
    {
        "column": "In Progress",
        "description": "Count of projects where work is ongoing.",
    },
    {
        "column": "In Tender / Re-Tender",
        "description": "Count of projects in Tender / Re-tender.",
    },
    {
        "column": "Land Issue",
        "description": "Count of projects having Land issue.",
    },
    {
        "column": "Work Not Started",
        "description": "Count of projects where work has not started.",
    },
    {
        "column": "Dropped",
        "description": "Count of projects proposed to be dropped or already dropped.",
    },
    {
        "column": "LOA / Ag.",
        "description": "Count of projects in the LoA / agreement phase.",
    },
    {
        "column": "Other",
        "description": "Count of projects in NOC awaited, on hold, blank, or any other status.",
    },
]

STATUS_MAP = [
    {
        "bucket": "Complete",
        "key": "complete",
        "statuses": "Completed, Handed over",
    },
    {
        "bucket": "Progress",
        "key": "progress",
        "statuses": "In progress",
    },
    {
        "bucket": "Tender / Retender",
        "key": "tender",
        "statuses": "In tender, Tender finalised",
    },
    {
        "bucket": "Land issue",
        "key": "land_issue",
        "statuses": "Land issue",
    },
    {
        "bucket": "Work not started",
        "key": "not_started",
        "statuses": "Not started",
    },
    {
        "bucket": "Dropped",
        "key": "dropped",
        "statuses": "Dropped, To be dropped",
    },
    {
        "bucket": "LOA/Ag.",
        "key": "loa",
        "statuses": "LOA issued",
    },
    {
        "bucket": "Other",
        "key": "other",
        "statuses": "On hold, blank, or any status not listed above",
    },
]

BUCKET_CODES = (
    ("complete", {"COMPLETED", "HANDED_OVER"}),
    ("progress", {"IN_PROGRESS"}),
    ("tender", {"IN_TENDER", "TENDER_FINALISED"}),
    ("land_issue", {"LAND_ISSUE"}),
    ("not_started", {"NOT_STARTED"}),
    ("dropped", {"DROPPED", "TO_BE_DROPPED"}),
    ("loa", {"LOA_ISSUED"}),
)

BUCKET_KEYS = tuple(key for key, _codes in BUCKET_CODES) + ("other",)

# Grid / report row order: ongoing → land issues → tender → completed → others.
STATUS_DISPLAY_RANK = {
    "IN_PROGRESS": 0,
    "LAND_ISSUE": 1,
    "IN_TENDER": 2,
    "TENDER_FINALISED": 2,
    "COMPLETED": 3,
    "HANDED_OVER": 3,
}
STATUS_DISPLAY_OTHER_RANK = 4
STATUS_PRIORITY_SORT_KEY = "status_priority"

STATUS_LABELS = {
    "NOT_STARTED": "Not started",
    "IN_TENDER": "In tender",
    "TENDER_FINALISED": "Tender finalised",
    "LOA_ISSUED": "LOA issued",
    "IN_PROGRESS": "In progress",
    "COMPLETED": "Completed",
    "HANDED_OVER": "Handed over",
    "TO_BE_DROPPED": "To be dropped",
    "DROPPED": "Dropped",
    "ON_HOLD": "On hold",
    "LAND_ISSUE": "Land Issue",
}

SCHEME_LABELS = {
    "HEALTH-DEPT": "Health Dept",
    "PM-ABHIM": "PM-ABHIM",
    "NHM": "NHM",
    "SHS": "SHS",
    "XV-FC": "XV-FC",
    "7-NISHCHAY": "7-Nishchay",
    "ECRP-II": "ECRP-II",
    "AYUSH": "Ayush",
    "PMJVK": "PMJVK",
    "STATE": "State Fund",
    "CSS": "CSS",
    "AGRI-DEPT": "Agriculture Dept",
}

MAJOR_CLASS_ORDER = {code: index for index, (code, _name) in enumerate(R1_SHEETS)}

GROUPING_RULE = (
    "Name of Project uses Project Group if it is set, otherwise Facility type, "
    "otherwise the major-project class, otherwise Unassigned. Scheme rows use "
    "Source of Fund. District rows use District Name."
)
COST_RULE = (
    "Total Cost is the sum of A.A. Amount (crore). Unit Cost is that total "
    "divided by the project count — the same A.A. Amount when every project "
    "in the row has the same approval value."
)
AS_ON_RULE = (
    "Status is taken from Project master. Progress figures on other reports use "
    "the latest Physical / Financial Progress row on or before the as-on date. "
    "Each project is counted in exactly one bucket, so the eight status "
    "columns add up to Nos of Project Approved."
)

ABS_HOW = (
    "Portfolio counters from Project master plus the latest lifecycle subset "
    "row per table. Projects with Project master count_in_rollups turned off "
    "are left out. Rows are grouped by project type, scheme, or district. Status buckets "
    "follow Project master Status. Costs are summed from the latest "
    "Administrative Approval amount — nothing is stored."
)
ABS_SIGNIFICANCE = (
    "Single-page leadership abstract: how many works are sanctioned, what "
    "they cost, and how many sit in Complete / Progress / Tender / Land / "
    "Not started / Dropped / LoA / Other."
)

ABS_DEFINITION = {
    "code": ABS_CODE,
    "name": ABS_NAME,
    "source": "Project master, rolled up by type, scheme, and district",
    "how": ABS_HOW,
    "significance": ABS_SIGNIFICANCE,
}

COST_COLUMNS = [
    ("sl_no", "Sr. No."),
    ("name", "Name"),
    ("approved", "Nos of Project Approved"),
    ("total_cost", "Total Cost (Approx)"),
    ("unit_cost", "Unit Cost (In Cr)"),
    ("complete", "Complete"),
    ("progress", "Progress"),
    ("tender", "Tender / Retender"),
    ("land_issue", "Land issue"),
    ("not_started", "Work not started"),
    ("dropped", "Dropped"),
    ("loa", "LOA/Ag."),
    ("other", "Other"),
    ("other_remark", "Other's Remark"),
]

COUNT_COLUMNS = [
    ("sl_no", "Sr. No."),
    ("name", "Name of District"),
    ("approved", "Nos of Project Approved"),
    ("complete", "Complete"),
    ("progress", "Progress"),
    ("tender", "Tender / Retender"),
    ("land_issue", "Land issue"),
    ("not_started", "Work not started"),
    ("dropped", "Dropped"),
    ("loa", "LOA/Ag."),
    ("other", "Other"),
    ("other_remark", "Other's Remark"),
]

def _ordered_abs_columns(pairs):
    from .column_layouts import ordered_column_dicts, ordered_column_pairs

    if pairs and isinstance(pairs[0], dict):
        return ordered_column_dicts("ABS", pairs)
    return [
        {"key": key, "label": label}
        for key, label in ordered_column_pairs("ABS", list(pairs))
    ]


def _ordered_abs_pairs(pairs):
    from .column_layouts import ordered_column_pairs

    return ordered_column_pairs("ABS", list(pairs))


NAME_LABELS = {
    "PROJECTS": "Name of Project",
    "SCHEMES": "Name of Scheme / Source of Fund",
    "DISTRICTS": "Name of District",
}

COST_WIDTHS = {
    "sl_no": 10,
    "name": 36,
    "approved": 16,
    "total_cost": 16,
    "unit_cost": 16,
    "complete": 12,
    "progress": 12,
    "tender": 16,
    "land_issue": 12,
    "not_started": 16,
    "dropped": 12,
    "loa": 12,
    "other": 12,
    "other_remark": 28,
}


def bucket_key(status: str) -> str:
    code = (status or "").strip()
    for key, codes in BUCKET_CODES:
        if code in codes:
            return key
    return "other"


def status_display_rank(status: str) -> int:
    """Lower rank appears first in project grids and Excel downloads."""
    return STATUS_DISPLAY_RANK.get((status or "").strip(), STATUS_DISPLAY_OTHER_RANK)


def status_rank_annotation(field_name: str = "status"):
    """Django Case/When for ordering querysets by status_display_rank."""
    from django.db.models import Case, IntegerField, Value, When

    whens = [
        When(**{field_name: code}, then=Value(rank))
        for code, rank in STATUS_DISPLAY_RANK.items()
    ]
    return Case(
        *whens,
        default=Value(STATUS_DISPLAY_OTHER_RANK),
        output_field=IntegerField(),
    )


def status_label(code: str) -> str:
    if not code:
        return "Blank"
    return STATUS_LABELS.get(code, code.replace("_", " ").title())


def _aa_cr(row) -> Decimal | None:
    amount = getattr(row, "aa_amount", None)
    if amount is None:
        return None
    return Decimal(str(amount)) / Decimal("10000000")


def _money(value: Decimal | None):
    if value is None:
        return None
    quantized = value.quantize(Decimal("0.0001"))
    as_float = float(quantized)
    if as_float == int(as_float):
        return int(as_float)
    return as_float


def project_type_label(project) -> str:
    group = (project.project_group_name or "").strip()
    if group:
        return group
    if project.facility_type_id and project.facility_type:
        name = (project.facility_type.name_en or "").strip()
        if name:
            return name
    if project.major_project_class:
        return dict(R1_SHEETS).get(
            project.major_project_class, project.major_project_class
        )
    return UNASSIGNED


def scheme_label(project) -> str:
    if not project.scheme_id or not project.scheme:
        return UNASSIGNED
    code = project.scheme.code or ""
    return SCHEME_LABELS.get(code) or project.scheme.name_en or code or UNASSIGNED


def district_label(project) -> str:
    if project.district_id and project.district:
        return project.district.name_en
    return UNASSIGNED


def _type_sort_key(label: str, facts: list[dict]):
    classes = {fact["major_class"] for fact in facts if fact.get("major_class")}
    for code, index in MAJOR_CLASS_ORDER.items():
        if code in classes:
            return (0, index, label.lower())
    if label == UNASSIGNED:
        return (2, 0, label.lower())
    return (1, 0, label.lower())


def _empty_counts():
    return {key: 0 for key in BUCKET_KEYS}


def _roll_facts(facts: list[dict]) -> dict:
    counts = _empty_counts()
    other_labels = Counter()
    total_aa = Decimal("0")
    for fact in facts:
        key = fact["bucket"]
        counts[key] += 1
        if key == "other":
            other_labels[fact["status_label"]] += 1
        if fact["aa_cr"] is not None:
            total_aa += fact["aa_cr"]
    approved = len(facts)
    unit = (total_aa / approved) if approved else Decimal("0")
    remark = " · ".join(
        f"{label}: {count}" for label, count in other_labels.most_common()
    )
    return {
        "approved": approved,
        "total_cost": _money(total_aa),
        "unit_cost": _money(unit) if approved else "",
        **counts,
        "other_remark": remark,
    }


def _row(
    *,
    sheet_code: str,
    sheet_name: str,
    sl_no,
    name: str,
    rolled: dict,
    is_total: bool = False,
):
    return {
        "id": 0,
        "sheet_code": sheet_code,
        "sheet_name": sheet_name,
        "sl_no": sl_no,
        "name": name,
        "is_total": 1 if is_total else 0,
        **rolled,
    }


def _total_rolled(rows: list[dict]) -> dict:
    counts = _empty_counts()
    total_aa = Decimal("0")
    approved = 0
    for row in rows:
        if row.get("is_total"):
            continue
        approved += int(row.get("approved") or 0)
        cost = row.get("total_cost")
        if cost not in (None, ""):
            total_aa += Decimal(str(cost))
        for key in BUCKET_KEYS:
            counts[key] += int(row.get(key) or 0)
    unit = (total_aa / approved) if approved else Decimal("0")
    return {
        "approved": approved,
        "total_cost": _money(total_aa),
        "unit_cost": _money(unit) if approved else "",
        **counts,
        "other_remark": "",
    }


def _sheet_meta(code, name, rows, *, has_cost, kind):
    data = [row for row in rows if not row.get("is_total")]
    completed = sum(int(row.get("complete") or 0) for row in data)
    sanctioned = sum(int(row.get("approved") or 0) for row in data)
    return {
        "code": code,
        "name": name,
        "has_cost": has_cost,
        "kind": kind,
        "sanctioned": sanctioned,
        "completed": completed,
        "progress": max(sanctioned - completed, 0),
        "row_count": len(data),
    }


def _collect_facts(as_on_date=None, request=None):
    from .master_grid import master_report_qs

    facts = []
    for row in master_report_qs(
        request, as_on_date=as_on_date, rollups_only=True
    ):
        status = row.status or ""
        facts.append(
            {
                "type": project_type_label(row),
                "scheme": scheme_label(row),
                "district": district_label(row),
                "major_class": row.major_project_class or "",
                "bucket": bucket_key(status),
                "status_label": status_label(status),
                "aa_cr": _aa_cr(row),
            }
        )
    return facts


def _grouped_rows(
    groups: dict[str, list[dict]], sheet_code: str, sheet_name: str, sort_key
):
    rows = []
    labels = sorted(groups, key=lambda label: sort_key(label, groups[label]))
    for index, label in enumerate(labels, 1):
        rows.append(
            _row(
                sheet_code=sheet_code,
                sheet_name=sheet_name,
                sl_no=index,
                name=label,
                rolled=_roll_facts(groups[label]),
            )
        )
    rows.append(
        _row(
            sheet_code=sheet_code,
            sheet_name=sheet_name,
            sl_no=0,
            name="Total",
            rolled=_total_rolled(rows),
            is_total=True,
        )
    )
    return rows


def build_abstract_preview(as_on_date=None, request=None):
    facts = _collect_facts(as_on_date, request)
    by_type = defaultdict(list)
    by_scheme = defaultdict(list)
    by_district = defaultdict(list)
    by_district_type = defaultdict(lambda: defaultdict(list))
    for fact in facts:
        by_type[fact["type"]].append(fact)
        by_scheme[fact["scheme"]].append(fact)
        by_district[fact["district"]].append(fact)
        by_district_type[fact["district"]][fact["type"]].append(fact)

    project_rows = _grouped_rows(by_type, "PROJECTS", "Project Summary", _type_sort_key)
    scheme_rows = _grouped_rows(
        by_scheme,
        "SCHEMES",
        "Scheme / Source of Fund",
        lambda label, _items: (label == UNASSIGNED, label.lower()),
    )

    district_order = []
    seen = set()
    for name in District.objects.order_by("name_en").values_list("name_en", flat=True):
        district_order.append(name)
        seen.add(name)
    for name in sorted(by_district):
        if name not in seen:
            district_order.append(name)
            seen.add(name)
    if UNASSIGNED in by_district and UNASSIGNED not in seen:
        district_order.append(UNASSIGNED)

    district_rows = []
    sl_no = 0
    for name in district_order:
        items = by_district.get(name)
        if not items and name == UNASSIGNED:
            continue
        sl_no += 1
        district_rows.append(
            _row(
                sheet_code="DISTRICTS",
                sheet_name="District Summary",
                sl_no=sl_no,
                name=name,
                rolled=_roll_facts(items or []),
            )
        )
    if district_rows:
        district_rows.append(
            _row(
                sheet_code="DISTRICTS",
                sheet_name="District Summary",
                sl_no=0,
                name="Total",
                rolled=_total_rolled(district_rows),
                is_total=True,
            )
        )

    district_sheets = []
    district_detail_rows = []
    for name in district_order:
        items = by_district.get(name)
        if not items:
            continue
        code = f"D:{name}"
        title = f"Summary of {name}"
        rows = _grouped_rows(by_district_type[name], code, title, _type_sort_key)
        district_detail_rows.extend(rows)
        district_sheets.append(
            _sheet_meta(code, name, rows, has_cost=True, kind="district")
        )

    sheets = [
        _sheet_meta(
            "PROJECTS", "Project Summary", project_rows, has_cost=True, kind="projects"
        ),
        _sheet_meta(
            "SCHEMES",
            "Scheme / Source of Fund",
            scheme_rows,
            has_cost=True,
            kind="schemes",
        ),
        _sheet_meta(
            "DISTRICTS",
            "District Summary",
            district_rows,
            has_cost=False,
            kind="districts",
        ),
        *district_sheets,
    ]
    rows = project_rows + scheme_rows + district_rows + district_detail_rows
    data_rows = [row for row in rows if not row.get("is_total")]
    return {
        "code": ABS_CODE,
        "name": ABS_NAME,
        "how": ABS_HOW,
        "significance": ABS_SIGNIFICANCE,
        "legend": COLUMN_LEGEND,
        "status_map": STATUS_MAP,
        "grouping": GROUPING_RULE,
        "cost_rule": COST_RULE,
        "as_on_rule": AS_ON_RULE,
        "sheet_axis": "abstract",
        "columns": _ordered_abs_columns(COST_COLUMNS),
        "count_columns": _ordered_abs_columns(COUNT_COLUMNS),
        "sheets": sheets,
        "rows": rows,
        "total": len(data_rows),
    }


def _safe_sheet_name(name: str, used: set[str]) -> str:
    text = (name or "Sheet").translate(INVALID_SHEET).strip() or "Sheet"
    text = text[:31]
    base = text
    index = 2
    while text.lower() in used:
        suffix = f" {index}"
        text = (base[: 31 - len(suffix)] + suffix).strip()
        index += 1
    used.add(text.lower())
    return text


def _style_title(ws, last_col: str, value: str):
    ws.merge_cells(f"A1:{last_col}1")
    title = ws["A1"]
    title.value = value
    title.font = Font(bold=True, size=14, color="1F4E79")
    title.fill = TITLE_FILL
    title.alignment = Alignment(wrap_text=True, horizontal="left", vertical="center")
    for col in range(1, ws[last_col + "1"].column + 1):
        ws.cell(1, col).fill = TITLE_FILL
    ws.row_dimensions[1].height = 28


def _write_legend(ws):
    ws["A1"] = "Column Description & Calculation"
    ws["A1"].font = Font(bold=True, size=14, color="1F4E79")
    ws.merge_cells("A1:C1")
    headers = ("Column Name", "Description")
    for col, label in enumerate(headers, 1):
        cell = ws.cell(2, col, label)
        _header_style(cell)
    for index, item in enumerate(COLUMN_LEGEND, 3):
        ws.cell(index, 1, item["column"])
        ws.cell(index, 2, item["description"])
        _data_style(ws.cell(index, 1))
        _data_style(ws.cell(index, 2))
        ws.cell(index, 2).alignment = Alignment(
            wrap_text=True, horizontal="left", vertical="center"
        )
        ws.row_dimensions[index].height = 32

    start = 3 + len(COLUMN_LEGEND) + 1
    ws.cell(start, 1, "Status bucket").font = Font(bold=True)
    ws.cell(start, 2, "Counted from Status")
    _header_style(ws.cell(start, 1))
    _header_style(ws.cell(start, 2))
    for offset, item in enumerate(STATUS_MAP, 1):
        row = start + offset
        ws.cell(row, 1, item["bucket"])
        ws.cell(row, 2, item["statuses"])
        _data_style(ws.cell(row, 1))
        _data_style(ws.cell(row, 2))

    note_row = start + len(STATUS_MAP) + 2
    for text in (GROUPING_RULE, COST_RULE, AS_ON_RULE):
        ws.merge_cells(f"A{note_row}:B{note_row}")
        cell = ws.cell(note_row, 1, text)
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        ws.row_dimensions[note_row].height = 36
        note_row += 1
    ws.column_dimensions["A"].width = 36
    ws.column_dimensions["B"].width = 88
    ws.sheet_view.showGridLines = False


def _write_header(ws, columns, title, name_label, last_col):
    _style_title(ws, last_col, title)
    cost_keys = {key for key, _label in columns}
    has_cost = "total_cost" in cost_keys
    bucket_start = 6 if has_cost else 4
    bucket_end = len(columns) - 1
    for col, (key, label) in enumerate(columns, 1):
        if key == "other_remark" or key not in BUCKET_KEYS:
            display = name_label if key == "name" else label
            ws.merge_cells(start_row=2, start_column=col, end_row=3, end_column=col)
            cell = ws.cell(2, col, display)
            _header_style(cell)
            ws.cell(3, col).fill = HEADER_FILL
            ws.cell(3, col).border = THIN
            continue
    if bucket_end >= bucket_start:
        ws.merge_cells(
            start_row=2,
            start_column=bucket_start,
            end_row=2,
            end_column=bucket_end,
        )
        top = ws.cell(2, bucket_start, "Nos of Project")
        _header_style(top)
        for col in range(bucket_start, bucket_end + 1):
            ws.cell(2, col).fill = HEADER_FILL
            ws.cell(2, col).border = THIN
            key, label = columns[col - 1]
            cell = ws.cell(3, col, label)
            _header_style(cell)
    ws.row_dimensions[2].height = 22
    ws.row_dimensions[3].height = 28
    for col, (key, _label) in enumerate(columns, 1):
        ws.column_dimensions[get_column_letter(col)].width = COST_WIDTHS.get(key, 14)


def _write_rows(ws, columns, rows):
    for index, row in enumerate(rows):
        excel_row = 4 + index
        bold = bool(row.get("is_total"))
        for col, (key, _label) in enumerate(columns, 1):
            value = row.get(key, "")
            if key == "sl_no" and row.get("is_total"):
                value = ""
            if value is None:
                value = ""
            cell = ws.cell(excel_row, col, value)
            _data_style(cell)
            if key in {"name", "other_remark"}:
                cell.alignment = Alignment(
                    wrap_text=True, horizontal="left", vertical="center"
                )
            if bold:
                cell.font = Font(bold=True, size=9)
        ws.row_dimensions[excel_row].height = 22
    last_col = get_column_letter(len(columns))
    ws.freeze_panes = "A4"
    ws.auto_filter.ref = f"A3:{last_col}{max(3, 3 + len(rows))}"
    ws.sheet_view.showGridLines = False
    ws.print_title_rows = "1:3"


def _write_summary_sheet(wb, used, sheet_name, title, columns, name_label, rows):
    ws = wb.create_sheet(_safe_sheet_name(sheet_name, used))
    last_col = get_column_letter(len(columns))
    _write_header(ws, columns, title, name_label, last_col)
    _write_rows(ws, columns, rows)
    return ws


def _date_suffix(as_on_date):
    if not as_on_date:
        return ""
    return f"  ·  as on {as_on_date.strftime('%d/%m/%Y')}"


def _sheet_rows(pack, code):
    return [row for row in pack.get("rows") or [] if row.get("sheet_code") == code]


def _write_overview_sheets(wb, used, pack, suffix, sheet_code=None):
    wanted = {sheet_code} if sheet_code else None
    specs = [
        (
            "PROJECTS",
            "Project Summary",
            f"Summary of Different Projects{suffix}",
            COST_COLUMNS,
            NAME_LABELS["PROJECTS"],
        ),
        (
            "SCHEMES",
            "Scheme Summary",
            f"Summary of Different Scheme / Source of Fund{suffix}",
            COST_COLUMNS,
            NAME_LABELS["SCHEMES"],
        ),
        (
            "DISTRICTS",
            "District Summary",
            f"Summary of all Districts{suffix}",
            COUNT_COLUMNS,
            NAME_LABELS["DISTRICTS"],
        ),
    ]
    for code, sheet_name, title, columns, name_label in specs:
        if wanted and code not in wanted:
            continue
        _write_summary_sheet(
            wb,
            used,
            sheet_name,
            title,
            _ordered_abs_pairs(columns),
            name_label,
            _sheet_rows(pack, code),
        )
    for meta in pack.get("sheets") or []:
        if meta.get("kind") != "district":
            continue
        if wanted and meta.get("code") not in wanted:
            continue
        _write_summary_sheet(
            wb,
            used,
            meta["name"],
            f"Summary of {meta['name']}{suffix}",
            _ordered_abs_pairs(COST_COLUMNS),
            NAME_LABELS["PROJECTS"],
            _sheet_rows(pack, meta["code"]),
        )


def build_abstract_workbook(pack, as_on_date=None, sheet_code=None):
    sheet_code = (sheet_code or "").strip() or None
    if sheet_code:
        known = {item.get("code") for item in pack.get("sheets") or []}
        if sheet_code not in known:
            raise ValueError("Unknown Abstract Summary sheet.")
    wb = Workbook()
    wb.remove(wb.active)
    used = set()
    if not sheet_code:
        legend = wb.create_sheet(_safe_sheet_name("Column Description", used))
        _write_legend(legend)
    _write_overview_sheets(wb, used, pack, _date_suffix(as_on_date), sheet_code)
    return wb


def _xlsx_download(wb, filename):
    buffer = BytesIO()
    wb.save(buffer)
    response = HttpResponse(
        buffer.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def _name_filter_values(filters):
    if not isinstance(filters, dict):
        return None
    raw = str(filters.get("name") or "").strip()
    if not raw:
        return None
    return {item for item in raw.split("||") if item}


def _filter_abstract_pack(pack, filters):
    allowed = _name_filter_values(filters)
    if not allowed:
        return pack
    rows = []
    for row in pack.get("rows") or []:
        if row.get("is_total") or (row.get("name") or "") == "Total":
            continue
        value = str(row.get("name") or "").strip()
        encoded = "__blank__" if value == "" else value
        if encoded in allowed:
            rows.append(row)
    return {**pack, "rows": rows}


def export_abstract_preview(as_on_date=None, sheet_code=None, request=None, filters=None):
    pack = _filter_abstract_pack(build_abstract_preview(as_on_date, request), filters)
    wb = build_abstract_workbook(pack, as_on_date, sheet_code)
    meta = next(
        (
            item
            for item in pack.get("sheets") or []
            if item.get("code") == (sheet_code or "").strip()
        ),
        None,
    )
    label = (
        f"Abstract Summary - {meta['name']}"
        if meta
        else "Abstract Summary"
    )
    return _xlsx_download(wb, excel_filename(label, as_on_date))


def generate_abstract(as_on_date, user=None):
    pack = build_abstract_preview(as_on_date)
    wb = build_abstract_workbook(pack, as_on_date)
    return _save_run(ABS_CODE, as_on_date, user, wb, pack["total"])
