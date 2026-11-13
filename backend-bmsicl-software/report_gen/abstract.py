from __future__ import annotations

from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from io import BytesIO

from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from .generators import (HEADER_FILL, R1_SHEETS, THIN, TITLE_FILL, _data_style,
                         _header_style, _save_run, excel_filename)
from .models import District, ProjectStatus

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
        "description": "Count of projects whose Status is Completed.",
    },
    {
        "column": "In-Progress",
        "description": "Count of projects whose Status is In-Progress.",
    },
    {
        "column": "In-Tender",
        "description": "Count of projects whose Status is In-Tender.",
    },
    {
        "column": "Land Issue",
        "description": "Count of projects whose Status is Land Issue.",
    },
    {
        "column": "Work Not Started",
        "description": "Count of projects whose Status is Work Not Started.",
    },
    {
        "column": "Dropped",
        "description": "Count of projects whose Status is Dropped.",
    },
    {
        "column": "LoA/Agreement",
        "description": "Count of projects whose Status is LoA/Agreement.",
    },
    {
        "column": "Others",
        "description": "Count of projects whose Status is Others or blank.",
    },
]

STATUS_MAP = [
    {"bucket": "Completed", "key": "complete", "statuses": "Completed"},
    {"bucket": "In-Progress", "key": "progress", "statuses": "In-Progress"},
    {"bucket": "In-Tender", "key": "tender", "statuses": "In-Tender"},
    {"bucket": "Land Issue", "key": "land_issue", "statuses": "Land Issue"},
    {"bucket": "Work Not Started", "key": "not_started", "statuses": "Work Not Started"},
    {"bucket": "Dropped", "key": "dropped", "statuses": "Dropped"},
    {"bucket": "LoA/Agreement", "key": "loa", "statuses": "LoA/Agreement"},
    {"bucket": "Others", "key": "other", "statuses": "Others, or Status left blank"},
]

BUCKET_CODES = (
    ("complete", {"COMPLETED"}),
    ("progress", {"IN_PROGRESS"}),
    ("tender", {"IN_TENDER"}),
    ("land_issue", {"LAND_ISSUE"}),
    ("not_started", {"NOT_STARTED"}),
    ("dropped", {"DROPPED"}),
    ("loa", {"LOA_ISSUED"}),
)

BUCKET_KEYS = tuple(key for key, _codes in BUCKET_CODES) + ("other",)

# Grid / report row order (client sequence). In Progress is further sorted by
# A.A. Amount, highest first; see status_priority_row_key.
STATUS_DISPLAY_RANK = {
    "IN_PROGRESS": 0,
    "NOT_STARTED": 1,
    "LAND_ISSUE": 2,
    "DROPPED": 3,
    "OTHERS": 4,
    "LOA_ISSUED": 5,
    "COMPLETED": 6,
    "IN_TENDER": 7,
}
STATUS_DISPLAY_OTHER_RANK = 4  # blank / unknown status sits with "Others"
STATUS_PRIORITY_SORT_KEY = "status_priority"

STATUS_LABELS = dict(ProjectStatus.choices)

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
    "Source of Fund. District rows use District Name. Facility Type > Scheme and "
    "Scheme > Facility Type sheets keep both Project and Scheme columns: leaf "
    "rows are each pair; subtotals roll up the first level and list the second "
    "level values in the other column. Without leaf hides the pair rows."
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
    "are left out. Rows are grouped by project type, scheme, district, or "
    "project type crossed with scheme. Status buckets follow Project master "
    "Status. Costs are summed from the latest Administrative Approval amount "
    "— nothing is stored."
)
ABS_SIGNIFICANCE = (
    "Single-page leadership abstract: how many works are sanctioned, what "
    "they cost, and how many sit in Complete / Progress / Tender / Land / "
    "Not started / Dropped / LoA / Other."
)

