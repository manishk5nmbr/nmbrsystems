from __future__ import annotations

import re
from datetime import date, datetime
from io import BytesIO
from types import SimpleNamespace

from django.core.files.base import ContentFile
from django.db.models import Q
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .models import ProgressSnapshot, Project, ProjectProgression, ReportRun

R1_SHEETS = [
    ("GMCH_GOI", "Medical College.(GOI)"),
    ("GMCH_GOB", "Medical College.(GOB)"),
    ("MODEL_HOSPITAL", "Model Hospital"),
    ("MCH", "MCH"),
    ("SDH", "SDH"),
    ("OTHER_MAJOR", "Other Major Projects"),
    ("AYUSH_COLLEGE", "Ayurvedic College"),
    ("SADAR_HOSPITAL", "Sadar Hospital"),
]

R1_COLUMNS = [
    ("sl_no", "Sl. No."),
    ("district", "District Name"),
    ("project_name", "Name of Project"),
    ("location", "Location"),
    ("aa_amount", "Amount of A.A (Rs. in Cr)"),
    ("agency", "Agency Name"),
    ("agreement_amount", "Agreement Amount (Cr.)"),
    ("agreement_date", "Agreement Date"),
    ("start_date", "Date of Start"),
    ("completion_date", "Date of Completion"),
    ("physical_pct", "Physical (%) Progress"),
    ("current_status", "Current Status"),
    ("financial_expenses", "Financial Expenses (Rs. in Cr)"),
    ("status", "Status"),
    ("remarks", "Remarks"),
]

UI_DATE_COLUMNS = [
    ("created_date", "Created"),
    ("updated_date", "Updated"),
]

COMPLETED_STATUSES = {"COMPLETED", "HANDED_OVER"}

R1_HOW = (
    "Projects classified as major are pulled out "
    "and regrouped onto eight class sheets (Medical College GOI/GOB, Model Hospital, MCH, "
    "SDH, Other Major, Ayurvedic College, Sadar Hospital). Each source field stays on its "
    "own column (project, location, AA, agency, agreement amount, agreement date, start, "
    "completion, physical %, current status). Progress % / amount spent / status / remarks "
    "come from the latest Project Progression on or before the selected as-on date, over "
    "Project metadata."
)

R1_SIGNIFICANCE = (
    "This is the major-projects pack used in review meetings for large health infrastructure. "
    "Each sheet opens with Total Sanctioned / Completed / Progress so leadership can see "
    "the class at a glance before reading the row-level status."
)


CENTER_WRAP = Alignment(wrap_text=True, horizontal="center", vertical="center")
HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
TITLE_FILL = PatternFill("solid", fgColor="D6E3F0")
THIN = Border(
    left=Side(style="thin", color="D0D5DD"),
    right=Side(style="thin", color="D0D5DD"),
    top=Side(style="thin", color="D0D5DD"),
    bottom=Side(style="thin", color="D0D5DD"),
)
R1_COL_WIDTHS = {
    "sl_no": 8,
    "district": 16,
    "project_name": 38,
    "location": 22,
    "aa_amount": 14,
    "agency": 24,
    "agreement_amount": 16,
    "agreement_date": 16,
    "start_date": 16,
    "completion_date": 16,
    "physical_pct": 14,
    "current_status": 28,
    "financial_expenses": 16,
    "status": 14,
    "remarks": 28,
}


def _header_style(cell):
    cell.font = Font(bold=True, color="FFFFFF", size=10)
    cell.fill = HEADER_FILL
    cell.alignment = CENTER_WRAP
    cell.border = THIN


def _data_style(cell):
    cell.alignment = CENTER_WRAP
    cell.border = THIN
    cell.font = Font(size=9)


def _progress_view(obj):
    if obj is None:
        return None
    if isinstance(obj, ProjectProgression):
        return SimpleNamespace(
            physical_pct=obj.physical_pct,
            financial_pct=obj.financial_pct,
            current_status_text=obj.status_text or "",
            remarks_text=obj.comments or "",
            status=obj.status or "",
            amount_spent_rupees=obj.amount_spent_rupees,
            amount_spent_raw=obj.amount_spent_raw or "",
        )
    return SimpleNamespace(
        physical_pct=obj.physical_pct,
        financial_pct=obj.financial_pct,
        current_status_text=obj.current_status_text or "",
        remarks_text=obj.remarks_text or "",
        status=obj.status or "",
        amount_spent_rupees=None,
        amount_spent_raw="",
    )


def _latest_progress_map(as_on_date=None):
    views = {}
    prog_qs = ProjectProgression.objects.all()
    if as_on_date:
        prog_qs = prog_qs.filter(report_date__lte=as_on_date)
    for row in prog_qs.order_by("project_id", "-report_date", "-id"):
        views.setdefault(row.project_id, _progress_view(row))
    snap_qs = ProgressSnapshot.objects.all()
    if as_on_date:
        snap_qs = snap_qs.filter(as_on_date__lte=as_on_date)
    for snap in snap_qs.order_by("project_id", "-as_on_date", "-id"):
        views.setdefault(snap.project_id, _progress_view(snap))
    return views


def _row_status(project: Project, progress: dict):
    view = progress.get(project.id)
    if view and view.status:
        return view.status
    return project.status


def _spent_display(view):
    if not view:
        return ""
    if view.amount_spent_rupees is not None:
        return round(float(view.amount_spent_rupees) / 10_000_000, 4)
    return view.amount_spent_raw or ""


def _pct_display(value):
    if value is None:
        return ""
    number = float(value)
    if number == int(number):
        return f"{int(number)}%"
    return f"{number}%"


def _aa_cr(project: Project):
    if project.aa_amount_rupees is None:
        return project.aa_amount_raw
    return round(float(project.aa_amount_rupees) / 10_000_000, 4)


def _status_text_from_code(code):
    if not code:
        return ""
    return code.replace("_", " ").title()


def _status_text(project: Project):
    return _status_text_from_code(project.status)


def _ui_dt(value):
    if not value:
        return ""
    if timezone.is_naive(value):
        value = timezone.make_aware(value)
    return timezone.localtime(value).strftime("%Y-%m-%d %H:%M")


def _preview_columns(base):
    return [{"key": key, "label": label} for key, label in [*base, *UI_DATE_COLUMNS]]


def _excel_columns(base):
    return [(key, label) for key, label in base if key != "sl_no"]


def _ui_dates(project: Project):
    return {
        "created_date": _ui_dt(project.created_date),
        "updated_date": _ui_dt(project.updated_date),
    }


def _r1_row(
    project: Project, sl_no: int, progress: dict, sheet_code: str, sheet_name: str
):
    contract = next((c for c in project.contracts.all() if c.is_active), None)
    view = progress.get(project.id)
    aa = _aa_cr(project)
    return {
        "id": project.id,
        "sheet_code": sheet_code,
        "sheet_name": sheet_name,
        "sl_no": sl_no,
        "district": project.district.name_en if project.district else "",
        "project_name": project.project_name,
        "location": project.location_text or "",
        "aa_amount": "" if aa is None else aa,
        "agency": contract.agency.name if contract and contract.agency else "",
        "agreement_amount": contract.agreement_amount_raw if contract else "",
        "agreement_date": contract.agreement_date_raw if contract else "",
        "start_date": contract.start_date_raw if contract else "",
        "completion_date": contract.scheduled_completion_raw if contract else "",
        "physical_pct": _pct_display(view.physical_pct) if view else "",
        "current_status": view.current_status_text if view else "",
        "financial_expenses": _spent_display(view),
        "status": _status_text_from_code(_row_status(project, progress)),
        "remarks": view.remarks_text if view else "",
        **_ui_dates(project),
    }