ABS_DEFINITION = {
    "code": ABS_CODE,
    "name": ABS_NAME,
    "source": "Project master, rolled up by type, scheme, type×scheme, and district",
    "how": ABS_HOW,
    "significance": ABS_SIGNIFICANCE,
}

METRIC_COLUMNS = [
    ("approved", "Nos of Project Approved"),
    ("total_cost", "Total Cost (Approx)"),
    ("unit_cost", "Unit Cost (In Cr)"),
    ("complete", "Completed"),
    ("progress", "In-Progress"),
    ("tender", "In-Tender"),
    ("land_issue", "Land Issue"),
    ("not_started", "Work Not Started"),
    ("dropped", "Dropped"),
    ("loa", "LoA/Agreement"),
    ("other", "Others"),
    ("other_remark", "Others' Remark"),
]

COST_COLUMNS = [
    ("sl_no", "Sr. No."),
    ("name", "Name"),
    *METRIC_COLUMNS,
]

NESTED_COST_COLUMNS = [
    ("sl_no", "Sr. No."),
    ("project", "Project"),
    ("scheme", "Scheme / Source of Fund"),
    *METRIC_COLUMNS,
]

COUNT_COLUMNS = [
    ("sl_no", "Sr. No."),
    ("name", "Name of District"),
    ("approved", "Nos of Project Approved"),
    ("complete", "Completed"),
    ("progress", "In-Progress"),
    ("tender", "In-Tender"),
    ("land_issue", "Land Issue"),
    ("not_started", "Work Not Started"),
    ("dropped", "Dropped"),
    ("loa", "LoA/Agreement"),
    ("other", "Others"),
    ("other_remark", "Others' Remark"),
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

NESTED_SHEET_CODES = {"TYPE_SCHEME", "SCHEME_TYPE"}

COST_WIDTHS = {
    "sl_no": 10,
    "name": 36,
    "project": 28,
    "scheme": 28,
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

LABEL_KEYS = frozenset({"name", "project", "scheme", "other_remark"})


def bucket_key(status: str) -> str:
    code = (status or "").strip()
    for key, codes in BUCKET_CODES:
        if code in codes:
            return key
    return "other"


def status_display_rank(status: str) -> int:
    """Lower rank appears first in project grids and Excel downloads."""
    return STATUS_DISPLAY_RANK.get((status or "").strip(), STATUS_DISPLAY_OTHER_RANK)


def _row_aa_amount(row: dict) -> Decimal | None:
    raw = str(row.get("aa_amount") or "").strip().replace(",", "")
    if not raw:
        return None
    try:
        return Decimal(raw)
    except InvalidOperation:
        return None


def status_priority_row_key(row: dict) -> tuple:
    """Sort key for the default "Status priority" order of project rows.
    In Progress: highest A.A. Amount first, blank amounts last. Ties and
    every other status: district, then project name."""
    status = (row.get("status") or "").strip()
    amount = _row_aa_amount(row) if status == "IN_PROGRESS" else None
    return (
        status_display_rank(status),
        amount is None,
        -(amount or 0),
        str(row.get("district") or "").lower(),
        str(row.get("project_name") or "").lower(),
        row.get("id") or 0,
    )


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


def order_by_status_priority(qs):
    """Queryset form of status_priority_row_key. Needs the aa_amount
    annotation from master_grid._annotate_latest_subset."""
    from django.db.models import Case, F, When
    from django.db.models.functions import Lower

    return qs.annotate(
        _status_display_rank=status_rank_annotation("status"),
        _in_progress_aa=Case(When(status="IN_PROGRESS", then=F("aa_amount"))),
    ).order_by(
        "_status_display_rank",
        F("_in_progress_aa").desc(nulls_last=True),
        "district__name_en",
        Lower("project_name"),
        "pk",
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
        "is_subtotal": 0,
        "is_leaf": 0,
        **rolled,
    }


def _nested_row(
    *,
    sheet_code: str,
    sheet_name: str,
    sl_no,
    project: str,
    scheme: str,
    rolled: dict,
    is_total: bool = False,
    is_subtotal: bool = False,
    is_leaf: bool = False,
):
    return {
        "id": 0,
        "sheet_code": sheet_code,
        "sheet_name": sheet_name,
        "sl_no": sl_no,
        "project": project,
        "scheme": scheme,
        "is_total": 1 if is_total else 0,
        "is_subtotal": 1 if is_subtotal else 0,
        "is_leaf": 1 if is_leaf else 0,
        **rolled,
    }


def _total_rolled(rows: list[dict]) -> dict:
    counts = _empty_counts()
    total_aa = Decimal("0")
    approved = 0
    for row in rows:
        if row.get("is_total") or row.get("is_subtotal"):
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
    data = [
        row
        for row in rows
        if not row.get("is_total") and not row.get("is_subtotal")
    ]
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


def _scheme_sort_key(label: str, _items=None):
    return (label == UNASSIGNED, label.lower())


def _nested_grouped_rows(
    nested: dict[str, dict[str, list]],
    sheet_code: str,
    sheet_name: str,
    *,
    primary_field: str,
    secondary_field: str,
    primary_sort_key,
    secondary_sort_key,
):
    rows = []
    primary_labels = sorted(
        nested,
        key=lambda label: primary_sort_key(
            label, [fact for group in nested[label].values() for fact in group]
        ),
    )
    for primary in primary_labels:
        secondary_map = nested[primary]
        secondary_labels = sorted(
            secondary_map,
            key=lambda label: secondary_sort_key(label, secondary_map[label]),
        )
        group_facts = []
        for secondary in secondary_labels:
            facts = secondary_map[secondary]
            group_facts.extend(facts)
            values = {
                primary_field: primary,
                secondary_field: secondary,
            }
            rows.append(
                _nested_row(
                    sheet_code=sheet_code,
                    sheet_name=sheet_name,
                    sl_no=0,
                    project=values.get("project", ""),
                    scheme=values.get("scheme", ""),
                    rolled=_roll_facts(facts),
                    is_leaf=True,
                )
            )
        # Subtotal only when the first-level group has more than one leaf row.
        if len(secondary_labels) > 1:
            subtotal_values = {
                primary_field: primary,
                secondary_field: " / ".join(secondary_labels),
            }
            rows.append(
                _nested_row(
                    sheet_code=sheet_code,
                    sheet_name=sheet_name,
                    sl_no=0,
                    project=subtotal_values.get("project", ""),
                    scheme=subtotal_values.get("scheme", ""),
                    rolled=_roll_facts(group_facts),
                    is_subtotal=True,
                )
            )
    total_values = {primary_field: "Total", secondary_field: ""}
    rows.append(
        _nested_row(
            sheet_code=sheet_code,
            sheet_name=sheet_name,
            sl_no=0,
            project=total_values.get("project", ""),
            scheme=total_values.get("scheme", ""),
            rolled=_total_rolled(rows),
            is_total=True,
        )
    )
    index = 0
    for row in rows:
        if row.get("is_total"):
            row["sl_no"] = 0
            continue
        index += 1
        row["sl_no"] = index
    return rows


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
    by_type_scheme = defaultdict(lambda: defaultdict(list))
    by_scheme_type = defaultdict(lambda: defaultdict(list))
    for fact in facts:
        by_type[fact["type"]].append(fact)
        by_scheme[fact["scheme"]].append(fact)
        by_district[fact["district"]].append(fact)
        by_district_type[fact["district"]][fact["type"]].append(fact)
        by_type_scheme[fact["type"]][fact["scheme"]].append(fact)
        by_scheme_type[fact["scheme"]][fact["type"]].append(fact)

    project_rows = _grouped_rows(by_type, "PROJECTS", "Project Summary", _type_sort_key)
    scheme_rows = _grouped_rows(
        by_scheme,
        "SCHEMES",
        "Scheme / Source of Fund",
        _scheme_sort_key,
    )
    type_scheme_rows = _nested_grouped_rows(
        by_type_scheme,
        "TYPE_SCHEME",
        "Facility Type > Scheme",
        primary_field="project",
        secondary_field="scheme",
        primary_sort_key=_type_sort_key,
        secondary_sort_key=_scheme_sort_key,
    )
    scheme_type_rows = _nested_grouped_rows(
        by_scheme_type,
        "SCHEME_TYPE",
        "Scheme > Facility Type",
        primary_field="scheme",
        secondary_field="project",
        primary_sort_key=_scheme_sort_key,
        secondary_sort_key=_type_sort_key,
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
            "TYPE_SCHEME",
            "Facility Type > Scheme",
            type_scheme_rows,
            has_cost=True,
            kind="type_scheme",
        ),
        _sheet_meta(
            "SCHEME_TYPE",
            "Scheme > Facility Type",
            scheme_type_rows,
            has_cost=True,
            kind="scheme_type",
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
    rows = (
        project_rows
        + scheme_rows
        + type_scheme_rows
        + scheme_type_rows
        + district_rows
        + district_detail_rows
    )
    data_rows = [
        row
        for row in rows
        if not row.get("is_total") and not row.get("is_subtotal")
    ]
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
        "nested_columns": _ordered_abs_columns(NESTED_COST_COLUMNS),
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
    bucket_indexes = [
        index for index, (key, _label) in enumerate(columns, 1) if key in BUCKET_KEYS
    ]
    bucket_start = bucket_indexes[0] if bucket_indexes else 0
    bucket_end = bucket_indexes[-1] if bucket_indexes else -1
    for col, (key, label) in enumerate(columns, 1):
        if key == "other_remark" or key not in BUCKET_KEYS:
            display = name_label if key == "name" and name_label else label
            ws.merge_cells(start_row=2, start_column=col, end_row=3, end_column=col)
            cell = ws.cell(2, col, display)
            _header_style(cell)
            ws.cell(3, col).fill = HEADER_FILL
            ws.cell(3, col).border = THIN
            continue
    if bucket_end >= bucket_start > 0:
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
        bold = bool(row.get("is_total") or row.get("is_subtotal"))
        for col, (key, _label) in enumerate(columns, 1):
            value = row.get(key, "")
            if key == "sl_no" and row.get("is_total"):
                value = ""
            if value is None:
                value = ""
            cell = ws.cell(excel_row, col, value)
            _data_style(cell)
            if key in LABEL_KEYS:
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


def _nested_group_sheet_columns(primary_field):
    """Drop the primary label column — the Excel sheet name already shows it."""
    return [
        (key, label)
        for key, label in _ordered_abs_pairs(NESTED_COST_COLUMNS)
        if key != primary_field
    ]


def _nested_group_sheet_rows(rows, sheet_code, primary_field, primary):
    """Build one Excel sheet's rows for a single first-level group."""
    secondary_field = "scheme" if primary_field == "project" else "project"
    leaves = [
        row
        for row in rows
        if row.get("is_leaf") and (row.get(primary_field) or "").strip() == primary
    ]
    data = leaves
    if not data:
        # Without-leaf packs may only keep the multi-leaf group subtotal.
        data = [
            row
            for row in rows
            if row.get("is_subtotal")
            and (row.get(primary_field) or "").strip() == primary
        ]
    if not data:
        return []
    out = []
    for index, row in enumerate(data, 1):
        item = dict(row)
        item["sl_no"] = index
        item["is_subtotal"] = 0
        item["is_leaf"] = 1
        out.append(item)
    # Total sits in the remaining secondary column (primary column is omitted).
    total_values = {primary_field: "", secondary_field: "Total"}
    out.append(
        _nested_row(
            sheet_code=sheet_code,
            sheet_name=primary,
            sl_no=0,
            project=total_values.get("project", ""),
            scheme=total_values.get("scheme", ""),
            rolled=_total_rolled(out),
            is_total=True,
        )
    )
    return out


def _write_nested_primary_sheets(wb, used, pack, sheet_code, primary_field, suffix):
    rows = _sheet_rows(pack, sheet_code)
    if not rows:
        return
    primaries = []
    seen = set()
    for row in rows:
        if row.get("is_total"):
            continue
        label = (row.get(primary_field) or "").strip()
        if not label or label == "Total" or label in seen:
            continue
        seen.add(label)
        primaries.append(label)
    columns = _nested_group_sheet_columns(primary_field)
    title_prefix = (
        "Facility Type" if sheet_code == "TYPE_SCHEME" else "Scheme / Source of Fund"
    )
    for primary in primaries:
        group_rows = _nested_group_sheet_rows(
            rows, sheet_code, primary_field, primary
        )
        if not group_rows:
            continue
        _write_summary_sheet(
            wb,
            used,
            primary,
            f"{title_prefix}: {primary}{suffix}",
            columns,
            "",
            group_rows,
        )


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
            "TYPE_SCHEME",
            "Facility Type Scheme",
            f"Summary of Facility Type > Scheme{suffix}",
            NESTED_COST_COLUMNS,
            "",
        ),
        (
            "SCHEME_TYPE",
            "Scheme Facility Type",
            f"Summary of Scheme > Facility Type{suffix}",
            NESTED_COST_COLUMNS,
            "",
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
        if code == "TYPE_SCHEME":
            _write_nested_primary_sheets(
                wb, used, pack, "TYPE_SCHEME", "project", suffix
            )
        elif code == "SCHEME_TYPE":
            _write_nested_primary_sheets(
                wb, used, pack, "SCHEME_TYPE", "scheme", suffix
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


def _multi_filter_values(filters, key):
    if not isinstance(filters, dict):
        return None
    raw = str(filters.get(key) or "").strip()
    if not raw:
        return None
    return {item for item in raw.split("||") if item}


def _name_filter_values(filters):
    return _multi_filter_values(filters, "name")


def _row_matches_multi(row, key, allowed):
    if not allowed:
        return True
    value = str(row.get(key) or "").strip()
    encoded = "__blank__" if value == "" else value
    return encoded in allowed


def _apply_include_leaf(pack, include_leaf=True):
    if include_leaf:
        return pack
    kept = [
        row
        for row in pack.get("rows") or []
        if not (
            row.get("is_subtotal")
            and row.get("sheet_code") in NESTED_SHEET_CODES
        )
    ]
    return {**pack, "rows": kept}


def _filter_abstract_pack(pack, filters):
    name_allowed = _multi_filter_values(filters, "name")
    project_allowed = _multi_filter_values(filters, "project")
    scheme_allowed = _multi_filter_values(filters, "scheme")
    if not name_allowed and not project_allowed and not scheme_allowed:
        return pack
    rows = []
    for row in pack.get("rows") or []:
        if (
            row.get("is_total")
            or row.get("is_subtotal")
            or (row.get("name") or "") == "Total"
            or (row.get("project") or "") == "Total"
            or (row.get("scheme") or "") == "Total"
        ):
            continue
        if name_allowed and not _row_matches_multi(row, "name", name_allowed):
            continue
        if project_allowed and not _row_matches_multi(row, "project", project_allowed):
            continue
        if scheme_allowed and not _row_matches_multi(row, "scheme", scheme_allowed):
            continue
        rows.append(row)
    return {**pack, "rows": rows}


def export_abstract_preview(
    as_on_date=None,
    sheet_code=None,
    request=None,
    filters=None,
    include_leaf=True,
):
    pack = build_abstract_preview(as_on_date, request)
    if (sheet_code or "").strip() in NESTED_SHEET_CODES or not sheet_code:
        pack = _apply_include_leaf(pack, include_leaf)
    pack = _filter_abstract_pack(pack, filters)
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