def _r1_class_projects(class_code):
    return list(
        Project.objects.filter(major_project_class=class_code)
        .select_related("district", "scheme")
        .prefetch_related("contracts")
        .order_by("district__name_en", "id")
    )


def build_r1_preview(as_on_date=None):
    progress = _latest_progress_map(as_on_date)
    sheets = []
    rows = []
    for class_code, sheet_name in R1_SHEETS:
        projects = _r1_class_projects(class_code)
        completed = sum(
            1 for p in projects if _row_status(p, progress) in COMPLETED_STATUSES
        )
        sheet_rows = [
            _r1_row(project, i, progress, class_code, sheet_name)
            for i, project in enumerate(projects, 1)
        ]
        rows.extend(sheet_rows)
        sheets.append(
            {
                "code": class_code,
                "name": sheet_name,
                "sanctioned": len(projects),
                "completed": completed,
                "progress": len(projects) - completed,
            }
        )
    return {
        "code": "R1",
        "name": "Major projects",
        "how": R1_HOW,
        "significance": R1_SIGNIFICANCE,
        "columns": _preview_columns(R1_COLUMNS),
        "sheets": sheets,
        "rows": rows,
        "total": len(rows),
        "sheet_axis": "class",
    }


def generate_r1(as_on_date, user=None) -> ReportRun:
    pack = build_r1_preview(as_on_date)
    excel_cols = _excel_columns(R1_COLUMNS)
    wb = Workbook()
    wb.remove(wb.active)
    by_sheet = {}
    for row in pack["rows"]:
        by_sheet.setdefault(row["sheet_code"], []).append(row)
    last_col = get_column_letter(len(excel_cols))
    for class_code, sheet_name in R1_SHEETS:
        ws = wb.create_sheet(sheet_name[:31])
        meta = next(s for s in pack["sheets"] if s["code"] == class_code)
        ws.merge_cells(f"A1:{last_col}1")
        title = ws["A1"]
        title.value = (
            f"{sheet_name}    ·    Sanctioned {meta['sanctioned']}    ·    "
            f"Completed {meta['completed']}    ·    In progress {meta['progress']}"
        )
        title.font = Font(bold=True, size=12, color="1F4E79")
        title.fill = TITLE_FILL
        title.alignment = CENTER_WRAP
        for col in range(1, len(excel_cols) + 1):
            cell = ws.cell(1, col)
            cell.fill = TITLE_FILL
            cell.alignment = CENTER_WRAP
        ws.row_dimensions[1].height = 24
        for col, (key, label) in enumerate(excel_cols, 1):
            cell = ws.cell(2, col, label)
            _header_style(cell)
            ws.column_dimensions[get_column_letter(col)].width = R1_COL_WIDTHS.get(
                key, 18
            )
        ws.row_dimensions[2].height = 30
        for i, row in enumerate(by_sheet.get(class_code, []), 1):
            excel_row = 2 + i
            for col, (key, _label) in enumerate(excel_cols, 1):
                cell = ws.cell(excel_row, col, row.get(key, ""))
                _data_style(cell)
            ws.row_dimensions[excel_row].height = 36
        ws.freeze_panes = "A3"
        ws.auto_filter.ref = (
            f"A2:{last_col}{max(2, 2 + len(by_sheet.get(class_code, [])))}"
        )
        ws.sheet_view.showGridLines = False
        ws.print_title_rows = "1:2"
    return _save_run("R1", as_on_date, user, wb, pack["total"])


SCHEME_COLUMNS = [
    ("sl_no", "Sl. No."),
    ("project_name", "Name of Project"),
    ("village", "Village"),
    ("block", "Block"),
    ("district", "District"),
    ("scheme", "Name of Scheme"),
    ("aa_amount", "A/A Amount"),
    ("dpr_amount", "DPR Amount"),
    ("agreement_amount", "Agreement amount"),
    ("physical_pct", "Physical (%)"),
    ("current_status", "Current Status"),
    ("expected_completion", "If not completed, expected date of completion"),
    ("remarks", "Remarks"),
]

SCHEME_EXTRACTS = {
    "R2": {
        "name": "PM-ABHIM",
        "schemes": ["PM-ABHIM"],
        "how": (
            "Derived from Project metadata by keeping projects whose source of fund is PM-ABHIM. "
            "Columns are reshaped to the SHS funder layout (project, village, block, district, "
            "scheme, AA, agreement, physical %, status, expected completion). Edit Project metadata "
            "to change this extract."
        ),
        "significance": (
            "PM-ABHIM progress pack for State Health Society. Used to report Ayushman Bharat "
            "Health Infrastructure Mission projects."
        ),
    },
    "R3": {
        "name": "XV-FC",
        "schemes": ["XV-FC"],
        "how": (
            "Derived from Project metadata by keeping projects whose source of fund is XV-FC / "
            "15th Finance Commission. Same SHS column layout as the other funder extracts."
        ),
        "significance": (
            "15th Finance Commission health-infrastructure extract. Review meetings use this "
            "list to track FC-tied projects separately from state and NHM funding."
        ),
    },
    "R4": {
        "name": "7-Nishchay Yojna",
        "schemes": ["7-NISHCHAY"],
        "how": (
            "Derived from Project metadata by keeping 7-Nishchay Yojna projects, plus nursing "
            "college facilities that sit on that programme even when the scheme tag differs. "
        ),
        "significance": (
            "7-Nishchay (saat nishchay) health-facility extract, including nursing colleges. "
        ),
    },
    "R5": {
        "name": "NHM Project",
        "schemes": ["NHM"],
        "how": (
            "Derived from Project metadata by keeping projects whose source of fund is NHM. "
        ),
        "significance": (""),
    },
    "R6": {
        "name": "Agriculture Department",
        "schemes": ["AGRI-DEPT"],
        "how": (
            "Derived from Project metadata by keeping Agriculture Department projects "
            "(sub-divisional agriculture offices and related boundary walls). "
            "Matches R6 - Agriculture Department.xlsx."
        ),
        "significance": (
            "Non-health agriculture-office construction tracked in the same BMSICL register."
        ),
    },
    "R7": {
        "name": "Drug Warehouse",
        "schemes": [],
        "facility_types": ["DRUG_WAREHOUSE"],
        "how": (
            "Derived from Project metadata by keeping district and regional drug-warehouse facilities. "
            "Matches R7 - Drug ware House.xlsx."
        ),
        "significance": ("Drug-warehouse construction pack for departmental review."),
    },
    "R8": {
        "name": "Drug Control Office",
        "schemes": [],
        "facility_types": ["DRUG_CONTROL_OFFICE"],
        "name_contains": ["drug control"],
        "how": (
            "Derived from Project metadata by keeping drug-control office facilities, including "
            "offices built inside hospitals or warehouses. Matches R8 - Drug control office.xlsx."
        ),
        "significance": (
            "Drug control office construction pack, including offices combined with hospitals."
        ),
    },
    "R9": {
        "name": "Conventional HWC",
        "schemes": [],
        "facility_types": ["HWC"],
        "name_excludes": ["pre-fab", "prefab", "pre fab"],
        "how": (
            "Derived from Project metadata by keeping Health & Wellness Centres that are not "
            "pre-fabricated. Matches R9 - 1318/1335 & 1284 Conventional HWC.xlsx."
        ),
        "significance": (
            "Conventional (brick-and-mortar) HWC progress, separate from PM-ABHIM prefab packs."
        ),
    },
    "R10": {
        "name": "Health Dept Projects",
        "schemes": ["HEALTH-DEPT"],
        "how": (
            "Derived from Project metadata by keeping projects whose source of fund is Health Department. "
            "Matches R10 - Progress Report of Health Dept Projects.xlsx."
        ),
        "significance": (
            "Health Department APHC, HWC, HSC, CHC and related projects pack."
        ),
    },
    "R11": {
        "name": "SHS Projects",
        "schemes": ["SHS"],
        "how": (
            "Derived from Project metadata by keeping State Health Society projects. "
            "Matches R11 - SHS PROJECTS TILL DATE.xlsx."
        ),
        "significance": (
            "SHS-funded CHC, APHC, UHWC, HWC, trauma, blood bank and related projects."
        ),
    },
    "R12": {
        "name": "Vidhan Sabha (WIP/NS)",
        "schemes": [],
        "facility_types": ["CHC", "APHC", "HWC"],
        "statuses": ["IN_PROGRESS", "NOT_STARTED"],
        "how": (
            "Derived from Project metadata by keeping CHC, APHC and HWC projects that are in progress "
            "or not started. Matches R12 - Vidhan Sabha (WIP_NS) projects.xlsx."
        ),
        "significance": (
            "Vidhan Sabha review pack of projects still open: in progress or not started."
        ),
    },
    "R13": {
        "name": "Ayush",
        "schemes": ["AYUSH"],
        "facility_types": ["AYUSH_COLLEGE"],
        "how": (
            "Derived from Project metadata by keeping Ayush-funded projects and Ayurvedic / Homeopathic "
            "colleges. Matches R13 - Ayush.xlsx."
        ),
        "significance": (
            "Ayush (Ayurveda / Homeopathy / Unani) projects pack for departmental review."
        ),
    },
}


def _scheme_queryset(code: str, spec: dict):
    schemes = spec.get("schemes") or []
    facilities = spec.get("facility_types") or []
    query = Q()
    if schemes:
        query |= Q(scheme__code__in=schemes)
    if facilities:
        query |= Q(facility_type__code__in=facilities)
    for needle in spec.get("name_contains") or []:
        query |= Q(project_name__icontains=needle)
    if code == "R4":
        query |= Q(facility_type__code="NURSING_COLLEGE")
    qs = Project.objects.all()
    if query:
        qs = qs.filter(query).distinct()
    else:
        qs = qs.none()
    for needle in spec.get("name_excludes") or []:
        qs = qs.exclude(project_name__icontains=needle)
    statuses = spec.get("statuses") or []
    if statuses:
        qs = qs.filter(status__in=statuses)
    return (
        qs.select_related("district", "block", "scheme", "facility_type")
        .prefetch_related("contracts")
        .order_by("district__name_en", "id")
    )


def _scheme_row(project: Project, sl_no: int, progress: dict):
    contract = next((c for c in project.contracts.all() if c.is_active), None)
    view = progress.get(project.id)
    district = project.district.name_en if project.district else "Unassigned"
    physical = ""
    if view and view.physical_pct is not None:
        physical = f"{view.physical_pct}%"
    return {
        "id": project.id,
        "sheet_code": district,
        "sheet_name": district,
        "sl_no": sl_no,
        "project_name": project.project_name,
        "village": project.location_text,
        "block": project.block.name_en if project.block else "",
        "district": "" if district == "Unassigned" else district,
        "scheme": project.scheme.code if project.scheme else "",
        "aa_amount": project.aa_amount_raw or (_aa_cr(project) or ""),
        "dpr_amount": "",
        "agreement_amount": contract.agreement_amount_raw if contract else "",
        "physical_pct": physical,
        "current_status": view.current_status_text if view else "",
        "expected_completion": project.expected_completion_raw,
        "remarks": view.remarks_text if view else "",
        "status_code": _row_status(project, progress),
        **_ui_dates(project),
    }


def build_scheme_preview(code: str, as_on_date=None):
    spec = SCHEME_EXTRACTS[code]
    progress = _latest_progress_map(as_on_date)
    projects = list(_scheme_queryset(code, spec))
    rows = [_scheme_row(project, i, progress) for i, project in enumerate(projects, 1)]
    grouped: dict[str, list] = {}
    for row in rows:
        grouped.setdefault(row["sheet_code"], []).append(row)
    sheets = []
    for name in sorted(grouped, key=lambda item: (item == "Unassigned", item.lower())):
        items = grouped[name]
        completed = sum(
            1 for row in items if row.get("status_code") in COMPLETED_STATUSES
        )
        sheets.append(
            {
                "code": name,
                "name": name,
                "sanctioned": len(items),
                "completed": completed,
                "progress": len(items) - completed,
            }
        )
    return {
        "code": code,
        "name": spec["name"],
        "how": spec["how"],
        "significance": spec["significance"],
        "sheet_axis": "district",
        "columns": _preview_columns(SCHEME_COLUMNS),
        "sheets": sheets,
        "rows": rows,
        "total": len(rows),
    }


def generate_scheme_extract(code: str, as_on_date, user=None) -> ReportRun:
    pack = build_scheme_preview(code, as_on_date)
    excel_cols = _excel_columns(SCHEME_COLUMNS)
    wb = Workbook()
    ws = wb.active
    ws.title = code
    ws["A1"] = f"{code} extract from Project metadata"
    ws["A1"].font = Font(bold=True, size=14)
    for col, (_key, label) in enumerate(excel_cols, 1):
        cell = ws.cell(2, col, label)
        _header_style(cell)
    wrap_keys = {"project_name", "village", "current_status", "remarks"}
    for i, row in enumerate(pack["rows"], 1):
        for col, (key, _label) in enumerate(excel_cols, 1):
            cell = ws.cell(2 + i, col, row.get(key, ""))
            if key in wrap_keys:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
    for col in range(1, len(excel_cols) + 1):
        ws.column_dimensions[get_column_letter(col)].width = 20
    return _save_run(code, as_on_date, user, wb, pack["total"])


def build_report_preview(code: str, as_on_date=None):
    code = (code or "").upper()
    if code == "R1":
        return build_r1_preview(as_on_date)
    if code in {"ABS", "ABSTRACT", "R14"}:
        from .abstract import build_abstract_preview

        return build_abstract_preview(as_on_date)
    if code in SCHEME_EXTRACTS:
        return build_scheme_preview(code, as_on_date)
    raise ValueError(f"Unknown report code {code}")


def excel_filename(report_name: str, as_on_date=None) -> str:
    if as_on_date is None:
        as_on_date = date.today()
    elif not hasattr(as_on_date, "strftime"):
        as_on_date = datetime.strptime(str(as_on_date)[:10], "%Y-%m-%d").date()
    safe_name = (
        re.sub(r'[\\/:*?"<>|]+', " ", str(report_name or "Report")).strip() or "Report"
    )
    return f"{safe_name}-{as_on_date.strftime('%d-%m-%Y')}.xlsx"


def generate_report(code: str, as_on_date, user=None) -> ReportRun:
    code = code.upper()
    if code == "R1":
        return generate_r1(as_on_date, user)
    if code in {"ABS", "ABSTRACT", "R14"}:
        from .abstract import generate_abstract

        return generate_abstract(as_on_date, user)
    if code in SCHEME_EXTRACTS:
        return generate_scheme_extract(code, as_on_date, user)
    raise ValueError(f"Unknown report code {code}")


def _save_run(code, as_on_date, user, workbook, row_count) -> ReportRun:
    buf = BytesIO()
    workbook.save(buf)
    run = ReportRun.objects.create(
        code=code,
        as_on_date=as_on_date,
        generated_by=user if getattr(user, "is_authenticated", False) else None,
        row_count=row_count,
    )
    run.output_file.save(
        excel_filename(code, as_on_date), ContentFile(buf.getvalue()), save=True
    )
    return run
