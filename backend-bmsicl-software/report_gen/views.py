from calendar import month_abbr, monthrange
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import (CharField, Count, Exists, OuterRef, Q, Subquery,
                              Sum, Value)
from django.db.models.functions import (Coalesce, Concat, Lower, Trim,
                                        TruncMonth)
from django.http import FileResponse, HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST
from openpyxl import Workbook
from openpyxl.utils import get_column_letter

from authentication.models import User as AuthUser
from core_app.view_helpers import (method_not_allowed, parse_int,
                                   parse_request_body)

from .abstract import ABS_DEFINITION
from .activity import FIELD_LABELS, record_activity, serialize_activity_event
from .classify import classify_facility
from .cleanup import (cleanup_columns, column_profile, merge_column,
                      merge_message)
from .generators import (SCHEME_EXTRACTS, _data_style, _header_style,
                         build_report_preview, excel_filename, generate_report)
from .interactive import (build_interactive_preview, build_interactive_setup,
                          interactive_export_response, interactive_meta,
                          preset_config_from_payload, serialize_preset)
from .models import (PROGRESSION_FILE_LIMIT, PROGRESSION_PHOTO_LIMIT,
                     ActivityEvent, ActivitySource, Agency, AmountUnit, Block,
                     Constituency, Contract, District, FacilityType,
                     FinancialForecast, FinancialReport, ImportBatch,
                     ImportBatchStatus, ImportIssue, InteractivePreset,
                     ProgressionFile, ProgressionPhoto, ProgressSnapshot,
                     Project, ProjectProgression, ProjectStatus, ReportRun,
                     Scheme)
from .official_geo import (official_geo_payload, suggest_block,
                           suggest_constituency)
from .parser import (build_import_template_bytes, inspect_workbook_mapping,
                     parse_date, parse_district_wise, parse_number, slug)
from .services import (APPLY_REQUEST_BUDGET_SECONDS, CR_TO_RUPEES,
                       OFFICIAL_DISTRICT_KEYS, apply_import_batch,
                       create_import_batch, get_or_create_block,
                       get_or_create_constituency, get_or_create_district,
                       get_or_create_scheme, infer_status, remap_import_batch,
                       resolve_agency, retain_geo_names, seed_reference_data)

CREATE_FIELDS = [
    "district",
    "constituency",
    "block",
    "location",
    "fund",
    "project_group_name",
    "project_name",
    "description",
    "project_letter_num",
    "aa_amount",
    "aa_amount_comments",
    "revised_aa_amount",
    "aa_amount_revision_date",
    "revised_aa_comments",
    "nit_publish_date",
    "nit_publish_comment",
    "tec_completed",
    "tec_completed_comment",
    "financial_complete",
    "financial_complete_comment",
    "loa_issued",
    "loa_issued_note",
    "agency",
    "agency_notes",
    "agreement_amount",
    "agreement_amount_comments",
    "revised_amount",
    "agreement_date",
    "work_order_date",
    "start_date",
    "duration_tentative",
    "duration_actual",
    "completion_date",
    "physical_pct",
    "financial_pct",
    "current_status",
    "remarks",
    "expected_completion",
]


def _extract_source(code, spec):
    if code == "R4":
        return "Scheme = 7-Nishchay, plus nursing colleges"
    parts = []
    schemes = spec.get("schemes") or []
    facilities = spec.get("facility_types") or []
    if schemes:
        parts.append("Scheme = " + ", ".join(schemes))
    if facilities:
        labels = {
            "DRUG_WAREHOUSE": "Drug warehouse",
            "DRUG_CONTROL_OFFICE": "Drug control office",
            "HWC": "HWC",
            "CHC": "CHC",
            "APHC": "APHC",
            "AYUSH_COLLEGE": "Ayush college",
        }
        parts.append(
            "Facility = " + ", ".join(labels.get(item, item) for item in facilities)
        )
    statuses = spec.get("statuses") or []
    if statuses:
        status_labels = {
            "IN_PROGRESS": "in progress",
            "NOT_STARTED": "not started",
        }
        parts.append(
            "Status = " + ", ".join(status_labels.get(item, item) for item in statuses)
        )
    return " · ".join(parts) or "Project metadata"


REPORTS = [
    ABS_DEFINITION,
    {
        "code": "R1",
        "name": "Major projects",
        "source": "Project metadata, filtered by major project class",
        "how": (
            "Rows are taken from Project metadata where a major-project class is set, then regrouped "
            "onto eight class sheets. Progress columns use the latest Project Progression on or "
            "before the selected as-on date."
        ),
        "significance": (
            "Leadership pack for large health infrastructure: medical colleges, model hospitals, "
            "MCH, SDH, AYUSH colleges and sadar hospitals."
        ),
    },
    *[
        {
            "code": code,
            "name": spec["name"],
            "source": _extract_source(code, spec),
            "how": spec["how"],
            "significance": spec["significance"],
        }
        for code, spec in SCHEME_EXTRACTS.items()
    ],
]


def _parse_date(value):
    if not value:
        return None
    return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()


def _serialize_batch(batch: ImportBatch):
    actor = batch.imported_by
    return {
        "id": batch.id,
        "source_filename": batch.source_filename,
        "as_on_date": batch.as_on_date.isoformat(),
        "status": batch.status,
        "row_count": batch.row_count,
        "warning_count": batch.warning_count,
        "processed_count": batch.processed_count,
        "created_count": batch.created_count,
        "updated_count": batch.updated_count,
        "snapshot_count": batch.snapshot_count,
        "skipped_count": batch.skipped_count,
        "error_message": batch.error_message or "",
        "created_date": batch.created_date.isoformat() if batch.created_date else None,
        "imported_by": (actor.get_full_name() or actor.username) if actor else "",
        "column_map": batch.column_map or {},
        "mapping_confirmed": bool(batch.mapping_confirmed),
    }


ISSUE_PREVIEW_LIMIT = 2000


def _issue_will_import(_issue: ImportIssue) -> bool:
    return True


def _serialize_issue(issue: ImportIssue):
    will_import = _issue_will_import(issue)
    return {
        "id": issue.id,
        "source_sheet": issue.source_sheet,
        "source_row": issue.source_row,
        "column_name": issue.column_name,
        "raw_value": issue.raw_value,
        "issue_type": issue.issue_type,
        "severity": issue.severity,
        "suggested_value": issue.suggested_value or "",
        "resolved_value": issue.resolved_value,
        "will_import": will_import,
    }


def _ingest_preview(batch: ImportBatch, *, issue_limit=ISSUE_PREVIEW_LIMIT):
    issues = list(batch.issues.all()[:issue_limit])
    skip_rows = 0
    parsed_by_key = {
        (row.get("source_sheet"), row.get("source_row")): row
        for row in (batch.parsed_rows or [])
    }
    grouped = {}
    for issue in issues:
        key = (issue.source_sheet, issue.source_row)
        item = grouped.get(key)
        if item is None:
            parsed = parsed_by_key.get(key) or {}
            item = {
                "source_sheet": issue.source_sheet,
                "source_row": issue.source_row,
                "will_import": True,
                "issue_types": [],
                "district": parsed.get("district_raw") or "",
                "block": parsed.get("block_raw") or "",
                "location": parsed.get("location_raw") or "",
                "project_name": parsed.get("project_name") or "",
                "fund": parsed.get("fund_raw") or "",
                "aa_amount": parsed.get("aa_raw") or "",
                "agency": parsed.get("agency_raw") or "",
                "agreement_amount": parsed.get("agreement_raw") or "",
                "status": parsed.get("status_text") or "",
            }
            grouped[key] = item
        item["issue_types"].append(issue.issue_type)
        if not _issue_will_import(issue):
            item["will_import"] = False
    return {
        "issues": [_serialize_issue(issue) for issue in issues],
        "issue_rows": list(grouped.values()),
        "will_import": max((batch.row_count or 0) - skip_rows, 0),
        "will_skip": skip_rows,
        "mapping": _ingest_mapping(batch),
    }


def _ingest_mapping(batch: ImportBatch) -> dict:
    upload = batch.upload
    path = upload.path if upload else ""
    if not path or not Path(path).exists():
        return {
            "needs_mapping": False,
            "fields": [],
            "columns": [],
            "visible_columns": [],
            "suggested_map": batch.column_map or {},
        }
    return inspect_workbook_mapping(
        path,
        column_map=batch.column_map or None,
        confirmed=bool(batch.mapping_confirmed),
    )


def _iso_date(value):
    if not value:
        return ""
    if hasattr(value, "isoformat"):
        return value.isoformat()[:10]
    return str(value)[:10]


def _fmt_pct(value):
    if value is None:
        return ""
    number = Decimal(value)
    if number == number.to_integral_value():
        return f"{int(number)}%"
    return f"{number.quantize(Decimal('0.1'))}%"


def _fmt_cr(value):
    if value is None:
        return ""
    cr = Decimal(value) / Decimal("10000000")
    return str(cr.quantize(Decimal("0.01")))


def _fmt_dt(value):
    if value is None:
        return ""
    if timezone.is_naive(value):
        value = timezone.make_aware(value)
    return timezone.localtime(value).strftime("%Y-%m-%d %H:%M")


def _status_label(code):
    if not code:
        return ""
    labels = {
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
    return labels.get(code, code.replace("_", " ").title())


def _status_codes_matching_label(text):
    text = (text or "").strip().lower()
    if not text:
        return []
    return [
        code
        for code in ProjectStatus.values
        if _status_label(code).lower() == text or code.lower() == text
    ]


def _status_label_facets(qs):
    values = []
    seen = set()
    for code in ProjectStatus.values:
        text = _status_label(code)
        if not text or text in seen:
            continue
        seen.add(text)
        values.append(text)
    for code in qs.order_by("status").values_list("status", flat=True).distinct()[:400]:
        text = _status_label(code) if code else ""
        if text in seen:
            continue
        seen.add(text)
        values.append(text)
    values.sort(key=lambda v: (v != "", v.lower()))
    return values


FUND_LABELS = {
    "HEALTH-DEPT": "Health Deptt.",
    "PM-ABHIM": "PM-ABHIM",
    "NHM": "NHM",
    "SHS": "SHS",
    "XV-FC": "XV-FC",
    "7-NISHCHAY": "7-Nishchay Yojna",
    "ECRP-II": "ECRP-II",
    "AYUSH": "Ayush",
    "PMJVK": "PMJVK",
    "STATE": "State Fund",
    "CSS": "CSS",
    "AGRI-DEPT": "Agri. Deptt.",
}

SORT_FIELDS = {
    "district": "district__name_en",
    "constituency": "constituency__name_en",
    "block": "block__name_en",
    "location": "location_text",
    "project_name": "project_name",
    "description": "description",
    "fund": "scheme__code",
    "project_group_name": "project_group_name",
    "project_letter_num": "project_letter_num",
    "aa_amount": "aa_amount_rupees",
    "aa_amount_comments": "aa_amount_comments",
    "revised_aa_amount": "revised_aa_amount_rupees",
    "aa_amount_revision_date": "aa_amount_revision_date",
    "revised_aa_comments": "revised_aa_comments",
    "nit_publish_date": "nit_publish_date_raw",
    "nit_publish_comment": "nit_publish_comment",
    "tec_completed": "tec_completed_raw",
    "tec_completed_comment": "tec_completed_comment",
    "financial_complete": "financial_complete_raw",
    "financial_complete_comment": "financial_complete_comment",
    "loa_issued": "loa_issued_raw",
    "loa_issued_file": "loa_issued_file_name",
    "loa_issued_note": "loa_issued_note",
    "agency": "agency_name",
    "agency_notes": "agency_notes",
    "agreement_amount": "agreement_raw",
    "agreement_amount_comments": "agreement_amount_comments",
    "revised_amount": "revised_raw",
    "agreement_date": "agreement_date_raw",
    "work_order_date": "work_order_date_raw",
    "start_date": "start_raw",
    "duration_tentative": "duration_tentative_raw",
    "duration_actual": "duration_actual_raw",
    "completion_date": "completion_raw",
    "physical_pct": "latest_physical",
    "financial_pct": "latest_financial",
    "status_label": "status",
    "current_status": "latest_status_text",
    "remarks": "latest_remarks",
    "expected_completion": "expected_completion_raw",
    "created_date": "created_date",
    "updated_date": "updated_date",
}


def _fund_label(project: Project) -> str:
    if not project.scheme:
        return ""
    return FUND_LABELS.get(
        project.scheme.code, project.scheme.name_en or project.scheme.code
    )


def _loa_file_name(project: Project) -> str:
    if project.loa_issued_file_name:
        return project.loa_issued_file_name
    if project.loa_issued_file:
        return Path(project.loa_issued_file.name).name
    return ""


def _serialize_project(project: Project, sl_no=None, request=None):
    district = project.district
    loa_name = _loa_file_name(project)
    loa_url = ""
    if request:
        loa_url = _media_abs(request, project.loa_issued_file)
    elif project.loa_issued_file:
        try:
            loa_url = project.loa_issued_file.url
        except ValueError:
            loa_url = ""
    return {
        "id": project.id,
        "sl_no": sl_no,
        "district": district.name_en if district else "",
        "constituency": project.constituency.name_en if project.constituency else "",
        "block": project.block.name_en if project.block else "",
        "location": project.location_text,
        "fund": _fund_label(project),
        "project_group_name": project.project_group_name or "",
        "project_name": project.project_name,
        "description": project.description or "",
        "project_letter_num": project.project_letter_num or "",
        "aa_amount": project.aa_amount_raw or _fmt_cr(project.aa_amount_rupees),
        "aa_amount_comments": project.aa_amount_comments or "",
        "revised_aa_amount": project.revised_aa_amount_raw
        or _fmt_cr(project.revised_aa_amount_rupees),
        "aa_amount_revision_date": _iso_date(project.aa_amount_revision_date),
        "revised_aa_comments": project.revised_aa_comments or "",
        "nit_publish_date": project.nit_publish_date_raw or "",
        "nit_publish_comment": project.nit_publish_comment or "",
        "tec_completed": project.tec_completed_raw or "",
        "tec_completed_comment": project.tec_completed_comment or "",
        "financial_complete": project.financial_complete_raw or "",
        "financial_complete_comment": project.financial_complete_comment or "",
        "loa_issued": project.loa_issued_raw or "",
        "loa_issued_file": loa_name,
        "loa_issued_file_url": loa_url,
        "loa_issued_note": project.loa_issued_note or "",
        "agency": getattr(project, "agency_name", None) or "",
        "agency_notes": getattr(project, "agency_notes", None) or "",
        "agreement_amount": getattr(project, "agreement_raw", None) or "",
        "agreement_amount_comments": getattr(
            project, "agreement_amount_comments", None
        )
        or "",
        "revised_amount": getattr(project, "revised_raw", None) or "",
        "agreement_date": getattr(project, "agreement_date_raw", None) or "",
        "work_order_date": getattr(project, "work_order_date_raw", None) or "",
        "start_date": getattr(project, "start_raw", None) or "",
        "duration_tentative": project.duration_tentative_raw or "",
        "duration_actual": project.duration_actual_raw or "",
        "completion_date": getattr(project, "completion_raw", None) or "",
        "physical_pct": _fmt_pct(getattr(project, "latest_physical", None)),
        "financial_pct": _fmt_pct(getattr(project, "latest_financial", None)),
        "current_status": getattr(project, "latest_status_text", None) or "",
        "remarks": getattr(project, "latest_remarks", None) or "",
        "expected_completion": project.expected_completion_raw
        or (
            project.expected_completion_date.isoformat()
            if project.expected_completion_date
            else ""
        ),
        "region": district.region if district else "",
        "scheme": project.scheme.code if project.scheme else "",
        "status": project.status,
        "status_label": _status_label(project.status),
        "as_on_date": _iso_date(getattr(project, "latest_as_on", None)),
        "source_sheet": project.source_sheet,
        "created_date": _fmt_dt(project.created_date),
        "updated_date": _fmt_dt(project.updated_date),
    }


def _search_projects(qs, request):
    q = (request.GET.get("q") or "").strip()
    if not q:
        return qs
    combined = (
        Q(project_name__icontains=q)
        | Q(project_letter_num__icontains=q)
        | Q(project_group_name__icontains=q)
        | Q(description__icontains=q)
        | Q(location_text__icontains=q)
        | Q(aa_amount_raw__icontains=q)
        | Q(aa_amount_comments__icontains=q)
        | Q(expected_completion_raw__icontains=q)
        | Q(district__name_en__icontains=q)
        | Q(constituency__name_en__icontains=q)
        | Q(block__name_en__icontains=q)
        | Q(scheme__name_en__icontains=q)
        | Q(scheme__code__icontains=q)
        | Q(agency_name__icontains=q)
        | Q(agency_notes__icontains=q)
        | Q(agreement_raw__icontains=q)
        | Q(agreement_amount_comments__icontains=q)
        | Q(start_raw__icontains=q)
        | Q(completion_raw__icontains=q)
        | Q(latest_status_text__icontains=q)
        | Q(latest_remarks__icontains=q)
        | Q(status__icontains=q)
    )
    status_codes = [
        code
        for code in ProjectStatus.values
        if q.lower() in _status_label(code).lower()
    ]
    if status_codes:
        combined |= Q(status__in=status_codes)
    fund_codes = [
        code for code, label in FUND_LABELS.items() if q.lower() in label.lower()
    ]
    if fund_codes:
        combined |= Q(scheme__code__in=fund_codes)
    return qs.filter(combined)


def _filter_projects(qs, request):
    project_id = (request.GET.get("id") or "").strip()
    if project_id:
        try:
            qs = qs.filter(pk=int(project_id))
        except (TypeError, ValueError):
            qs = qs.none()
    district = (request.GET.get("district") or "").strip()
    if district:
        qs = _apply_district_filter(qs, district)
    region = (request.GET.get("region") or "").strip()
    if region:
        qs = qs.filter(district__region__iexact=region)
    scheme = (request.GET.get("scheme") or "").strip()
    if scheme:
        qs = qs.filter(scheme__code__iexact=scheme)
    status = (request.GET.get("status") or "").strip()
    if status:
        qs = qs.filter(status__iexact=status)
    facility = (request.GET.get("facility_type") or "").strip()
    if facility:
        qs = qs.filter(facility_type__code__iexact=facility)
    major = request.GET.get("major")
    if major == "1":
        qs = qs.exclude(major_project_class="")
    return qs


def _apply_district_filter(qs, district):
    combined = Q()
    for name in [part.strip() for part in str(district).split("||") if part.strip()]:
        if name.lower() == "unassigned":
            combined |= Q(district__isnull=True)
        else:
            combined |= Q(district__name_en__iexact=name)
    return qs.filter(combined) if combined else qs


def _norm_filter(value):
    if value in {"__blank__", "(Blanks)"}:
        return ""
    return value or ""


def _split_filter_values(raw):
    if raw is None:
        return []
    return str(raw).split("||")


def _exact_or_filter(qs, field, raw):
    combined = Q()
    for part in _split_filter_values(raw):
        value = _norm_filter(part)
        if value == "":
            combined |= Q(**{f"{field}__isnull": True}) | Q(**{field: ""})
        else:
            combined |= Q(**{field: value})
    return qs.filter(combined) if combined else qs


def _date_or_filter(qs, field, raw):
    combined = Q()
    for part in _split_filter_values(raw):
        value = _norm_filter(part)
        if value == "":
            combined |= Q(**{f"{field}__isnull": True})
            continue
        try:
            combined |= Q(**{field: _parse_date(value)})
        except (TypeError, ValueError):
            combined |= Q(pk__in=[])
    return qs.filter(combined) if combined else qs


def _pct_q(field, raw):
    raw = _norm_filter(raw)
    if raw == "":
        return Q(**{f"{field}__isnull": True})
    try:
        number = Decimal(str(raw).replace("%", "").strip())
    except (InvalidOperation, ValueError):
        return Q(pk__in=[])
    return Q(**{field: number})


def _pct_filter(qs, field, raw):
    combined = Q()
    for part in _split_filter_values(raw):
        combined |= _pct_q(field, part)
    return qs.filter(combined) if combined else qs


def _fund_q(fund):
    fund = _norm_filter(fund)
    if fund == "":
        return Q(scheme__isnull=True)
    codes = [code for code, label in FUND_LABELS.items() if label == fund]
    return Q(scheme__name_en=fund) | Q(scheme__code=fund) | Q(scheme__code__in=codes)


def _datetime_filter(qs, field, raw):
    combined = Q()
    for part in _split_filter_values(raw):
        text = _norm_filter(part)
        if text == "":
            combined |= Q(**{f"{field}__isnull": True})
            continue
        try:
            start = datetime.strptime(text, "%Y-%m-%d %H:%M")
        except ValueError:
            continue
        if timezone.is_naive(start):
            start = timezone.make_aware(start)
        combined |= Q(
            **{f"{field}__gte": start, f"{field}__lt": start + timedelta(minutes=1)}
        )
    return qs.filter(combined) if combined else qs


def _filter_excel_columns(qs, request):
    exact = {
        "constituency": "constituency__name_en",
        "block": "block__name_en",
        "location": "location_text",
        "project_name": "project_name",
        "description": "description",
        "project_group_name": "project_group_name",
        "project_letter_num": "project_letter_num",
        "aa_amount": "aa_amount_raw",
        "aa_amount_comments": "aa_amount_comments",
        "revised_aa_amount": "revised_aa_amount_raw",
        "revised_aa_comments": "revised_aa_comments",
        "nit_publish_date": "nit_publish_date_raw",
        "nit_publish_comment": "nit_publish_comment",
        "tec_completed": "tec_completed_raw",
        "tec_completed_comment": "tec_completed_comment",
        "financial_complete": "financial_complete_raw",
        "financial_complete_comment": "financial_complete_comment",
        "loa_issued": "loa_issued_raw",
        "loa_issued_file": "loa_issued_file_name",
        "loa_issued_note": "loa_issued_note",
        "agency": "agency_name",
        "agency_notes": "agency_notes",
        "agreement_amount": "agreement_raw",
        "agreement_amount_comments": "agreement_amount_comments",
        "revised_amount": "revised_raw",
        "agreement_date": "agreement_date_raw",
        "work_order_date": "work_order_date_raw",
        "start_date": "start_raw",
        "duration_tentative": "duration_tentative_raw",
        "duration_actual": "duration_actual_raw",
        "completion_date": "completion_raw",
        "current_status": "latest_status_text",
        "remarks": "latest_remarks",
        "expected_completion": "expected_completion_raw",
    }
    for param, field in exact.items():
        if param not in request.GET:
            continue
        qs = _exact_or_filter(qs, field, request.GET.get(param) or "")
    if "aa_amount_revision_date" in request.GET:
        qs = _date_or_filter(
            qs,
            "aa_amount_revision_date",
            request.GET.get("aa_amount_revision_date") or "",
        )
    if "fund" in request.GET:
        combined = Q()
        for part in _split_filter_values(request.GET.get("fund") or ""):
            combined |= _fund_q(part)
        if combined:
            qs = qs.filter(combined)
    if "physical_pct" in request.GET:
        qs = _pct_filter(qs, "latest_physical", request.GET.get("physical_pct") or "")
    if "financial_pct" in request.GET:
        qs = _pct_filter(qs, "latest_financial", request.GET.get("financial_pct") or "")
    if "status_label" in request.GET:
        combined = Q()
        for part in _split_filter_values(request.GET.get("status_label") or ""):
            value = _norm_filter(part)
            if value == "":
                combined |= Q(status="") | Q(status__isnull=True)
            else:
                codes = _status_codes_matching_label(value)
                combined |= Q(status__in=codes) if codes else Q(pk__in=[])
        if combined:
            qs = qs.filter(combined)
    if "created_date" in request.GET:
        qs = _datetime_filter(qs, "created_date", request.GET.get("created_date") or "")
    if "updated_date" in request.GET:
        qs = _datetime_filter(qs, "updated_date", request.GET.get("updated_date") or "")
    return qs


def _sort_projects(qs, request):
    field = SORT_FIELDS.get(request.GET.get("sort") or "")
    direction = (request.GET.get("dir") or "asc").lower()
    if not field:
        return qs.order_by("district__name_en", "source_row", "id")
    prefix = "-" if direction == "desc" else ""
    return qs.order_by(f"{prefix}{field}", "id")


def _annotate_latest(qs):
    latest_prog = ProjectProgression.objects.filter(project_id=OuterRef("pk")).order_by(
        "-report_date", "-id"
    )
    latest_snap = ProgressSnapshot.objects.filter(project_id=OuterRef("pk")).order_by(
        "-as_on_date", "-id"
    )
    contract = Contract.objects.filter(project_id=OuterRef("pk")).order_by(
        "-is_active", "id"
    )
    return qs.annotate(
        latest_physical=Coalesce(
            Subquery(latest_prog.values("physical_pct")[:1]),
            Subquery(latest_snap.values("physical_pct")[:1]),
        ),
        latest_financial=Coalesce(
            Subquery(latest_prog.values("financial_pct")[:1]),
            Subquery(latest_snap.values("financial_pct")[:1]),
        ),
        latest_status_text=Coalesce(
            Subquery(latest_prog.values("status_text")[:1]),
            Subquery(latest_snap.values("current_status_text")[:1]),
        ),
        latest_remarks=Coalesce(
            Subquery(latest_prog.values("comments")[:1]),
            Subquery(latest_snap.values("remarks_text")[:1]),
        ),
        latest_as_on=Coalesce(
            Subquery(latest_prog.values("report_date")[:1]),
            Subquery(latest_snap.values("as_on_date")[:1]),
        ),
        agency_name=Subquery(contract.values("agency__name")[:1]),
        agency_notes=Subquery(contract.values("agency_notes")[:1]),
        agreement_raw=Subquery(contract.values("agreement_amount_raw")[:1]),
        agreement_amount_comments=Subquery(
            contract.values("agreement_amount_comments")[:1]
        ),
        revised_raw=Subquery(contract.values("revised_amount_raw")[:1]),
        agreement_date_raw=Subquery(contract.values("agreement_date_raw")[:1]),
        work_order_date_raw=Subquery(contract.values("work_order_date_raw")[:1]),
        start_raw=Subquery(contract.values("start_date_raw")[:1]),
        completion_raw=Subquery(contract.values("scheduled_completion_raw")[:1]),
    )


_CLASSIFIED_STATUSES = (
    ProjectStatus.COMPLETED,
    ProjectStatus.HANDED_OVER,
    ProjectStatus.IN_PROGRESS,
    ProjectStatus.NOT_STARTED,
    ProjectStatus.IN_TENDER,
    ProjectStatus.TENDER_FINALISED,
    ProjectStatus.LOA_ISSUED,
    ProjectStatus.ON_HOLD,
    ProjectStatus.TO_BE_DROPPED,
    ProjectStatus.DROPPED,
    ProjectStatus.LAND_ISSUE,
)


def _unknown_status_q(prefix=""):
    field = f"{prefix}status"
    return Q(**{f"{field}__isnull": True}) | ~Q(
        **{f"{field}__in": _CLASSIFIED_STATUSES}
    )


def _status_counts():
    return {
        "in_progress": Count(
            "projects", filter=Q(projects__status=ProjectStatus.IN_PROGRESS)
        ),
        "completed": Count(
            "projects",
            filter=Q(
                projects__status__in=[
                    ProjectStatus.COMPLETED,
                    ProjectStatus.HANDED_OVER,
                ]
            ),
        ),
        "not_started": Count(
            "projects", filter=Q(projects__status=ProjectStatus.NOT_STARTED)
        ),
        "tender": Count(
            "projects",
            filter=Q(
                projects__status__in=[
                    ProjectStatus.IN_TENDER,
                    ProjectStatus.TENDER_FINALISED,
                    ProjectStatus.LOA_ISSUED,
                ]
            ),
        ),
        "held": Count(
            "projects",
            filter=Q(
                projects__status__in=[
                    ProjectStatus.ON_HOLD,
                    ProjectStatus.TO_BE_DROPPED,
                    ProjectStatus.DROPPED,
                ]
            ),
        ),
        "land_issue": Count(
            "projects", filter=Q(projects__status=ProjectStatus.LAND_ISSUE)
        ),
        "unknowns": Count("projects", filter=_unknown_status_q("projects__")),
        "project_count": Count("projects"),
        "aa_rupees": Sum("projects__aa_amount_rupees"),
    }


def _serialize_district_row(name, region, division, stats):
    projects = stats.get("project_count") or 0
    in_progress = stats.get("in_progress") or 0
    completed = stats.get("completed") or 0
    not_started = stats.get("not_started") or 0
    tender = stats.get("tender") or 0
    held = stats.get("held") or 0
    land_issue = stats.get("land_issue") or 0
    classified = in_progress + completed + not_started + tender + held + land_issue
    unknowns = stats.get("unknowns")
    if unknowns is None:
        unknowns = max(0, projects - classified)
    return {
        "name": name,
        "region": region or "",
        "division": division or "",
        "projects": projects,
        "in_progress": in_progress,
        "completed": completed,
        "not_started": not_started,
        "tender": tender,
        "held": held,
        "unknowns": unknowns,
        "land_issue": stats.get("land_issue") or 0,
        "aa_cr": _fmt_cr(stats.get("aa_rupees")),
    }


@csrf_exempt
@require_GET
def definitions(request):
    return JsonResponse({"master": "District wise report", "reports": REPORTS})


@csrf_exempt
@require_GET
def stats(request):
    from .models import District, Scheme

    status = Project.objects.aggregate(
        completed=Count(
            "id",
            filter=Q(status__in=[ProjectStatus.COMPLETED, ProjectStatus.HANDED_OVER]),
        ),
        in_progress=Count("id", filter=Q(status=ProjectStatus.IN_PROGRESS)),
        not_started=Count("id", filter=Q(status=ProjectStatus.NOT_STARTED)),
        tender=Count(
            "id",
            filter=Q(
                status__in=[
                    ProjectStatus.IN_TENDER,
                    ProjectStatus.TENDER_FINALISED,
                    ProjectStatus.LOA_ISSUED,
                ]
            ),
        ),
        held=Count(
            "id",
            filter=Q(
                status__in=[
                    ProjectStatus.ON_HOLD,
                    ProjectStatus.TO_BE_DROPPED,
                    ProjectStatus.DROPPED,
                ]
            ),
        ),
        blank=Count("id", filter=Q(status="") | Q(status__isnull=True)),
        unknowns=Count("id", filter=_unknown_status_q()),
        land_issue=Count("id", filter=Q(status=ProjectStatus.LAND_ISSUE)),
    )
    funds = []
    for row in (
        Project.objects.values("scheme__code", "scheme__name_en")
        .annotate(count=Count("id"))
        .order_by("-count")
    ):
        code = row["scheme__code"] or ""
        label = FUND_LABELS.get(code, row["scheme__name_en"] or "Unassigned")
        if not code:
            label = "Unassigned"
        funds.append(
            {"code": code or "UNASSIGNED", "label": label, "count": row["count"]}
        )
    districts = [
        _serialize_district_row(
            d.name_en,
            d.region,
            d.division,
            {
                "project_count": d.project_count,
                "in_progress": d.in_progress,
                "completed": d.completed,
                "not_started": d.not_started,
                "tender": d.tender,
                "held": d.held,
                "unknowns": d.unknowns,
                "land_issue": d.land_issue,
                "aa_rupees": d.aa_rupees,
            },
        )
        for d in District.objects.annotate(**_status_counts()).order_by("name_en")
    ]
    return JsonResponse(
        {
            "districts": District.objects.count(),
            "projects": Project.objects.count(),
            "schemes": Scheme.objects.count(),
            "batches": ImportBatch.objects.count(),
            "runs": ReportRun.objects.count(),
            "status": status,
            "funds": funds,
            "district_rows": districts,
        }
    )


def _shift_month(value: date, delta: int) -> date:
    month = value.month - 1 + delta
    year = value.year + month // 12
    month = month % 12 + 1
    return date(year, month, 1)


def _parse_month_param(value):
    raw = str(value or "").strip()[:7]
    if not raw:
        return None
    try:
        parsed = datetime.strptime(raw, "%Y-%m").date()
    except ValueError:
        return None
    return parsed.replace(day=1)


def _month_label(value: date):
    return {
        "key": value.strftime("%Y-%m"),
        "label": value.strftime("%B %Y"),
        "short": value.strftime("%b %y"),
    }


@login_required
@csrf_exempt
@require_GET
def progress_overview(request):
    today = timezone.localdate()
    current = today.replace(day=1)
    selected = _parse_month_param(request.GET.get("month"))
    if selected is None:
        latest = (
            ProjectProgression.objects.order_by("-report_date")
            .values_list("report_date", flat=True)
            .first()
        )
        selected = latest.replace(day=1) if latest else current
    selected_end = _shift_month(selected, 1)
    history_start = _shift_month(current, -17)

    month_counts = {}
    for row in (
        ProjectProgression.objects.filter(report_date__gte=history_start)
        .annotate(month=TruncMonth("report_date"))
        .values("month")
        .annotate(
            reports=Count("id"),
            projects=Count("project_id", distinct=True),
        )
    ):
        raw = row["month"]
        if raw is None:
            continue
        if hasattr(raw, "date"):
            raw = raw.date()
        month_counts[raw.replace(day=1)] = row
    months = []
    cursor = history_start
    while cursor <= current:
        row = month_counts.get(cursor) or {}
        months.append(
            {
                **_month_label(cursor),
                "projects": row.get("projects") or 0,
                "reports": row.get("reports") or 0,
            }
        )
        cursor = _shift_month(cursor, 1)

    month_qs = ProjectProgression.objects.filter(
        report_date__gte=selected, report_date__lt=selected_end
    )
    projects_updated = month_qs.values("project_id").distinct().count()
    reports_filed = month_qs.count()
    project_total = Project.objects.count()
    never_updated = Project.objects.filter(progressions__isnull=True).count()
    in_progress_total = Project.objects.filter(status=ProjectStatus.IN_PROGRESS).count()
    in_progress_updated = (
        month_qs.filter(project__status=ProjectStatus.IN_PROGRESS)
        .values("project_id")
        .distinct()
        .count()
    )
    coverage = round((projects_updated * 100) / project_total) if project_total else 0

    district_rows = [
        {
            "name": row["project__district__name_en"] or "Unassigned",
            "projects": row["projects"],
            "reports": row["reports"],
        }
        for row in (
            month_qs.values("project__district__name_en")
            .annotate(
                reports=Count("id"),
                projects=Count("project_id", distinct=True),
            )
            .order_by("-projects", "project__district__name_en")
        )
    ]
    status_rows = [
        {
            "code": row["status"] or "BLANK",
            "label": _status_label(row["status"]) or "Uncoded",
            "count": row["count"],
        }
        for row in month_qs.values("status")
        .annotate(count=Count("id"))
        .order_by("-count")
    ]
    recent = []
    for row in month_qs.select_related(
        "project", "project__district", "created_by"
    ).order_by("-updated_date", "-id")[:60]:
        actor = ""
        if row.created_by_id and row.created_by:
            actor = row.created_by.get_full_name() or row.created_by.username
        recent.append(
            {
                "id": row.id,
                "project_id": row.project_id,
                "project_name": row.project.project_name,
                "district": (
                    row.project.district.name_en if row.project.district else ""
                ),
                "report_date": row.report_date.isoformat(),
                "physical_pct": (
                    "" if row.physical_pct is None else str(row.physical_pct)
                ),
                "status": row.status or "",
                "status_label": _status_label(row.status),
                "updated_date": _fmt_dt(row.updated_date),
                "created_by": actor,
            }
        )

    return JsonResponse(
        {
            "month": {**_month_label(selected), "current": selected == current},
            "totals": {
                "projects": project_total,
                "reports": ProjectProgression.objects.count(),
                "projects_with_report": Project.objects.filter(
                    progressions__isnull=False
                )
                .distinct()
                .count(),
                "never_updated": never_updated,
            },
            "selected": {
                "projects": projects_updated,
                "reports": reports_filed,
                "coverage": coverage,
                "in_progress": in_progress_total,
                "in_progress_updated": in_progress_updated,
                "in_progress_missing": max(0, in_progress_total - in_progress_updated),
            },
            "months": months,
            "districts": district_rows,
            "statuses": status_rows,
            "recent": recent,
        }
    )


@login_required
@csrf_exempt
@require_POST
def seed(request):
    counts = seed_reference_data()
    return JsonResponse({"message": "Reference data seeded", **counts})


def _clean_name(value) -> str:
    return " ".join(str(value or "").split())


def _project_count(obj):
    return getattr(obj, "project_count", 0) or 0


def _serialize_name_district(district):
    return {
        "id": district.id,
        "name": district.name_en,
        "division": district.division or "",
        "region": district.region or "",
        "projects": _project_count(district),
        "seeded": (district.name_en or "").casefold() in OFFICIAL_DISTRICT_KEYS,
    }


def _serialize_name_agency(agency):
    return {
        "id": agency.id,
        "name": agency.name,
        "projects": _project_count(agency),
    }


def _serialize_name_scheme(scheme):
    return {
        "id": scheme.id,
        "code": scheme.code,
        "name": scheme.name_en,
        "report_code": scheme.report_code or "",
        "projects": _project_count(scheme),
    }


def _serialize_name_block(block):
    district = block.district.name_en if block.district_id else ""
    payload = {
        "id": block.id,
        "name": block.name_en,
        "district_id": block.district_id,
        "district": district,
        "projects": _project_count(block),
    }
    payload["official"] = suggest_block(district, block.name_en).as_dict()
    return payload


def _serialize_name_constituency(item):
    district = item.district.name_en if item.district_id else ""
    payload = {
        "id": item.id,
        "name": item.name_en,
        "district_id": item.district_id,
        "district": district,
        "projects": _project_count(item),
    }
    payload["official"] = suggest_constituency(district, item.name_en).as_dict()
    return payload


def _serialize_name_facility(item):
    return {
        "id": item.id,
        "code": item.code,
        "name": item.name_en,
        "major_project_class": item.major_project_class or "",
        "projects": _project_count(item),
    }


def _name_kind_error(kind):
    return JsonResponse({"error": f"Unknown master field '{kind}'"}, status=404)


def _lookup_district(body):
    district_id = parse_int(body.get("district_id"))
    if district_id:
        return District.objects.filter(pk=district_id).first()
    name = _clean_name(body.get("district"))
    if name:
        return District.objects.filter(name_en__iexact=name).first()
    return None


def _log_master_change(request, entity_type, obj, label, field, old, new):
    if old == new:
        return
    record_activity(
        actor=request.user,
        source=ActivitySource.CELL,
        entity_type=entity_type,
        entity_id=obj.id,
        entity_label=label,
        field=field,
        old_value="" if old is None else str(old),
        new_value="" if new is None else str(new),
    )


def _list_master_items(kind):
    if kind == "districts":
        qs = District.objects.annotate(project_count=Count("projects")).order_by(
            "name_en"
        )
        return [_serialize_name_district(item) for item in qs]
    if kind == "agencies":
        qs = Agency.objects.annotate(
            project_count=Count("contracts__project", distinct=True)
        ).order_by("name")
        return [_serialize_name_agency(item) for item in qs]
    if kind == "schemes":
        qs = Scheme.objects.annotate(project_count=Count("projects")).order_by("code")
        return [_serialize_name_scheme(item) for item in qs]
    if kind == "blocks":
        qs = (
            Block.objects.select_related("district")
            .annotate(project_count=Count("projects"))
            .order_by("district__name_en", "name_en")
        )
        return [_serialize_name_block(item) for item in qs]
    if kind == "constituencies":
        qs = (
            Constituency.objects.select_related("district")
            .annotate(project_count=Count("projects"))
            .order_by("district__name_en", "name_en")
        )
        return [_serialize_name_constituency(item) for item in qs]
    if kind == "facilities":
        qs = FacilityType.objects.annotate(project_count=Count("projects")).order_by(
            "code"
        )
        return [_serialize_name_facility(item) for item in qs]
    return None


def _create_master_item(request, kind, body):
    name = _clean_name(body.get("name"))
    if kind == "districts":
        if not name:
            return JsonResponse({"error": "Name is required"}, status=400)
        if District.objects.filter(name_en__iexact=name).exists():
            return JsonResponse({"error": "That district already exists"}, status=409)
        obj = District.objects.create(
            name_en=name,
            division=_clean_name(body.get("division")),
            region=_clean_name(body.get("region")),
        )
        _log_master_change(
            request, "district", obj, obj.name_en, "name", "", obj.name_en
        )
        return JsonResponse({"item": _serialize_name_district(obj)}, status=201)
    if kind == "agencies":
        if not name:
            return JsonResponse({"error": "Name is required"}, status=400)
        if Agency.objects.filter(name__iexact=name).exists():
            return JsonResponse({"error": "That agency already exists"}, status=409)
        obj = Agency.objects.create(name=name)
        _log_master_change(request, "agency", obj, obj.name, "name", "", obj.name)
        return JsonResponse({"item": _serialize_name_agency(obj)}, status=201)
    if kind == "schemes":
        code = _clean_name(body.get("code")).upper().replace(" ", "-")
        if not code or not name:
            return JsonResponse({"error": "Code and name are required"}, status=400)
        if Scheme.objects.filter(code__iexact=code).exists():
            return JsonResponse(
                {"error": "That scheme code already exists"}, status=409
            )
        obj = Scheme.objects.create(
            code=code[:32],
            name_en=name,
            report_code=_clean_name(body.get("report_code"))[:8],
        )
        _log_master_change(request, "scheme", obj, obj.name_en, "name", "", obj.name_en)
        return JsonResponse({"item": _serialize_name_scheme(obj)}, status=201)
    if kind in {"blocks", "constituencies"}:
        district = _lookup_district(body)
        if not district:
            return JsonResponse({"error": "Choose a district"}, status=400)
        if not name:
            return JsonResponse({"error": "Name is required"}, status=400)
        model = Block if kind == "blocks" else Constituency
        if model.objects.filter(district=district, name_en__iexact=name).exists():
            label = "block" if kind == "blocks" else "Vidhan Sabha"
            return JsonResponse({"error": f"That {label} already exists"}, status=409)
        obj = model.objects.create(district=district, name_en=name)
        entity = "block" if kind == "blocks" else "constituency"
        serialize = (
            _serialize_name_block if kind == "blocks" else _serialize_name_constituency
        )
        _log_master_change(request, entity, obj, obj.name_en, "name", "", obj.name_en)
        return JsonResponse({"item": serialize(obj)}, status=201)
    if kind == "facilities":
        code = _clean_name(body.get("code")).upper().replace(" ", "_")
        if not code or not name:
            return JsonResponse({"error": "Code and name are required"}, status=400)
        if FacilityType.objects.filter(code__iexact=code).exists():
            return JsonResponse(
                {"error": "That facility code already exists"}, status=409
            )
        obj = FacilityType.objects.create(
            code=code[:40],
            name_en=name,
            major_project_class=_clean_name(body.get("major_project_class"))[:32],
        )
        _log_master_change(
            request, "facility_type", obj, obj.name_en, "name", "", obj.name_en
        )
        return JsonResponse({"item": _serialize_name_facility(obj)}, status=201)
    return _name_kind_error(kind)


def _master_project_count(kind, obj):
    if kind == "agencies":
        return (
            Contract.objects.filter(agency=obj).values("project_id").distinct().count()
        )
    return obj.projects.count()


def _master_kind_spec(kind):
    specs = {
        "districts": (District, "District", "district", "name_en"),
        "agencies": (Agency, "Agency", "agency", "name"),
        "schemes": (Scheme, "Scheme", "scheme", "name_en"),
        "blocks": (Block, "Block", "block", "name_en"),
        "constituencies": (Constituency, "Vidhan Sabha", "constituency", "name_en"),
        "facilities": (FacilityType, "Facility type", "facility_type", "name_en"),
    }
    return specs.get(kind)


def _unused_master_qs(kind, district_id=None):
    if kind == "districts":
        linked = Project.objects.filter(
            Q(block__district_id=OuterRef("pk"))
            | Q(constituency__district_id=OuterRef("pk"))
        )
        return (
            District.objects.annotate(
                project_count=Count("projects", distinct=True),
                linked_via=Exists(linked),
                name_key=Lower("name_en"),
            )
            .filter(project_count=0, linked_via=False)
            .exclude(name_key__in=OFFICIAL_DISTRICT_KEYS)
        )
    if kind == "agencies":
        return Agency.objects.annotate(
            project_count=Count("contracts__project", distinct=True)
        ).filter(project_count=0)
    if kind == "schemes":
        return Scheme.objects.annotate(project_count=Count("projects")).filter(
            project_count=0
        )
    if kind == "blocks":
        qs = Block.objects.annotate(project_count=Count("projects")).filter(
            project_count=0
        )
        if district_id:
            qs = qs.filter(district_id=district_id)
        return qs
    if kind == "constituencies":
        qs = Constituency.objects.annotate(project_count=Count("projects")).filter(
            project_count=0
        )
        if district_id:
            qs = qs.filter(district_id=district_id)
        return qs
    if kind == "facilities":
        return FacilityType.objects.annotate(project_count=Count("projects")).filter(
            project_count=0
        )
    return None


def _delete_unused_master_items(request, kind, district_id=None):
    spec = _master_kind_spec(kind)
    if not spec:
        return _name_kind_error(kind)
    model, noun, entity = spec[:3]
    qs = _unused_master_qs(kind, district_id)
    if qs is None:
        return _name_kind_error(kind)
    with transaction.atomic():
        ids = list(qs.values_list("id", flat=True))
        if not ids:
            return JsonResponse(
                {
                    "message": f"No unused {noun.lower()}s to remove",
                    "deleted": 0,
                    "ids": [],
                }
            )
        model.objects.filter(pk__in=ids).delete()
        record_activity(
            actor=request.user,
            source=ActivitySource.CELL,
            entity_type=entity,
            entity_id=0,
            entity_label=f"{len(ids)} unused {noun.lower()}s",
            field="",
            old_value=str(len(ids)),
            new_value="0",
            meta={
                "action": "delete_unused",
                "count": len(ids),
                "ids": ids[:200],
            },
        )
    plural = "" if len(ids) == 1 else "s"
    return JsonResponse(
        {
            "message": f"Removed {len(ids)} unused {noun.lower()}{plural}",
            "deleted": len(ids),
            "ids": ids,
        }
    )


UNUSED_MASTER_KINDS = (
    "agencies",
    "schemes",
    "blocks",
    "constituencies",
    "facilities",
    "districts",
)


def _purge_unused_master_items():
    deleted = {}
    for kind in UNUSED_MASTER_KINDS:
        spec = _master_kind_spec(kind)
        qs = _unused_master_qs(kind)
        if spec is None or qs is None:
            continue
        ids = list(qs.values_list("id", flat=True))
        if ids:
            spec[0].objects.filter(pk__in=ids).delete()
        deleted[kind] = len(ids)
    return deleted


def _delete_master_item(request, kind, pk):
    spec = _master_kind_spec(kind)
    if not spec:
        return _name_kind_error(kind)
    model, noun, entity, label_field = spec
    qs = model.objects.filter(pk=pk)
    if kind in {"blocks", "constituencies"}:
        qs = qs.select_related("district")
    obj = qs.first()
    if not obj:
        return JsonResponse({"error": f"{noun} not found"}, status=404)
    if kind == "districts":
        count = obj.projects.count()
        if not count:
            count = (
                Project.objects.filter(
                    Q(block__district=obj) | Q(constituency__district=obj)
                )
                .distinct()
                .count()
            )
    else:
        count = _master_project_count(kind, obj)
    if count:
        plural = "" if count == 1 else "s"
        return JsonResponse(
            {
                "error": (
                    f"This {noun.lower()} still has {count} project{plural}. "
                    "Move or delete those first."
                )
            },
            status=409,
        )
    label = getattr(obj, label_field)
    obj_id = obj.id
    obj.delete()
    record_activity(
        actor=request.user,
        source=ActivitySource.CELL,
        entity_type=entity,
        entity_id=obj_id,
        entity_label=label,
        field="",
        old_value=label,
        new_value="",
        meta={"action": "delete"},
    )
    return JsonResponse({"message": f"Removed unused {noun.lower()}", "id": obj_id})


def _update_master_item(request, kind, pk, body):
    name = _clean_name(body.get("name"))
    if kind == "districts":
        obj = District.objects.filter(pk=pk).first()
        if not obj:
            return JsonResponse({"error": "District not found"}, status=404)
        if not name:
            return JsonResponse({"error": "Name is required"}, status=400)
        if District.objects.exclude(pk=pk).filter(name_en__iexact=name).exists():
            return JsonResponse({"error": "That name is already in use"}, status=409)
        old_name, old_div, old_reg = obj.name_en, obj.division, obj.region
        obj.name_en = name
        obj.division = _clean_name(body.get("division", obj.division))
        obj.region = _clean_name(body.get("region", obj.region))
        obj.save(update_fields=["name_en", "division", "region", "updated_date"])
        _log_master_change(
            request, "district", obj, obj.name_en, "name", old_name, obj.name_en
        )
        _log_master_change(
            request, "district", obj, obj.name_en, "division", old_div, obj.division
        )
        _log_master_change(
            request, "district", obj, obj.name_en, "region", old_reg, obj.region
        )
        return JsonResponse({"item": _serialize_name_district(obj)})
    if kind == "agencies":
        obj = Agency.objects.filter(pk=pk).first()
        if not obj:
            return JsonResponse({"error": "Agency not found"}, status=404)
        if not name:
            return JsonResponse({"error": "Name is required"}, status=400)
        if Agency.objects.exclude(pk=pk).filter(name__iexact=name).exists():
            return JsonResponse({"error": "That name is already in use"}, status=409)
        old = obj.name
        obj.name = name
        obj.save(update_fields=["name", "updated_date"])
        _log_master_change(request, "agency", obj, obj.name, "name", old, obj.name)
        return JsonResponse({"item": _serialize_name_agency(obj)})
    if kind == "schemes":
        obj = Scheme.objects.filter(pk=pk).first()
        if not obj:
            return JsonResponse({"error": "Scheme not found"}, status=404)
        if not name:
            return JsonResponse({"error": "Name is required"}, status=400)
        code = (
            _clean_name(body.get("code", obj.code)).upper().replace(" ", "-")
            or obj.code
        )
        if Scheme.objects.exclude(pk=pk).filter(code__iexact=code).exists():
            return JsonResponse(
                {"error": "That scheme code already exists"}, status=409
            )
        old_name, old_code, old_report = obj.name_en, obj.code, obj.report_code
        obj.name_en = name
        obj.code = code[:32]
        obj.report_code = _clean_name(body.get("report_code", obj.report_code))[:8]
        obj.save(update_fields=["name_en", "code", "report_code", "updated_date"])
        _log_master_change(
            request, "scheme", obj, obj.name_en, "name", old_name, obj.name_en
        )
        _log_master_change(
            request, "scheme", obj, obj.name_en, "code", old_code, obj.code
        )
        _log_master_change(
            request,
            "scheme",
            obj,
            obj.name_en,
            "report_code",
            old_report,
            obj.report_code,
        )
        return JsonResponse({"item": _serialize_name_scheme(obj)})
    if kind in {"blocks", "constituencies"}:
        model = Block if kind == "blocks" else Constituency
        noun = "Block" if kind == "blocks" else "Vidhan Sabha"
        entity = "block" if kind == "blocks" else "constituency"
        serialize = (
            _serialize_name_block if kind == "blocks" else _serialize_name_constituency
        )
        obj = model.objects.select_related("district").filter(pk=pk).first()
        if not obj:
            return JsonResponse({"error": f"{noun} not found"}, status=404)
        if not name:
            return JsonResponse({"error": "Name is required"}, status=400)
        district = _lookup_district(body) or obj.district
        if not district:
            return JsonResponse({"error": "Choose a district"}, status=400)
        if (
            model.objects.exclude(pk=pk)
            .filter(district=district, name_en__iexact=name)
            .exists()
        ):
            return JsonResponse(
                {"error": f"That {noun.lower()} already exists"}, status=409
            )
        old_name, old_district = obj.name_en, obj.district_id
        obj.name_en = name
        obj.district = district
        obj.save(update_fields=["name_en", "district", "updated_date"])
        _log_master_change(
            request, entity, obj, obj.name_en, "name", old_name, obj.name_en
        )
        if old_district != district.id:
            _log_master_change(
                request,
                entity,
                obj,
                obj.name_en,
                "district",
                str(old_district),
                str(district.id),
            )
        return JsonResponse({"item": serialize(obj)})
    if kind == "facilities":
        obj = FacilityType.objects.filter(pk=pk).first()
        if not obj:
            return JsonResponse({"error": "Facility type not found"}, status=404)
        if not name:
            return JsonResponse({"error": "Name is required"}, status=400)
        code = (
            _clean_name(body.get("code", obj.code)).upper().replace(" ", "_")
            or obj.code
        )
        if FacilityType.objects.exclude(pk=pk).filter(code__iexact=code).exists():
            return JsonResponse(
                {"error": "That facility code already exists"}, status=409
            )
        old_name, old_code, old_class = obj.name_en, obj.code, obj.major_project_class
        obj.name_en = name
        obj.code = code[:40]
        obj.major_project_class = _clean_name(
            body.get("major_project_class", obj.major_project_class)
        )[:32]
        obj.save(
            update_fields=["name_en", "code", "major_project_class", "updated_date"]
        )
        _log_master_change(
            request, "facility_type", obj, obj.name_en, "name", old_name, obj.name_en
        )
        _log_master_change(
            request, "facility_type", obj, obj.name_en, "code", old_code, obj.code
        )
        _log_master_change(
            request,
            "facility_type",
            obj,
            obj.name_en,
            "major_project_class",
            old_class,
            obj.major_project_class,
        )
        return JsonResponse({"item": _serialize_name_facility(obj)})
    return _name_kind_error(kind)


def _admin_guard(request):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Authentication required"}, status=401)
    if not _is_reports_admin(request.user):
        return JsonResponse({"error": "Admin access required"}, status=403)
    return None


@csrf_exempt
@require_GET
def official_geo(request):
    return JsonResponse(official_geo_payload())


@csrf_exempt
def names_collection(request, kind):
    if request.method == "GET":
        items = _list_master_items(kind)
        if items is None:
            return _name_kind_error(kind)
        return JsonResponse({"items": items})
    if request.method == "POST":
        denied = _admin_guard(request)
        if denied:
            return denied
        return _create_master_item(request, kind, parse_request_body(request) or {})
    return method_not_allowed()


@csrf_exempt
@require_POST
def names_item(request, kind, pk):
    denied = _admin_guard(request)
    if denied:
        return denied
    return _update_master_item(request, kind, pk, parse_request_body(request) or {})


@csrf_exempt
@require_POST
def names_item_delete(request, kind, pk):
    denied = _admin_guard(request)
    if denied:
        return denied
    return _delete_master_item(request, kind, pk)


@csrf_exempt
@require_POST
def names_unused_delete(request, kind):
    denied = _admin_guard(request)
    if denied:
        return denied
    body = parse_request_body(request) or {}
    if str(body.get("confirm") or "").strip().upper() != "DELETE":
        return JsonResponse({"error": "Type DELETE to confirm"}, status=400)
    district_id = parse_int(body.get("district_id"))
    return _delete_unused_master_items(request, kind, district_id)


@csrf_exempt
@require_GET
def district_summary(request):
    qs = District.objects.annotate(**_status_counts()).order_by("name_en")
    districts = [
        _serialize_district_row(
            d.name_en,
            d.region,
            d.division,
            {
                "project_count": d.project_count,
                "in_progress": d.in_progress,
                "completed": d.completed,
                "not_started": d.not_started,
                "tender": d.tender,
                "held": d.held,
                "unknowns": d.unknowns,
                "land_issue": d.land_issue,
                "aa_rupees": d.aa_rupees,
            },
        )
        for d in qs
    ]
    unassigned_stats = Project.objects.filter(district__isnull=True).aggregate(
        project_count=Count("id"),
        in_progress=Count("id", filter=Q(status=ProjectStatus.IN_PROGRESS)),
        completed=Count(
            "id",
            filter=Q(status__in=[ProjectStatus.COMPLETED, ProjectStatus.HANDED_OVER]),
        ),
        not_started=Count("id", filter=Q(status=ProjectStatus.NOT_STARTED)),
        tender=Count(
            "id",
            filter=Q(
                status__in=[
                    ProjectStatus.IN_TENDER,
                    ProjectStatus.TENDER_FINALISED,
                    ProjectStatus.LOA_ISSUED,
                ]
            ),
        ),
        held=Count(
            "id",
            filter=Q(
                status__in=[
                    ProjectStatus.ON_HOLD,
                    ProjectStatus.TO_BE_DROPPED,
                    ProjectStatus.DROPPED,
                ]
            ),
        ),
        land_issue=Count("id", filter=Q(status=ProjectStatus.LAND_ISSUE)),
        unknowns=Count("id", filter=_unknown_status_q()),
        aa_rupees=Sum("aa_amount_rupees"),
    )
    unassigned = None
    if unassigned_stats["project_count"]:
        unassigned = _serialize_district_row("Unassigned", "", "", unassigned_stats)
    return JsonResponse(
        {
            "districts": districts,
            "unassigned": unassigned,
            "total_projects": Project.objects.count(),
        }
    )


@csrf_exempt
@require_GET
def filter_options(request):
    district = (request.GET.get("district") or "").strip()
    districts = [
        {
            "name": d["name_en"],
            "region": d["region"],
            "division": d["division"],
            "count": d["count"],
        }
        for d in District.objects.annotate(count=Count("projects"))
        .order_by("name_en")
        .values("name_en", "region", "division", "count")
    ]
    unassigned_count = Project.objects.filter(district__isnull=True).count()
    if unassigned_count:
        districts.append(
            {
                "name": "Unassigned",
                "region": "",
                "division": "",
                "count": unassigned_count,
            }
        )
    schemes = [
        {"code": s["code"], "name": s["name_en"], "count": s["count"]}
        for s in Scheme.objects.annotate(count=Count("projects"))
        .order_by("code")
        .values("code", "name_en", "count")
    ]
    statuses = [
        {
            "code": row["status"],
            "label": _status_label(row["status"]),
            "count": row["count"],
        }
        for row in Project.objects.exclude(status="")
        .values("status")
        .annotate(count=Count("id"))
        .order_by("status")
    ]
    facility_types = [
        {"code": f["code"], "count": f["count"]}
        for f in FacilityType.objects.annotate(count=Count("projects"))
        .filter(count__gt=0)
        .order_by("code")
        .values("code", "count")
    ]
    blocks_qs = Block.objects.annotate(count=Count("projects")).filter(count__gt=0)
    if district:
        blocks_qs = blocks_qs.filter(district__name_en__iexact=district)
    blocks = [
        {"name": b["name_en"], "district": b["district__name_en"], "count": b["count"]}
        for b in blocks_qs.order_by("name_en").values(
            "name_en", "district__name_en", "count"
        )[:300]
    ]
    regions = list(
        District.objects.exclude(region="")
        .order_by("region")
        .values_list("region", flat=True)
        .distinct()
    )
    return JsonResponse(
        {
            "districts": districts,
            "schemes": schemes,
            "statuses": statuses,
            "facility_types": facility_types,
            "blocks": blocks,
            "regions": regions,
        }
    )


@csrf_exempt
@require_GET
def project_list(request):
    qs = Project.objects.select_related(
        "district", "block", "scheme", "facility_type", "constituency"
    )
    qs = _filter_projects(qs, request)
    qs = _annotate_latest(qs)
    qs = _search_projects(qs, request)
    qs = _filter_excel_columns(qs, request)
    total = qs.count()
    qs = _sort_projects(qs, request)
    try:
        limit = parse_int(request.GET.get("limit")) or 50
    except (TypeError, ValueError):
        limit = 50
    try:
        offset = parse_int(request.GET.get("offset")) or 0
    except (TypeError, ValueError):
        offset = 0
    limit = min(max(limit, 1), 200)
    offset = max(offset, 0)
    page = list(qs[offset : offset + limit])
    return JsonResponse(
        {
            "count": total,
            "limit": limit,
            "offset": offset,
            "projects": [
                _serialize_project(p, sl_no=offset + i + 1, request=request)
                for i, p in enumerate(page)
            ],
        }
    )


def _facet_values(qs, field, formatter=None):
    values = []
    seen = set()
    for raw in qs.order_by(field).values_list(field, flat=True).distinct()[:400]:
        text = (
            formatter(raw) if formatter else ("" if raw is None else str(raw).strip())
        )
        if text in seen:
            continue
        seen.add(text)
        values.append(text)
    values.sort(key=lambda v: (v != "", v.lower()))
    return values


@csrf_exempt
@require_GET
def project_facets(request):
    qs = Project.objects.select_related("district", "block", "scheme", "constituency")
    district = (request.GET.get("district") or "").strip()
    if district:
        qs = _apply_district_filter(qs, district)
    qs = _annotate_latest(qs)
    fund_values = sorted(
        {
            FUND_LABELS.get(scheme.code, scheme.name_en or scheme.code)
            for scheme in Scheme.objects.filter(id__in=qs.values("scheme_id"))
        },
        key=str.lower,
    )
    return JsonResponse(
        {
            "district": _facet_values(qs, "district__name_en"),
            "constituency": _facet_values(qs, "constituency__name_en"),
            "block": _facet_values(qs, "block__name_en"),
            "location": _facet_values(qs, "location_text"),
            "project_name": _facet_values(qs, "project_name"),
            "description": _facet_values(qs, "description"),
            "project_group_name": _facet_values(qs, "project_group_name"),
            "project_letter_num": _facet_values(qs, "project_letter_num"),
            "fund": ([""] if qs.filter(scheme__isnull=True).exists() else [])
            + fund_values,
            "aa_amount": _facet_values(qs, "aa_amount_raw"),
            "aa_amount_comments": _facet_values(qs, "aa_amount_comments"),
            "revised_aa_amount": _facet_values(qs, "revised_aa_amount_raw"),
            "aa_amount_revision_date": _facet_values(
                qs, "aa_amount_revision_date", _iso_date
            ),
            "revised_aa_comments": _facet_values(qs, "revised_aa_comments"),
            "nit_publish_date": _facet_values(qs, "nit_publish_date_raw"),
            "nit_publish_comment": _facet_values(qs, "nit_publish_comment"),
            "tec_completed": _facet_values(qs, "tec_completed_raw"),
            "tec_completed_comment": _facet_values(qs, "tec_completed_comment"),
            "financial_complete": _facet_values(qs, "financial_complete_raw"),
            "financial_complete_comment": _facet_values(
                qs, "financial_complete_comment"
            ),
            "loa_issued": _facet_values(qs, "loa_issued_raw"),
            "loa_issued_file": _facet_values(qs, "loa_issued_file_name"),
            "loa_issued_note": _facet_values(qs, "loa_issued_note"),
            "agency": _facet_values(qs, "agency_name"),
            "agency_notes": _facet_values(qs, "agency_notes"),
            "agreement_amount": _facet_values(qs, "agreement_raw"),
            "agreement_amount_comments": _facet_values(
                qs, "agreement_amount_comments"
            ),
            "revised_amount": _facet_values(qs, "revised_raw"),
            "agreement_date": _facet_values(qs, "agreement_date_raw"),
            "work_order_date": _facet_values(qs, "work_order_date_raw"),
            "start_date": _facet_values(qs, "start_raw"),
            "duration_tentative": _facet_values(qs, "duration_tentative_raw"),
            "duration_actual": _facet_values(qs, "duration_actual_raw"),
            "completion_date": _facet_values(qs, "completion_raw"),
            "physical_pct": _facet_values(qs, "latest_physical", _fmt_pct),
            "financial_pct": _facet_values(qs, "latest_financial", _fmt_pct),
            "status_label": _status_label_facets(qs),
            "current_status": _facet_values(qs, "latest_status_text"),
            "remarks": _facet_values(qs, "latest_remarks"),
            "expected_completion": _facet_values(qs, "expected_completion_raw"),
            "created_date": _facet_values(qs, "created_date", _fmt_dt),
            "updated_date": _facet_values(qs, "updated_date", _fmt_dt),
        }
    )


def _active_contract(project: Project) -> Contract:
    contract = project.contracts.filter(is_active=True).first()
    if contract:
        return contract
    return Contract.objects.create(project=project)


def _active_snapshot(project: Project) -> ProgressSnapshot:
    snap = project.snapshots.order_by("-as_on_date", "-id").first()
    if snap:
        return snap
    as_on = datetime.now().date()
    return ProgressSnapshot.objects.create(project=project, as_on_date=as_on)


def _active_progression(project: Project) -> ProjectProgression:
    row = project.progressions.order_by("-report_date", "-id").first()
    if row:
        return row
    return ProjectProgression.objects.create(
        project=project, report_date=timezone.localdate()
    )


def _loaded_project(project_id):
    qs = _annotate_latest(
        Project.objects.filter(pk=project_id).select_related(
            "district", "block", "scheme", "facility_type", "constituency"
        )
    )
    return qs.first()


def _field_display(project: Project, field: str) -> str:
    loaded = _loaded_project(project.pk) or project
    data = _serialize_project(loaded)
    value = data.get(field)
    return "" if value is None else str(value)


class FieldEditError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def apply_project_field(project: Project, field: str, value: str) -> tuple[str, str]:
    old_display = _field_display(project, field)
    if field == "district":
        district = get_or_create_district(value, value) if value.strip() else None
        project.district = district
        retain_geo_names(project, district)
    elif field == "constituency":
        if not value.strip():
            project.constituency = None
        elif not project.district:
            raise FieldEditError("Set the district first")
        else:
            project.constituency = get_or_create_constituency(
                project.district, value[:255]
            )
    elif field == "block":
        if not value.strip():
            project.block = None
        elif not project.district:
            raise FieldEditError("Set the district first")
        else:
            project.block = get_or_create_block(project.district, value[:255])
    elif field == "location":
        project.location_text = value[:500]
    elif field == "project_group_name":
        project.project_group_name = value[:255]
    elif field == "project_name":
        if not value.strip():
            raise FieldEditError("Name of Project is required")
        project.project_name = value[:500]
    elif field == "description":
        project.description = value
    elif field == "project_letter_num":
        text = " ".join(value.split())[:80]
        project.project_letter_num = text or None
        if project.project_letter_num and (
            Project.objects.exclude(pk=project.pk)
            .filter(project_letter_num__iexact=project.project_letter_num)
            .exists()
        ):
            raise FieldEditError("Project Letter No. is already used", 409)
    elif field == "fund":
        if not value.strip():
            project.scheme = None
        else:
            project.scheme = get_or_create_scheme(value)
            if project.scheme is None:
                for code, label in FUND_LABELS.items():
                    if label.lower() == value.strip().lower():
                        project.scheme = get_or_create_scheme(code)
                        break
    elif field == "aa_amount":
        amount, _raw = parse_number(value)
        project.aa_amount_raw = value
        project.aa_amount_rupees = (
            (amount * CR_TO_RUPEES) if amount is not None else None
        )
    elif field == "aa_amount_comments":
        project.aa_amount_comments = value
    elif field == "revised_aa_amount":
        amount, _raw = parse_number(value)
        project.revised_aa_amount_raw = value
        project.revised_aa_amount_rupees = (
            (amount * CR_TO_RUPEES) if amount is not None else None
        )
    elif field == "aa_amount_revision_date":
        try:
            project.aa_amount_revision_date = (
                _parse_date(value.strip()) if value.strip() else None
            )
        except ValueError:
            raise FieldEditError("Enter a valid revised A.A. date")
    elif field == "revised_aa_comments":
        project.revised_aa_comments = value
    elif field == "nit_publish_date":
        project.nit_publish_date_raw = value[:255]
    elif field == "nit_publish_comment":
        project.nit_publish_comment = value
    elif field == "tec_completed":
        project.tec_completed_raw = value[:255]
    elif field == "tec_completed_comment":
        project.tec_completed_comment = value
    elif field == "financial_complete":
        project.financial_complete_raw = value[:255]
    elif field == "financial_complete_comment":
        project.financial_complete_comment = value
    elif field == "loa_issued":
        project.loa_issued_raw = value[:255]
    elif field == "loa_issued_note":
        project.loa_issued_note = value[:255]
    elif field == "duration_tentative":
        project.duration_tentative_raw = value[:80]
    elif field == "duration_actual":
        project.duration_actual_raw = value[:80]
    elif field == "expected_completion":
        project.expected_completion_raw = value[:255]
    elif field == "agency":
        contract = _active_contract(project)
        contract.agency = resolve_agency(value) if value.strip() else None
        contract.save()
    elif field == "agency_notes":
        contract = _active_contract(project)
        contract.agency_notes = value
        contract.save()
    elif field == "agreement_amount":
        contract = _active_contract(project)
        contract.agreement_amount_raw = value
        contract.is_package = "package" in value.lower()
        contract.save()
    elif field == "agreement_amount_comments":
        contract = _active_contract(project)
        contract.agreement_amount_comments = value
        contract.save()
    elif field == "revised_amount":
        contract = _active_contract(project)
        amount, _raw = parse_number(value)
        contract.revised_amount_raw = value
        contract.revised_amount_rupees = (
            (amount * CR_TO_RUPEES) if amount is not None else None
        )
        contract.save()
    elif field == "agreement_date":
        contract = _active_contract(project)
        contract.agreement_date_raw = value[:255]
        contract.save()
    elif field == "work_order_date":
        contract = _active_contract(project)
        contract.work_order_date_raw = value[:255]
        contract.save()
    elif field == "start_date":
        contract = _active_contract(project)
        contract.start_date_raw = value[:255]
        contract.save()
    elif field == "completion_date":
        contract = _active_contract(project)
        contract.scheduled_completion_raw = value[:255]
        contract.save()
    elif field in {"physical_pct", "financial_pct", "current_status", "remarks"}:
        snap = _active_snapshot(project)
        prog = _active_progression(project)
        if field == "physical_pct":
            amount, _raw = parse_number(value.replace("%", ""))
            snap.physical_pct = amount
            prog.physical_pct = amount
        elif field == "financial_pct":
            amount, _raw = parse_number(value.replace("%", ""))
            snap.financial_pct = amount
            prog.financial_pct = amount
        elif field == "current_status":
            snap.current_status_text = value
            prog.status_text = value
            coded = infer_status(value)
            snap.status = coded
            prog.status = coded
            project.status = coded
        else:
            snap.remarks_text = value
            prog.comments = value
        snap.save()
        prog.save()
    else:
        raise FieldEditError("Field cannot be edited")
    try:
        project.save()
    except IntegrityError:
        raise FieldEditError("Project Letter No. is already used", 409)
    return old_display, _field_display(project, field)


def _is_reports_admin(user) -> bool:
    return bool(
        user
        and user.is_authenticated
        and (getattr(user, "role", None) == AuthUser.Role.ADMIN or user.is_superuser)
    )


def _can_edit_progressions(user) -> bool:
    if _is_reports_admin(user):
        return True
    return bool(
        user
        and user.is_authenticated
        and getattr(user, "role", None) == AuthUser.Role.EDITOR
    )


def _is_current_month(value) -> bool:
    if not value:
        return False
    today = timezone.localdate()
    return value.year == today.year and value.month == today.month


def _engineer_month_error():
    return JsonResponse(
        {"error": ("Engineers can only add or edit reports for the current month")},
        status=403,
    )


def _deny_engineer_outside_month(user, *dates):
    if _is_reports_admin(user):
        return None
    if not _can_edit_progressions(user):
        return JsonResponse({"error": "Engineer or admin access required"}, status=403)
    if any(not _is_current_month(value) for value in dates if value is not None):
        return _engineer_month_error()
    return None


def _log_project_cell(
    request,
    project: Project,
    field: str,
    old_display: str,
    new_display: str,
    sl_no=None,
):
    district_name = ""
    if project.district_id:
        district_name = project.district.name_en if project.district else ""
    meta = {"district": district_name}
    if sl_no is not None and sl_no != "":
        meta["sl_no"] = sl_no
    record_activity(
        actor=request.user,
        source=ActivitySource.CELL,
        entity_type="project",
        entity_id=project.id,
        entity_label=project.project_name,
        field=field,
        old_value=old_display,
        new_value=new_display,
        meta=meta,
    )


@login_required
@csrf_exempt
@require_POST
def project_update(request, project_id):
    if not _is_reports_admin(request.user):
        return JsonResponse({"error": "Admin access required"}, status=403)
    project = (
        Project.objects.filter(pk=project_id)
        .select_related("district", "block", "scheme", "constituency")
        .first()
    )
    if not project:
        return JsonResponse({"error": "Project not found"}, status=404)
    body = parse_request_body(request) or {}
    field = (body.get("field") or "").strip()
    value = "" if body.get("value") is None else str(body.get("value"))
    try:
        old_display, new_display = apply_project_field(project, field, value)
    except FieldEditError as exc:
        return JsonResponse({"error": exc.message}, status=exc.status)
    _log_project_cell(
        request, project, field, old_display, new_display, sl_no=body.get("sl_no")
    )
    updated = _loaded_project(project.id)
    return JsonResponse(
        {
            "project": _serialize_project(
                updated, sl_no=body.get("sl_no"), request=request
            )
        }
    )


def _assign_natural_key(project: Project):
    district_name = project.district.name_en if project.district else ""
    block_name = project.block.name_en if project.block else ""
    key = "|".join(
        [
            slug(district_name),
            slug(block_name),
            slug(project.location_text),
            slug(project.project_name),
        ]
    )[:512]
    existing = (
        Project.objects.filter(natural_key=key)
        .exclude(pk=project.pk)
        .order_by("-natural_key_collision_seq")
        .first()
    )
    project.natural_key = key
    project.natural_key_collision_seq = (
        existing.natural_key_collision_seq + 1 if existing else 0
    )


@login_required
@csrf_exempt
@require_POST
def project_create(request):
    if not _is_reports_admin(request.user):
        return JsonResponse({"error": "Admin access required"}, status=403)
    body = parse_request_body(request) or {}
    project_name = str(body.get("project_name") or "").strip()
    if not project_name:
        return JsonResponse({"error": "Name of Project is required"}, status=400)
    district_name = str(body.get("district") or "").strip()
    if not district_name:
        return JsonResponse({"error": "District Name is required"}, status=400)
    try:
        with transaction.atomic():
            project = Project.objects.create(
                project_name=project_name[:500],
                natural_key=f"manual|{uuid4().hex}",
                source_file="manual",
                source_sheet="Master Data",
            )
            for field in CREATE_FIELDS:
                raw = body.get(field)
                if raw is None:
                    continue
                text = str(raw)
                if field not in {"district", "project_name"} and not text.strip():
                    continue
                apply_project_field(project, field, text)
            project.refresh_from_db()
            if (project.revised_aa_amount_raw or "").strip() and not (
                project.revised_aa_comments or ""
            ).strip():
                raise FieldEditError(
                    "Revised A.A. comments are required when a revised amount is entered"
                )
            facility_code, major = classify_facility(
                project.project_name, project.location_text or ""
            )
            facility = FacilityType.objects.filter(code=facility_code).first()
            project.facility_type = facility
            project.major_project_class = major or (
                facility.major_project_class if facility else ""
            )
            if str(body.get("aa_amount") or "").strip():
                project.aa_unit_as_entered = AmountUnit.CR
            status_text = str(body.get("current_status") or "").strip()
            if status_text:
                project.status = infer_status(status_text)
            _assign_natural_key(project)
            project.save()
            record_activity(
                actor=request.user,
                source=ActivitySource.CELL,
                entity_type="project",
                entity_id=project.id,
                entity_label=project.project_name,
                field="project_name",
                old_value="",
                new_value=project.project_name,
                meta={
                    "action": "create",
                    "district": project.district.name_en if project.district else "",
                },
            )
    except FieldEditError as exc:
        return JsonResponse({"error": exc.message}, status=exc.status)
    updated = _loaded_project(project.id)
    return JsonResponse(
        {"project": _serialize_project(updated, request=request)}, status=201
    )


def _delete_project_uploads(project: Project):
    if project.loa_issued_file:
        try:
            project.loa_issued_file.delete(save=False)
        except OSError:
            pass
    for progression in project.progressions.all():
        for photo in progression.photos.all():
            if photo.image:
                try:
                    photo.image.delete(save=False)
                except OSError:
                    pass
        for item in progression.files.all():
            if item.file:
                try:
                    item.file.delete(save=False)
                except OSError:
                    pass
    for row in project.financial_reports.all():
        if row.bill_proof:
            try:
                row.bill_proof.delete(save=False)
            except OSError:
                pass


@login_required
@csrf_exempt
@require_POST
def project_delete(request, project_id):
    if not _is_reports_admin(request.user):
        return JsonResponse({"error": "Admin access required"}, status=403)
    body = parse_request_body(request) or {}
    if str(body.get("confirm") or "").strip().upper() != "DELETE":
        return JsonResponse(
            {"error": "Type DELETE to confirm removing this project"}, status=400
        )
    project = (
        Project.objects.filter(pk=project_id)
        .select_related("district")
        .prefetch_related(
            "progressions__photos", "progressions__files", "financial_reports"
        )
        .first()
    )
    if not project:
        return JsonResponse({"error": "Project not found"}, status=404)
    label = project.project_name
    district = project.district.name_en if project.district else ""
    with transaction.atomic():
        _delete_project_uploads(project)
        project.delete()
        record_activity(
            actor=request.user,
            source=ActivitySource.CELL,
            entity_type="project",
            entity_id=project_id,
            entity_label=label,
            field="",
            old_value=label,
            new_value="",
            meta={"action": "delete", "district": district},
        )
    return JsonResponse({"message": f"Removed {label}", "id": project_id})


@login_required
@csrf_exempt
@require_POST
def project_loa_file(request, project_id):
    if not _is_reports_admin(request.user):
        return JsonResponse({"error": "Admin access required"}, status=403)
    project = Project.objects.filter(pk=project_id).first()
    if not project:
        return JsonResponse({"error": "Project not found"}, status=404)
    upload = request.FILES.get("file")
    if not upload:
        return JsonResponse({"error": "Choose a LoA file to upload"}, status=400)
    if getattr(upload, "size", 0) and upload.size > PROGRESSION_UPLOAD_MAX:
        return JsonResponse({"error": "File must be 10 MB or smaller"}, status=400)
    ext = Path(upload.name or "").suffix.lower()
    if ext and ext not in PROGRESSION_FILE_EXTS:
        return JsonResponse(
            {"error": "LoA file must be PDF, Office, CSV, ZIP or text"},
            status=400,
        )
    old_name = _loa_file_name(project)
    if project.loa_issued_file:
        try:
            project.loa_issued_file.delete(save=False)
        except OSError:
            pass
    project.loa_issued_file = upload
    project.loa_issued_file_name = (upload.name or "")[:255]
    project.save(
        update_fields=["loa_issued_file", "loa_issued_file_name", "updated_date"]
    )
    updated = _loaded_project(project.id)
    _log_project_cell(
        request,
        project,
        "loa_issued_file",
        old_name,
        _loa_file_name(project),
    )
    return JsonResponse({"project": _serialize_project(updated, request=request)})


@login_required
@csrf_exempt
@require_POST
def project_loa_file_delete(request, project_id):
    if not _is_reports_admin(request.user):
        return JsonResponse({"error": "Admin access required"}, status=403)
    project = Project.objects.filter(pk=project_id).first()
    if not project:
        return JsonResponse({"error": "Project not found"}, status=404)
    old_name = _loa_file_name(project)
    if project.loa_issued_file:
        try:
            project.loa_issued_file.delete(save=False)
        except OSError:
            pass
    project.loa_issued_file = ""
    project.loa_issued_file_name = ""
    project.save(
        update_fields=["loa_issued_file", "loa_issued_file_name", "updated_date"]
    )
    updated = _loaded_project(project.id)
    _log_project_cell(request, project, "loa_issued_file", old_name, "")
    return JsonResponse({"project": _serialize_project(updated, request=request)})


@login_required
@csrf_exempt
@require_GET
def activity_list(request):
    qs = ActivityEvent.objects.select_related("actor")
    source = (request.GET.get("source") or "").strip()
    if source:
        qs = qs.filter(source=source)
    field = (request.GET.get("field") or "").strip()
    if field:
        qs = qs.filter(field=field)
    actor_id = None
    try:
        actor_id = parse_int(request.GET.get("actor_id"))
    except (TypeError, ValueError):
        actor_id = None
    if actor_id:
        qs = qs.filter(actor_id=actor_id)
    project_id = None
    try:
        project_id = parse_int(request.GET.get("project_id"))
    except (TypeError, ValueError):
        project_id = None
    if project_id:
        qs = qs.filter(entity_type="project", entity_id=project_id)
    date_from = None
    raw_from = (request.GET.get("from") or "").strip()
    if raw_from:
        try:
            date_from = _parse_date(raw_from)
        except ValueError:
            date_from = None
    if date_from:
        qs = qs.filter(created_date__date__gte=date_from)
    date_to = None
    raw_to = (request.GET.get("to") or "").strip()
    if raw_to:
        try:
            date_to = _parse_date(raw_to)
        except ValueError:
            date_to = None
    if date_to:
        qs = qs.filter(created_date__date__lte=date_to)
    q = (request.GET.get("q") or "").strip()
    if q:
        qs = qs.annotate(
            actor_full_name=Trim(
                Concat(
                    "actor__first_name",
                    Value(" "),
                    "actor__last_name",
                    output_field=CharField(),
                )
            )
        ).filter(
            Q(entity_label__icontains=q)
            | Q(old_value__icontains=q)
            | Q(new_value__icontains=q)
            | Q(field__icontains=q)
            | Q(actor__username__icontains=q)
            | Q(actor__email__icontains=q)
            | Q(actor__first_name__icontains=q)
            | Q(actor__last_name__icontains=q)
            | Q(actor_full_name__icontains=q)
        )
    qs = qs.annotate(
        undone=Exists(ActivityEvent.objects.filter(parent_event_id=OuterRef("pk"))),
        project_exists=Exists(Project.objects.filter(pk=OuterRef("entity_id"))),
    )
    total = qs.count()
    try:
        limit = parse_int(request.GET.get("limit")) or 50
    except (TypeError, ValueError):
        limit = 50
    try:
        offset = parse_int(request.GET.get("offset")) or 0
    except (TypeError, ValueError):
        offset = 0
    limit = min(max(limit, 1), 200)
    offset = max(offset, 0)
    is_admin = _is_reports_admin(request.user)
    events = []
    for event in qs[offset : offset + limit]:
        undone = bool(event.undone)
        can_undo = (
            is_admin
            and event.source == ActivitySource.CELL
            and bool(event.field)
            and event.entity_type == "project"
            and not undone
            and (event.meta or {}).get("action") != "create"
            and bool(event.project_exists)
        )
        events.append(serialize_activity_event(event, undone=undone, can_undo=can_undo))
    actors = [
        {
            "id": user.id,
            "name": user.get_full_name() or user.username,
        }
        for user in AuthUser.objects.filter(rg_activity_events__isnull=False)
        .distinct()
        .order_by("username")
    ]
    return JsonResponse(
        {
            "count": total,
            "limit": limit,
            "offset": offset,
            "events": events,
            "fields": [
                {"key": key, "label": label} for key, label in FIELD_LABELS.items()
            ],
            "actors": actors,
        }
    )


@login_required
@csrf_exempt
@require_POST
def activity_undo(request, event_id):
    if not _is_reports_admin(request.user):
        return JsonResponse({"error": "Admin access required"}, status=403)
    with transaction.atomic():
        event = (
            ActivityEvent.objects.select_for_update()
            .select_related("actor")
            .filter(pk=event_id)
            .first()
        )
        if not event:
            return JsonResponse({"error": "Activity not found"}, status=404)
        if (
            event.source != ActivitySource.CELL
            or not event.field
            or event.entity_type != "project"
            or (event.meta or {}).get("action") == "create"
        ):
            return JsonResponse({"error": "This change cannot be undone"}, status=400)
        if event.reversals.exists():
            return JsonResponse({"error": "This change was already undone"}, status=409)
        project = (
            Project.objects.select_related(
                "district", "block", "scheme", "constituency"
            )
            .filter(pk=event.entity_id)
            .first()
        )
        if not project:
            return JsonResponse({"error": "Project no longer exists"}, status=404)
        live = _field_display(project, event.field)
        if live != event.new_value:
            return JsonResponse(
                {"error": "This cell was changed again. Undo skipped."},
                status=409,
            )
        try:
            old_display, new_display = apply_project_field(
                project, event.field, event.old_value
            )
        except FieldEditError as exc:
            return JsonResponse({"error": exc.message}, status=exc.status)
        undo_event = record_activity(
            actor=request.user,
            source=ActivitySource.UNDO,
            entity_type="project",
            entity_id=project.id,
            entity_label=project.project_name,
            field=event.field,
            old_value=old_display,
            new_value=new_display,
            meta={"undone_event_id": event.id},
            parent_event=event,
        )
    return JsonResponse(
        {
            "message": "Change undone",
            "event": serialize_activity_event(undo_event, undone=False, can_undo=False),
        }
    )


def _ingest_batches_payload(limit=200):
    qs = (
        ImportBatch.objects.select_related("imported_by")
        .defer("parsed_rows")
        .order_by("-id")
    )
    total = qs.count()
    return {
        "count": total,
        "batches": [_serialize_batch(batch) for batch in qs[:limit]],
    }


@login_required
@csrf_exempt
def ingest_upload(request):
    if request.method == "GET":
        return JsonResponse(_ingest_batches_payload())
    if request.method != "POST":
        return method_not_allowed()
    upload = request.FILES.get("file")
    if not upload:
        return JsonResponse({"error": "file is required"}, status=400)
    suffix = Path(upload.name).suffix or ".xlsx"
    with NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        for chunk in upload.chunks():
            tmp.write(chunk)
        tmp_path = Path(tmp.name)
    try:
        as_on = _parse_date(request.POST.get("as_on_date"))
        if not as_on:
            return JsonResponse(
                {"error": "as_on_date (YYYY-MM-DD) is required"}, status=400
            )
        mapping = inspect_workbook_mapping(tmp_path)
        parsed = parse_district_wise(
            tmp_path, column_map=mapping.get("suggested_map") or None
        )
        batch = create_import_batch(
            path=tmp_path,
            as_on_date=as_on,
            user=request.user,
            parsed_rows=parsed,
            source_filename=upload.name,
            column_map=mapping.get("suggested_map") or {},
        )
    finally:
        tmp_path.unlink(missing_ok=True)
    return JsonResponse(
        {
            "message": "Import parsed",
            "batch": _serialize_batch(batch),
            **_ingest_preview(batch),
        },
        status=201,
    )


@login_required
@require_GET
def ingest_template(request):
    filename = excel_filename("Import sample")
    response = HttpResponse(
        build_import_template_bytes(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@csrf_exempt
@require_POST
def ingest_clear(request):
    denied = _admin_guard(request)
    if denied:
        return denied
    body = parse_request_body(request) or {}
    if str(body.get("confirm") or "").strip().upper() != "DELETE":
        return JsonResponse(
            {"error": "Type DELETE to confirm clearing the register"}, status=400
        )
    with transaction.atomic():
        counts = {
            "projects": Project.objects.count(),
            "contracts": Contract.objects.count(),
            "snapshots": ProgressSnapshot.objects.count(),
            "progressions": ProjectProgression.objects.count(),
            "financial_reports": FinancialReport.objects.count(),
            "financial_forecasts": FinancialForecast.objects.count(),
            "batches": ImportBatch.objects.count(),
            "runs": ReportRun.objects.count(),
            "events": ActivityEvent.objects.count(),
        }
        for photo in ProgressionPhoto.objects.exclude(image=""):
            try:
                photo.image.delete(save=False)
            except OSError:
                pass
        for item in ProgressionFile.objects.exclude(file=""):
            try:
                item.file.delete(save=False)
            except OSError:
                pass
        for run in ReportRun.objects.exclude(output_file=""):
            try:
                run.output_file.delete(save=False)
            except OSError:
                pass
        for project in Project.objects.exclude(loa_issued_file=""):
            try:
                project.loa_issued_file.delete(save=False)
            except OSError:
                pass
        for row in FinancialReport.objects.exclude(bill_proof=""):
            try:
                row.bill_proof.delete(save=False)
            except OSError:
                pass
        Project.objects.all().delete()
        FinancialReport.objects.all().delete()
        ReportRun.objects.all().delete()
        unused_masters = _purge_unused_master_items()
        record_activity(
            actor=request.user,
            source=ActivitySource.IMPORT,
            entity_type="register",
            entity_id=1,
            entity_label="Project metadata",
            field="",
            old_value=str(counts["projects"]),
            new_value="0",
            meta={"action": "clear", **counts, "unused_masters": unused_masters},
        )
    return JsonResponse(
        {
            "message": f"Cleared {counts['projects']} projects from Project metadata",
            **counts,
            "unused_masters": unused_masters,
        }
    )


@login_required
@csrf_exempt
@require_GET
def cleanup_profile(request):
    column = (request.GET.get("column") or "").strip()
    if not column:
        return JsonResponse({"columns": cleanup_columns()})
    try:
        return JsonResponse(column_profile(column))
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)


@login_required
@csrf_exempt
@require_POST
def cleanup_merge(request):
    if not _is_reports_admin(request.user):
        return JsonResponse({"error": "Admin access required"}, status=403)
    body = parse_request_body(request) or {}
    try:
        result = merge_column(
            body.get("column") or "",
            body.get("from_value") or "",
            body.get("to_value") if body.get("to_value") is not None else "",
            user=request.user,
        )
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse({"message": merge_message(result), **result})


@login_required
@csrf_exempt
@require_GET
def ingest_batch_detail(request, batch_id):
    batch = (
        ImportBatch.objects.select_related("imported_by")
        .defer("parsed_rows")
        .filter(pk=batch_id)
        .first()
    )
    if not batch:
        return JsonResponse({"error": "Batch not found"}, status=404)
    return JsonResponse({"batch": _serialize_batch(batch), **_ingest_preview(batch)})


@login_required
@csrf_exempt
@require_POST
def ingest_remap(request, batch_id):
    batch = (
        ImportBatch.objects.select_related("imported_by")
        .defer("parsed_rows")
        .filter(pk=batch_id)
        .first()
    )
    if not batch:
        return JsonResponse({"error": "Batch not found"}, status=404)
    body = parse_request_body(request) or {}
    column_map = body.get("column_map") or {}
    if not isinstance(column_map, dict):
        return JsonResponse({"error": "column_map must be an object"}, status=400)
    try:
        batch = remap_import_batch(batch, column_map)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse(
        {
            "message": "Column mapping applied",
            "batch": _serialize_batch(batch),
            **_ingest_preview(batch),
        }
    )


@login_required
@csrf_exempt
@require_POST
def ingest_apply(request, batch_id):
    batch = (
        ImportBatch.objects.select_related("imported_by")
        .defer("parsed_rows")
        .filter(pk=batch_id)
        .first()
    )
    if not batch:
        return JsonResponse({"error": "Batch not found"}, status=404)
    if batch.status == ImportBatchStatus.REJECTED:
        return JsonResponse(
            {"error": "Batch was rejected", "batch": _serialize_batch(batch)},
            status=400,
        )
    try:
        result = apply_import_batch(batch, time_budget=APPLY_REQUEST_BUDGET_SECONDS)
    except Exception as exc:
        batch.refresh_from_db(
            fields=[
                "status",
                "processed_count",
                "created_count",
                "updated_count",
                "snapshot_count",
                "skipped_count",
                "error_message",
                "row_count",
            ]
        )
        return JsonResponse(
            {"error": str(exc), "batch": _serialize_batch(batch), "done": False},
            status=500,
        )
    batch.refresh_from_db(
        fields=[
            "status",
            "processed_count",
            "created_count",
            "updated_count",
            "snapshot_count",
            "skipped_count",
            "error_message",
            "row_count",
        ]
    )
    done = bool(result.get("done")) or batch.status == ImportBatchStatus.APPLIED
    return JsonResponse(
        {
            "message": "Batch applied" if done else "Apply in progress",
            "done": done,
            "batch": _serialize_batch(batch),
            **result,
        }
    )


@csrf_exempt
@require_GET
def report_preview(request, code):
    code = (code or "").upper()
    as_on = _parse_date(request.GET.get("as_on_date"))
    try:
        return JsonResponse(build_report_preview(code, as_on))
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)


MASTER_EXPORT_COLUMNS = [
    ("district", "District Name"),
    ("constituency", "Vidhan Sabha"),
    ("block", "Block"),
    ("location", "Location"),
    ("fund", "Source of Fund"),
    ("project_group_name", "Project Group"),
    ("project_name", "Name of Project"),
    ("description", "Description"),
    ("project_letter_num", "Project Letter No."),
    ("aa_amount", "A. A Amount (Cr)"),
    ("aa_amount_comments", "A.A. Amount Comments"),
    ("revised_aa_amount", "Revised A.A. Amount (In Cr.)"),
    ("aa_amount_revision_date", "Revised A.A. Date"),
    ("revised_aa_comments", "Revised A.A. Comments"),
    ("nit_publish_date", "NIT Publish Date"),
    ("nit_publish_comment", "NIT Comments"),
    ("tec_completed", "TEC Completed"),
    ("tec_completed_comment", "TEC Comments"),
    ("financial_complete", "Financial Complete"),
    ("financial_complete_comment", "Financial Complete Comments"),
    ("loa_issued", "LoA Issued"),
    ("loa_issued_file", "LoA File"),
    ("loa_issued_note", "LoA (Yes / No / comments)"),
    ("agency", "Name of Agency"),
    ("agency_notes", "Agency Notes"),
    ("agreement_amount", "Agreement Amount (Cr.)"),
    ("agreement_amount_comments", "Agreement Amount Comments"),
    ("revised_amount", "Revised Amount (In Cr.)"),
    ("agreement_date", "Agreement Date"),
    ("work_order_date", "Work Order Date"),
    ("start_date", "Date of Start"),
    ("duration_tentative", "Tentative Duration (Months)"),
    ("duration_actual", "Actual Duration (Months)"),
    ("completion_date", "Date of Completion"),
    ("physical_pct", "Physical (%) Progress"),
    ("financial_pct", "Financial (%) Progress"),
    ("status_label", "Status"),
    ("current_status", "Current Status"),
    ("remarks", "Remarks"),
    ("expected_completion", "Expected date of Completion"),
]

_FILTER_BLANK = "__blank__"
_FILTER_SEP = "||"


def _xlsx_response(headers, rows, filename, sheet_name="Filtered"):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = (sheet_name or "Filtered")[:31]
    for col, (_key, label) in enumerate(headers, 1):
        cell = sheet.cell(1, col, label)
        _header_style(cell)
        sheet.column_dimensions[get_column_letter(col)].width = 18
    for row_index, row in enumerate(rows, 2):
        for col, (key, _label) in enumerate(headers, 1):
            value = row.get(key, "") if isinstance(row, dict) else ""
            if value is None:
                value = ""
            cell = sheet.cell(row_index, col, value)
            _data_style(cell)
    last_col = get_column_letter(max(1, len(headers)))
    sheet.auto_filter.ref = f"A1:{last_col}{max(1, 1 + len(rows))}"
    sheet.freeze_panes = "A2"
    buffer = BytesIO()
    workbook.save(buffer)
    response = HttpResponse(
        buffer.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def _preview_cell(row, key):
    value = row.get(key) if isinstance(row, dict) else None
    return "" if value is None else str(value)


def _preview_sort_key(row, key):
    text = _preview_cell(row, key)
    amount, _raw = parse_number(text)
    if amount is not None:
        return (0, float(amount))
    parsed = parse_date(text)
    if parsed is not None:
        return (1, parsed.isoformat())
    return (2, text.lower())


def _filter_preview_rows(rows, sheet, filters, sort_key, direction):
    if sheet:
        rows = [row for row in rows if row.get("sheet_code") == sheet]
    for key, raw in (filters or {}).items():
        if not raw or key == "sl_no":
            continue
        allowed = set(str(raw).split(_FILTER_SEP))
        filtered = []
        for row in rows:
            value = _preview_cell(row, key)
            encoded = _FILTER_BLANK if value == "" else value
            if encoded in allowed:
                filtered.append(row)
        rows = filtered
    if sort_key and sort_key != "sl_no":
        rows = sorted(
            rows,
            key=lambda row: _preview_sort_key(row, sort_key),
            reverse=(direction or "asc") == "desc",
        )
    numbered = []
    for index, row in enumerate(rows, 1):
        item = dict(row)
        if "sl_no" in item:
            item["sl_no"] = index
        numbered.append(item)
    return numbered


@login_required
@csrf_exempt
@require_GET
def project_export(request):
    qs = Project.objects.select_related(
        "district", "block", "scheme", "facility_type", "constituency"
    )
    qs = _filter_projects(qs, request)
    qs = _annotate_latest(qs)
    qs = _search_projects(qs, request)
    qs = _filter_excel_columns(qs, request)
    qs = _sort_projects(qs, request)
    rows = [_serialize_project(project) for project in qs]
    as_on = (
        ProjectProgression.objects.order_by("-report_date")
        .values_list("report_date", flat=True)
        .first()
        or ProgressSnapshot.objects.order_by("-as_on_date")
        .values_list("as_on_date", flat=True)
        .first()
    )
    return _xlsx_response(
        MASTER_EXPORT_COLUMNS,
        rows,
        excel_filename("Project metadata", as_on),
        "Project metadata",
    )


@login_required
@csrf_exempt
@require_POST
def preview_export(request, code):
    code = (code or "").upper()
    payload = parse_request_body(request) or {}
    as_on = _parse_date(payload.get("as_on_date"))
    try:
        preview = build_report_preview(code, as_on)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    sheet = (payload.get("sheet") or "").strip()
    rows = _filter_preview_rows(
        preview.get("rows") or [],
        sheet,
        payload.get("filters") or {},
        payload.get("sort") or "",
        payload.get("dir") or "asc",
    )
    columns = list(preview.get("columns") or [])
    if sheet:
        meta = next(
            (item for item in preview.get("sheets") or [] if item.get("code") == sheet),
            None,
        )
        if meta and not meta.get("has_cost", True) and preview.get("count_columns"):
            columns = list(preview["count_columns"])
    if not sheet and preview.get("sheet_axis") == "class":
        columns = [{"key": "sheet_name", "label": "Sheet"}, *columns]
    columns = [
        col
        for col in columns
        if col.get("key") not in {"created_date", "updated_date", "sl_no"}
    ]
    headers = [(col["key"], col["label"]) for col in columns]
    sheet_name = sheet or code
    return _xlsx_response(headers, rows, excel_filename(code, as_on), sheet_name)


@login_required
@csrf_exempt
@require_GET
def interactive_meta_view(request):
    return JsonResponse(interactive_meta())


def _interactive_payload(request):
    payload = parse_request_body(request) or {}
    as_on = _parse_date(payload.get("as_on_date"))
    preview = build_interactive_preview(
        payload.get("sheet_by"),
        payload.get("columns") or [],
        as_on,
        payload.get("setup_filters"),
    )
    return payload, as_on, preview


@login_required
@csrf_exempt
@require_POST
def interactive_setup(request):
    payload = parse_request_body(request) or {}
    as_on = _parse_date(payload.get("as_on_date"))
    try:
        return JsonResponse(
            build_interactive_setup(
                payload.get("sheet_by"),
                as_on,
                payload.get("setup_filters"),
            )
        )
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)


@login_required
@csrf_exempt
@require_POST
def interactive_preview(request):
    try:
        _payload, _as_on, preview = _interactive_payload(request)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse(preview)


@login_required
@csrf_exempt
@require_POST
def interactive_export(request):
    try:
        payload, as_on, preview = _interactive_payload(request)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    sheet = (payload.get("sheet") or "").strip()
    rows = _filter_preview_rows(
        preview.get("rows") or [],
        sheet,
        payload.get("filters") or {},
        payload.get("sort") or "",
        payload.get("dir") or "asc",
    )
    return interactive_export_response(
        preview,
        rows,
        as_on,
        current_sheet=sheet,
    )


def _serialize_preset_row(row):
    item = serialize_preset(row)
    item["created_date"] = _fmt_dt(row.created_date)
    item["updated_date"] = _fmt_dt(row.updated_date)
    return item


@login_required
@csrf_exempt
def interactive_presets(request):
    if request.method == "GET":
        rows = InteractivePreset.objects.select_related("created_by")
        return JsonResponse({"items": [_serialize_preset_row(row) for row in rows]})
    if request.method != "POST":
        return method_not_allowed()
    payload = parse_request_body(request) or {}
    try:
        fields = preset_config_from_payload(payload)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    row = InteractivePreset.objects.create(created_by=request.user, **fields)
    return JsonResponse(
        {"item": _serialize_preset_row(row)},
        status=201,
    )


def _preset_or_404(preset_id):
    try:
        return InteractivePreset.objects.select_related("created_by").get(pk=preset_id)
    except InteractivePreset.DoesNotExist:
        return None


@login_required
@csrf_exempt
@require_POST
def interactive_preset_item(request, preset_id):
    row = _preset_or_404(preset_id)
    if row is None:
        return JsonResponse({"error": "Saved report not found."}, status=404)
    payload = parse_request_body(request) or {}
    try:
        fields = preset_config_from_payload(payload)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    for key, value in fields.items():
        setattr(row, key, value)
    row.save()
    return JsonResponse({"item": _serialize_preset_row(row)})


@login_required
@csrf_exempt
@require_POST
def interactive_preset_delete(request, preset_id):
    row = _preset_or_404(preset_id)
    if row is None:
        return JsonResponse({"error": "Saved report not found."}, status=404)
    row.delete()
    return JsonResponse({"message": "Saved report removed.", "id": preset_id})


@login_required
@csrf_exempt
def generate(request):
    if request.method != "POST":
        return method_not_allowed()
    payload = parse_request_body(request) or {}
    code = (payload.get("code") or "").upper()
    as_on = _parse_date(payload.get("as_on_date"))
    if code not in {r["code"] for r in REPORTS}:
        return JsonResponse({"error": "Unknown report code"}, status=400)
    if not as_on:
        return JsonResponse(
            {"error": "as_on_date (YYYY-MM-DD) is required"}, status=400
        )
    try:
        run = generate_report(code, as_on, request.user)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse(
        {
            "message": f"{code} generated",
            "run": {
                "id": run.id,
                "code": run.code,
                "as_on_date": run.as_on_date.isoformat(),
                "row_count": run.row_count,
                "download_url": f"/api/app/report-gen/runs/{run.id}/download/",
            },
        },
        status=201,
    )


@csrf_exempt
@require_GET
def run_list(request):
    runs = [
        {
            "id": r.id,
            "code": r.code,
            "as_on_date": r.as_on_date.isoformat(),
            "row_count": r.row_count,
            "created_date": r.created_date.isoformat() if r.created_date else None,
            "download_url": f"/api/app/report-gen/runs/{r.id}/download/",
        }
        for r in ReportRun.objects.all()[:50]
    ]
    return JsonResponse({"runs": runs})


@login_required
@csrf_exempt
@require_GET
def run_download(request, run_id):
    run = ReportRun.objects.filter(pk=run_id).first()
    if not run or not run.output_file:
        return JsonResponse({"error": "File not found"}, status=404)
    return FileResponse(
        run.output_file.open("rb"),
        as_attachment=True,
        filename=excel_filename(run.code, run.as_on_date),
    )


PROGRESSION_PHOTO_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/gif",
    "image/jpg",
}
PROGRESSION_PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
PROGRESSION_FILE_EXTS = {
    ".pdf",
    ".xlsx",
    ".xls",
    ".doc",
    ".docx",
    ".csv",
    ".zip",
    ".txt",
    ".ppt",
    ".pptx",
}
PROGRESSION_UPLOAD_MAX = 10 * 1024 * 1024


def _media_abs(request, field):
    if not field:
        return ""
    try:
        url = field.url
    except ValueError:
        return ""
    return request.build_absolute_uri(url)


def _serialize_progression_photo(request, photo: ProgressionPhoto):
    return {
        "id": photo.id,
        "url": _media_abs(request, photo.image),
        "caption": photo.caption,
        "original_name": photo.original_name,
    }


def _serialize_progression_file(request, item: ProgressionFile):
    return {
        "id": item.id,
        "url": _media_abs(request, item.file),
        "original_name": item.original_name or Path(item.file.name).name,
    }


def _serialize_progression(request, row: ProjectProgression):
    actor = ""
    if row.created_by_id and row.created_by:
        actor = row.created_by.get_full_name() or row.created_by.username
    spent = row.amount_spent_raw
    if not spent and row.amount_spent_rupees is not None:
        spent = _fmt_cr(row.amount_spent_rupees)
    return {
        "id": row.id,
        "project_id": row.project_id,
        "report_date": row.report_date.isoformat(),
        "physical_pct": "" if row.physical_pct is None else str(row.physical_pct),
        "financial_pct": "" if row.financial_pct is None else str(row.financial_pct),
        "amount_spent": spent or "",
        "status": row.status or "",
        "status_label": _status_label(row.status),
        "status_text": row.status_text,
        "comments": row.comments,
        "photos": [
            _serialize_progression_photo(request, photo) for photo in row.photos.all()
        ],
        "files": [
            _serialize_progression_file(request, item) for item in row.files.all()
        ],
        "created_date": _fmt_dt(row.created_date),
        "updated_date": _fmt_dt(row.updated_date),
        "created_by": actor,
    }


def _progression_statuses():
    return [
        {"code": code, "label": _status_label(code)}
        for code, _label in ProjectStatus.choices
    ]


def _load_progression(project_id, progression_id):
    return (
        ProjectProgression.objects.filter(pk=progression_id, project_id=project_id)
        .select_related("created_by", "project")
        .prefetch_related("photos", "files")
        .first()
    )


def _sync_snapshot_from_progression(row: ProjectProgression):
    snap, _created = ProgressSnapshot.objects.get_or_create(
        project_id=row.project_id, as_on_date=row.report_date
    )
    snap.physical_pct = row.physical_pct
    snap.financial_pct = row.financial_pct
    snap.current_status_text = row.status_text
    snap.remarks_text = row.comments
    snap.status = row.status
    snap.save()


def _apply_progression_payload(row: ProjectProgression, body: dict):
    if "report_date" in body:
        report_date = _parse_date(body.get("report_date"))
        if not report_date:
            raise FieldEditError("report_date (YYYY-MM-DD) is required")
        clash = (
            ProjectProgression.objects.filter(
                project_id=row.project_id, report_date=report_date
            )
            .exclude(pk=row.pk)
            .exists()
        )
        if clash:
            raise FieldEditError(
                "A progression report already exists for this date", 409
            )
        row.report_date = report_date
    if "physical_pct" in body:
        text = str(body.get("physical_pct") or "").replace("%", "").strip()
        row.physical_pct = parse_number(text)[0] if text else None
    if "financial_pct" in body:
        text = str(body.get("financial_pct") or "").replace("%", "").strip()
        row.financial_pct = parse_number(text)[0] if text else None
    if "amount_spent" in body:
        raw = "" if body.get("amount_spent") is None else str(body.get("amount_spent"))
        row.amount_spent_raw = raw
        amount = parse_number(raw)[0] if raw.strip() else None
        row.amount_spent_rupees = (
            (amount * CR_TO_RUPEES) if amount is not None else None
        )
    if "status" in body:
        status = str(body.get("status") or "").strip()
        if status and status not in ProjectStatus.values:
            raise FieldEditError("Unknown status")
        row.status = status
    if "status_text" in body:
        row.status_text = str(body.get("status_text") or "")
    if "comments" in body:
        row.comments = str(body.get("comments") or "")


def _upload_too_large(upload) -> bool:
    size = getattr(upload, "size", 0) or 0
    return size > PROGRESSION_UPLOAD_MAX


@login_required
@csrf_exempt
def project_progressions(request, project_id):
    project = Project.objects.filter(pk=project_id).first()
    if not project:
        return JsonResponse({"error": "Project not found"}, status=404)
    if request.method == "GET":
        rows = (
            ProjectProgression.objects.filter(project=project)
            .select_related("created_by")
            .prefetch_related("photos", "files")
            .order_by("-report_date", "-id")
        )
        return JsonResponse(
            {
                "items": [_serialize_progression(request, row) for row in rows],
                "statuses": _progression_statuses(),
                "photo_limit": PROGRESSION_PHOTO_LIMIT,
                "file_limit": PROGRESSION_FILE_LIMIT,
            }
        )
    if request.method == "POST":
        body = parse_request_body(request) or {}
        report_date = _parse_date(body.get("report_date")) or timezone.localdate()
        denied = _deny_engineer_outside_month(request.user, report_date)
        if denied:
            return denied
        existing = ProjectProgression.objects.filter(
            project=project, report_date=report_date
        ).first()
        if existing:
            return JsonResponse(
                {
                    "error": "A progression report already exists for this date",
                    "item": _serialize_progression(
                        request, _load_progression(project.id, existing.id)
                    ),
                },
                status=409,
            )
        row = ProjectProgression(
            project=project, report_date=report_date, created_by=request.user
        )
        try:
            _apply_progression_payload(row, body)
            row.save()
            _sync_snapshot_from_progression(row)
        except FieldEditError as exc:
            return JsonResponse({"error": exc.message}, status=exc.status)
        return JsonResponse(
            {
                "item": _serialize_progression(
                    request, _load_progression(project.id, row.id)
                )
            },
            status=201,
        )
    return method_not_allowed()


@login_required
@csrf_exempt
def project_progression_item(request, project_id, progression_id):
    row = _load_progression(project_id, progression_id)
    if not row:
        return JsonResponse({"error": "Progression report not found"}, status=404)
    if request.method == "GET":
        return JsonResponse({"item": _serialize_progression(request, row)})
    if request.method != "POST":
        return method_not_allowed()
    body = parse_request_body(request) or {}
    new_date = (
        _parse_date(body.get("report_date"))
        if "report_date" in body
        else row.report_date
    )
    denied = _deny_engineer_outside_month(request.user, row.report_date, new_date)
    if denied:
        return denied
    try:
        _apply_progression_payload(row, body)
        row.save()
        _sync_snapshot_from_progression(row)
    except FieldEditError as exc:
        return JsonResponse({"error": exc.message}, status=exc.status)
    return JsonResponse(
        {"item": _serialize_progression(request, _load_progression(project_id, row.id))}
    )


@login_required
@csrf_exempt
@require_POST
def project_progression_delete(request, project_id, progression_id):
    row = _load_progression(project_id, progression_id)
    if not row:
        return JsonResponse({"error": "Progression report not found"}, status=404)
    denied = _deny_engineer_outside_month(request.user, row.report_date)
    if denied:
        return denied
    for photo in row.photos.all():
        try:
            photo.image.delete(save=False)
        except OSError:
            pass
    for item in row.files.all():
        try:
            item.file.delete(save=False)
        except OSError:
            pass
    row.delete()
    return JsonResponse({"message": "Progression report deleted"})


def _save_progression_photo(request, row: ProjectProgression):
    upload = request.FILES.get("file") or request.FILES.get("image")
    if not upload:
        return JsonResponse({"error": "Choose a photo to upload"}, status=400)
    if _upload_too_large(upload):
        return JsonResponse({"error": "Photo must be 10 MB or smaller"}, status=400)
    ext = Path(upload.name or "").suffix.lower()
    content_type = (getattr(upload, "content_type", "") or "").lower()
    if (
        content_type not in PROGRESSION_PHOTO_TYPES
        and ext not in PROGRESSION_PHOTO_EXTS
    ):
        return JsonResponse(
            {"error": "Photos must be JPG, PNG, WEBP or GIF"}, status=400
        )
    if row.photos.count() >= PROGRESSION_PHOTO_LIMIT:
        return JsonResponse(
            {"error": f"At most {PROGRESSION_PHOTO_LIMIT} photos per report"},
            status=400,
        )
    photo = ProgressionPhoto.objects.create(
        progression=row,
        image=upload,
        caption=str(request.POST.get("caption") or "")[:255],
        original_name=(upload.name or "")[:255],
        sort_order=row.photos.count(),
    )
    return JsonResponse(
        {
            "item": _serialize_progression(
                request, _load_progression(row.project_id, row.id)
            ),
            "photo": _serialize_progression_photo(request, photo),
        },
        status=201,
    )


def _save_progression_file(request, row: ProjectProgression):
    upload = request.FILES.get("file")
    if not upload:
        return JsonResponse({"error": "Choose a file to upload"}, status=400)
    if _upload_too_large(upload):
        return JsonResponse({"error": "File must be 10 MB or smaller"}, status=400)
    ext = Path(upload.name or "").suffix.lower()
    if ext not in PROGRESSION_FILE_EXTS:
        return JsonResponse(
            {"error": "Files must be PDF, Office, CSV, ZIP or text"}, status=400
        )
    if row.files.count() >= PROGRESSION_FILE_LIMIT:
        return JsonResponse(
            {"error": f"At most {PROGRESSION_FILE_LIMIT} files per report"}, status=400
        )
    item = ProgressionFile.objects.create(
        progression=row,
        file=upload,
        original_name=(upload.name or "")[:255],
        sort_order=row.files.count(),
    )
    return JsonResponse(
        {
            "item": _serialize_progression(
                request, _load_progression(row.project_id, row.id)
            ),
            "file": _serialize_progression_file(request, item),
        },
        status=201,
    )


@login_required
@csrf_exempt
@require_POST
def project_progression_photos(request, project_id, progression_id):
    row = _load_progression(project_id, progression_id)
    if not row:
        return JsonResponse({"error": "Progression report not found"}, status=404)
    denied = _deny_engineer_outside_month(request.user, row.report_date)
    if denied:
        return denied
    return _save_progression_photo(request, row)


@login_required
@csrf_exempt
@require_POST
def project_progression_photo_delete(request, project_id, progression_id, photo_id):
    row = _load_progression(project_id, progression_id)
    if not row:
        return JsonResponse({"error": "Progression report not found"}, status=404)
    denied = _deny_engineer_outside_month(request.user, row.report_date)
    if denied:
        return denied
    photo = row.photos.filter(pk=photo_id).first()
    if not photo:
        return JsonResponse({"error": "Photo not found"}, status=404)
    try:
        photo.image.delete(save=False)
    except OSError:
        pass
    photo.delete()
    return JsonResponse(
        {"item": _serialize_progression(request, _load_progression(project_id, row.id))}
    )


@login_required
@csrf_exempt
@require_POST
def project_progression_files(request, project_id, progression_id):
    row = _load_progression(project_id, progression_id)
    if not row:
        return JsonResponse({"error": "Progression report not found"}, status=404)
    denied = _deny_engineer_outside_month(request.user, row.report_date)
    if denied:
        return denied
    return _save_progression_file(request, row)


@login_required
@csrf_exempt
@require_POST
def project_progression_file_delete(request, project_id, progression_id, file_id):
    row = _load_progression(project_id, progression_id)
    if not row:
        return JsonResponse({"error": "Progression report not found"}, status=404)
    denied = _deny_engineer_outside_month(request.user, row.report_date)
    if denied:
        return denied
    item = row.files.filter(pk=file_id).first()
    if not item:
        return JsonResponse({"error": "File not found"}, status=404)
    try:
        item.file.delete(save=False)
    except OSError:
        pass
    item.delete()
    return JsonResponse(
        {"item": _serialize_progression(request, _load_progression(project_id, row.id))}
    )


def _cr_from_input(raw):
    text = "" if raw is None else str(raw).strip()
    amount = parse_number(text)[0] if text else None
    rupees = (amount * CR_TO_RUPEES) if amount is not None else None
    return rupees, text


def _month_key(value):
    if not value:
        return ""
    return value.replace(day=1).strftime("%Y-%m")


def _serialize_financial_report(row: FinancialReport, request=None):
    actor = ""
    if row.created_by_id and row.created_by:
        actor = row.created_by.get_full_name() or row.created_by.username
    project = row.project
    proof_url = ""
    if row.bill_proof:
        proof_url = _media_abs(request, row.bill_proof) if request else ""
        if not proof_url:
            try:
                proof_url = row.bill_proof.url
            except ValueError:
                proof_url = ""
    return {
        "id": row.id,
        "project_id": row.project_id,
        "project_name": project.project_name if project else "",
        "district": project.district.name_en if project and project.district else "",
        "project_group_name": row.project_group_name or "",
        "linked_to": "group" if row.project_id is None else "project",
        "bill_amount": row.bill_amount_hq_raw or _fmt_cr(row.bill_amount_hq_rupees),
        "bill_amount_hq": row.bill_amount_hq_raw or _fmt_cr(row.bill_amount_hq_rupees),
        "bill_proof": row.bill_proof_name
        or (Path(row.bill_proof.name).name if row.bill_proof else ""),
        "bill_proof_url": proof_url,
        "bill_date": _iso_date(row.bill_date),
        "bill_submitted_date": _iso_date(row.bill_submitted_date),
        "bill_reimbursed_date": _iso_date(row.bill_reimbursed_date),
        "remarks": row.remarks or "",
        "created_date": _fmt_dt(row.created_date),
        "updated_date": _fmt_dt(row.updated_date),
        "created_by": actor,
    }


def _serialize_financial_forecast(row: FinancialForecast):
    actor = ""
    if row.created_by_id and row.created_by:
        actor = row.created_by.get_full_name() or row.created_by.username
    project = row.project
    fund_month = (row.fund_required_month or timezone.localdate()).replace(day=1)
    exp_month = (
        row.expenditure_as_of_month.replace(day=1)
        if row.expenditure_as_of_month
        else None
    )
    return {
        "id": row.id,
        "project_id": row.project_id,
        "project_name": project.project_name if project else "",
        "district": project.district.name_en if project and project.district else "",
        "expenditure": row.expenditure_raw or _fmt_cr(row.expenditure_rupees),
        "expenditure_as_of_month": _month_key(exp_month),
        "expenditure_as_of_month_label": (
            _month_label(exp_month)["label"] if exp_month else ""
        ),
        "fund_required": row.fund_requirement_raw
        or _fmt_cr(row.fund_requirement_rupees),
        "fund_required_month": _month_key(fund_month),
        "fund_required_month_label": _month_label(fund_month)["label"],
        "remarks": row.remarks or "",
        "created_date": _fmt_dt(row.created_date),
        "updated_date": _fmt_dt(row.updated_date),
        "created_by": actor,
    }


def _financial_qs_for_project(project: Project):
    return FinancialReport.objects.filter(project=project).select_related(
        "project", "project__district", "created_by"
    )


def _forecast_qs_for_project(project: Project):
    return FinancialForecast.objects.filter(project=project).select_related(
        "project", "project__district", "created_by"
    )


def _apply_financial_payload(row: FinancialReport, body: dict):
    if "bill_submitted_date" in body:
        parsed = _parse_date(body.get("bill_submitted_date"))
        if not parsed:
            raise FieldEditError("Bill submitted date is required", 400)
        row.bill_submitted_date = parsed
    if "bill_date" in body:
        row.bill_date = _parse_date(body.get("bill_date"))
    if "bill_reimbursed_date" in body:
        row.bill_reimbursed_date = _parse_date(body.get("bill_reimbursed_date"))
    amount_raw = body.get("bill_amount", body.get("bill_amount_hq"))
    if "bill_amount" in body or "bill_amount_hq" in body:
        row.bill_amount_hq_rupees, row.bill_amount_hq_raw = _cr_from_input(amount_raw)
    if "remarks" in body:
        row.remarks = "" if body.get("remarks") is None else str(body.get("remarks"))


def _apply_bill_proof(row: FinancialReport, request, body: dict):
    remove = str(body.get("remove_bill_proof") or "").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    if remove:
        if row.bill_proof:
            try:
                row.bill_proof.delete(save=False)
            except OSError:
                pass
        row.bill_proof = ""
        row.bill_proof_name = ""
        return
    upload = request.FILES.get("bill_proof") or request.FILES.get("file")
    if not upload:
        return
    if _upload_too_large(upload):
        raise FieldEditError("Bill proof must be 10 MB or smaller", 400)
    ext = Path(upload.name or "").suffix.lower()
    allowed = PROGRESSION_FILE_EXTS | PROGRESSION_PHOTO_EXTS
    if ext and ext not in allowed:
        raise FieldEditError("Bill proof must be an image, PDF, or Office file", 400)
    if row.bill_proof:
        try:
            row.bill_proof.delete(save=False)
        except OSError:
            pass
    row.bill_proof = upload
    row.bill_proof_name = (upload.name or "")[:255]


def _apply_forecast_payload(row: FinancialForecast, body: dict):
    if "fund_required_month" in body or "forecast_month" in body:
        parsed = _parse_month_param(
            body.get("fund_required_month") or body.get("forecast_month")
        )
        if not parsed:
            raise FieldEditError("Fund required month is required", 400)
        row.fund_required_month = parsed
    if "expenditure_as_of_month" in body:
        row.expenditure_as_of_month = _parse_month_param(
            body.get("expenditure_as_of_month")
        )
    amount_raw = body.get("expenditure", body.get("total_expenditure_incurred"))
    if "expenditure" in body or "total_expenditure_incurred" in body:
        row.expenditure_rupees, row.expenditure_raw = _cr_from_input(amount_raw)
    fund_raw = body.get("fund_required", body.get("fund_requirement"))
    if "fund_required" in body or "fund_requirement" in body:
        row.fund_requirement_rupees, row.fund_requirement_raw = _cr_from_input(fund_raw)
    if "remarks" in body or "comments" in body:
        raw = body.get("remarks", body.get("comments"))
        row.remarks = "" if raw is None else str(raw)
    if not row.expenditure_as_of_month and row.fund_required_month:
        row.expenditure_as_of_month = row.fund_required_month


def _resolve_financial_link(body, project=None):
    if project is not None:
        return project, (project.project_group_name or "").strip()
    project_id = body.get("project_id")
    if project_id:
        linked = Project.objects.filter(pk=project_id).first()
        if not linked:
            raise FieldEditError("Project not found", 400)
        return linked, (linked.project_group_name or "").strip()
    raise FieldEditError("Link this bill to a project", 400)


@login_required
@csrf_exempt
@require_GET
def financial_overview(request):
    today = timezone.localdate()
    current = today.replace(day=1)
    selected = _parse_month_param(request.GET.get("month"))
    if selected is None:
        latest = (
            FinancialReport.objects.order_by("-bill_submitted_date")
            .values_list("bill_submitted_date", flat=True)
            .first()
        )
        selected = latest.replace(day=1) if latest else current
    selected_end = _shift_month(selected, 1)
    history_start = _shift_month(current, -17)
    month_counts = {}
    for row in (
        FinancialReport.objects.filter(bill_submitted_date__gte=history_start)
        .annotate(month=TruncMonth("bill_submitted_date"))
        .values("month")
        .annotate(
            reports=Count("id"),
            bill_amount_hq=Sum("bill_amount_hq_rupees"),
        )
    ):
        raw = row["month"]
        if raw is None:
            continue
        if hasattr(raw, "date"):
            raw = raw.date()
        month_counts[raw.replace(day=1)] = row
    months = []
    cursor = history_start
    while cursor <= current:
        row = month_counts.get(cursor) or {}
        months.append(
            {
                **_month_label(cursor),
                "reports": row.get("reports") or 0,
                "bill_amount_hq": _fmt_cr(row.get("bill_amount_hq")),
            }
        )
        cursor = _shift_month(cursor, 1)
    month_qs = FinancialReport.objects.filter(
        bill_submitted_date__gte=selected, bill_submitted_date__lt=selected_end
    )
    month_agg = month_qs.aggregate(
        reports=Count("id"),
        projects=Count("project_id", distinct=True),
        bill_amount_hq=Sum("bill_amount_hq_rupees"),
        groups=Count(
            "project_group_name", filter=~Q(project_group_name=""), distinct=True
        ),
    )
    totals = FinancialReport.objects.aggregate(
        reports=Count("id"),
        projects=Count("project_id", distinct=True),
        bill_amount_hq=Sum("bill_amount_hq_rupees"),
    )
    group_rows = [
        {
            "name": row["project_group_name"] or "Unassigned",
            "reports": row["reports"],
            "bill_amount_hq": _fmt_cr(row["bill_amount_hq"]),
        }
        for row in (
            month_qs.exclude(project_group_name="")
            .values("project_group_name")
            .annotate(
                reports=Count("id"),
                bill_amount_hq=Sum("bill_amount_hq_rupees"),
            )
            .order_by("-reports", "project_group_name")
        )
    ]
    recent = [
        _serialize_financial_report(row, request)
        for row in month_qs.select_related(
            "project", "project__district", "created_by"
        ).order_by("-bill_submitted_date", "-id")[:80]
    ]
    groups = sorted(
        {
            name.strip()
            for name in Project.objects.exclude(project_group_name="")
            .values_list("project_group_name", flat=True)
            .distinct()
            if name and name.strip()
        }
    )
    return JsonResponse(
        {
            "month": {**_month_label(selected), "current": selected == current},
            "totals": {
                "reports": totals["reports"] or 0,
                "projects": totals["projects"] or 0,
                "bill_amount_hq": _fmt_cr(totals["bill_amount_hq"]),
            },
            "selected": {
                "reports": month_agg["reports"] or 0,
                "projects": month_agg["projects"] or 0,
                "groups": month_agg["groups"] or 0,
                "bill_amount_hq": _fmt_cr(month_agg["bill_amount_hq"]),
            },
            "months": months,
            "group_rows": group_rows,
            "groups": groups,
            "recent": recent,
        }
    )


def _reload_financial_report(pk):
    return FinancialReport.objects.select_related(
        "project", "project__district", "created_by"
    ).get(pk=pk)


def _persist_financial_report(row, request, body):
    _apply_financial_payload(row, body)
    row.save()
    _apply_bill_proof(row, request, body)
    row.save()


def _fund_month_from_body(body, fallback=None):
    raw = body.get("fund_required_month", body.get("forecast_month"))
    if (
        raw in (None, "")
        and "fund_required_month" not in body
        and "forecast_month" not in body
    ):
        return fallback
    return _parse_month_param(raw) or fallback


@login_required
@csrf_exempt
def financial_reports(request):
    if request.method == "GET":
        qs = FinancialReport.objects.select_related(
            "project", "project__district", "created_by"
        ).order_by("-bill_submitted_date", "-id")
        group = (request.GET.get("group") or "").strip()
        if group:
            qs = qs.filter(project_group_name__iexact=group)
        return JsonResponse(
            {"items": [_serialize_financial_report(row, request) for row in qs[:200]]}
        )
    if request.method != "POST":
        return method_not_allowed()
    body = parse_request_body(request) or {}
    try:
        project, group = _resolve_financial_link(body)
        report_date = (
            _parse_date(body.get("bill_submitted_date")) or timezone.localdate()
        )
        denied = _deny_engineer_outside_month(request.user, report_date)
        if denied:
            return denied
        row = FinancialReport(
            project=project,
            project_group_name=group,
            bill_submitted_date=report_date,
            created_by=request.user,
        )
        _persist_financial_report(row, request, body)
        if not row.bill_submitted_date:
            raise FieldEditError("Bill submitted date is required", 400)
    except FieldEditError as exc:
        return JsonResponse({"error": exc.message}, status=exc.status)
    return JsonResponse(
        {
            "item": _serialize_financial_report(
                _reload_financial_report(row.id), request
            )
        },
        status=201,
    )


@login_required
@csrf_exempt
def financial_report_item(request, report_id):
    row = (
        FinancialReport.objects.select_related(
            "project", "project__district", "created_by"
        )
        .filter(pk=report_id)
        .first()
    )
    if not row:
        return JsonResponse({"error": "Financial report not found"}, status=404)
    if request.method == "GET":
        return JsonResponse({"item": _serialize_financial_report(row, request)})
    if request.method != "POST":
        return method_not_allowed()
    body = parse_request_body(request) or {}
    new_date = (
        _parse_date(body.get("bill_submitted_date"))
        if "bill_submitted_date" in body
        else row.bill_submitted_date
    )
    denied = _deny_engineer_outside_month(
        request.user, row.bill_submitted_date, new_date
    )
    if denied:
        return denied
    try:
        _persist_financial_report(row, request, body)
    except FieldEditError as exc:
        return JsonResponse({"error": exc.message}, status=exc.status)
    return JsonResponse(
        {"item": _serialize_financial_report(_reload_financial_report(row.id), request)}
    )


@login_required
@csrf_exempt
@require_POST
def financial_report_delete(request, report_id):
    row = FinancialReport.objects.filter(pk=report_id).first()
    if not row:
        return JsonResponse({"error": "Financial report not found"}, status=404)
    denied = _deny_engineer_outside_month(request.user, row.bill_submitted_date)
    if denied:
        return denied
    if row.bill_proof:
        try:
            row.bill_proof.delete(save=False)
        except OSError:
            pass
    row.delete()
    return JsonResponse({"message": "Financial report deleted"})


@login_required
@csrf_exempt
def project_financial_reports(request, project_id):
    project = Project.objects.filter(pk=project_id).first()
    if not project:
        return JsonResponse({"error": "Project not found"}, status=404)
    if request.method == "GET":
        rows = _financial_qs_for_project(project).order_by(
            "-bill_submitted_date", "-id"
        )
        return JsonResponse(
            {
                "items": [_serialize_financial_report(row, request) for row in rows],
                "project_group_name": project.project_group_name or "",
            }
        )
    if request.method != "POST":
        return method_not_allowed()
    body = parse_request_body(request) or {}
    try:
        linked, group = _resolve_financial_link(body, project=project)
        report_date = (
            _parse_date(body.get("bill_submitted_date")) or timezone.localdate()
        )
        denied = _deny_engineer_outside_month(request.user, report_date)
        if denied:
            return denied
        row = FinancialReport(
            project=linked,
            project_group_name=group,
            bill_submitted_date=report_date,
            created_by=request.user,
        )
        _persist_financial_report(row, request, body)
    except FieldEditError as exc:
        return JsonResponse({"error": exc.message}, status=exc.status)
    return JsonResponse(
        {
            "item": _serialize_financial_report(
                _reload_financial_report(row.id), request
            )
        },
        status=201,
    )


def _load_financial_forecast(forecast_id):
    return (
        FinancialForecast.objects.select_related(
            "project", "project__district", "created_by"
        )
        .filter(pk=forecast_id)
        .first()
    )


@login_required
@csrf_exempt
def financial_forecasts(request):
    if request.method == "GET":
        qs = FinancialForecast.objects.select_related(
            "project", "project__district", "created_by"
        ).order_by("-fund_required_month", "-id")
        return JsonResponse(
            {"items": [_serialize_financial_forecast(row) for row in qs[:200]]}
        )
    if request.method != "POST":
        return method_not_allowed()
    body = parse_request_body(request) or {}
    try:
        project, _group = _resolve_financial_link(body)
        fund_month = _fund_month_from_body(body, timezone.localdate().replace(day=1))
        exp_month = _parse_month_param(body.get("expenditure_as_of_month"))
        denied = _deny_engineer_outside_month(request.user, fund_month, exp_month)
        if denied:
            return denied
        existing = FinancialForecast.objects.filter(
            project=project, fund_required_month=fund_month
        ).first()
        if existing:
            return JsonResponse(
                {
                    "error": "A financial forecast already exists for this fund-required month",
                    "item": _serialize_financial_forecast(
                        _load_financial_forecast(existing.id)
                    ),
                },
                status=409,
            )
        row = FinancialForecast(
            project=project,
            fund_required_month=fund_month,
            created_by=request.user,
        )
        _apply_forecast_payload(row, body)
        if not row.fund_required_month:
            raise FieldEditError("Fund required month is required", 400)
        row.save()
    except FieldEditError as exc:
        return JsonResponse({"error": exc.message}, status=exc.status)
    return JsonResponse(
        {"item": _serialize_financial_forecast(_load_financial_forecast(row.id))},
        status=201,
    )


@login_required
@csrf_exempt
def financial_forecast_item(request, forecast_id):
    row = _load_financial_forecast(forecast_id)
    if not row:
        return JsonResponse({"error": "Financial forecast not found"}, status=404)
    if request.method == "GET":
        return JsonResponse({"item": _serialize_financial_forecast(row)})
    if request.method != "POST":
        return method_not_allowed()
    body = parse_request_body(request) or {}
    new_month = _fund_month_from_body(body, row.fund_required_month)
    new_exp = (
        _parse_month_param(body.get("expenditure_as_of_month"))
        if "expenditure_as_of_month" in body
        else row.expenditure_as_of_month
    )
    denied = _deny_engineer_outside_month(
        request.user,
        row.fund_required_month,
        new_month,
        row.expenditure_as_of_month,
        new_exp,
    )
    if denied:
        return denied
    try:
        _apply_forecast_payload(row, body)
        if (
            new_month
            and FinancialForecast.objects.filter(
                project=row.project, fund_required_month=new_month
            )
            .exclude(pk=row.id)
            .exists()
        ):
            return JsonResponse(
                {
                    "error": "A financial forecast already exists for this fund-required month"
                },
                status=409,
            )
        row.save()
    except FieldEditError as exc:
        return JsonResponse({"error": exc.message}, status=exc.status)
    return JsonResponse(
        {"item": _serialize_financial_forecast(_load_financial_forecast(row.id))}
    )


@login_required
@csrf_exempt
@require_POST
def financial_forecast_delete(request, forecast_id):
    row = FinancialForecast.objects.filter(pk=forecast_id).first()
    if not row:
        return JsonResponse({"error": "Financial forecast not found"}, status=404)
    denied = _deny_engineer_outside_month(
        request.user, row.fund_required_month, row.expenditure_as_of_month
    )
    if denied:
        return denied
    row.delete()
    return JsonResponse({"message": "Financial forecast deleted"})


@login_required
@csrf_exempt
def project_financial_forecasts(request, project_id):
    project = Project.objects.filter(pk=project_id).first()
    if not project:
        return JsonResponse({"error": "Project not found"}, status=404)
    if request.method == "GET":
        rows = _forecast_qs_for_project(project).order_by("-fund_required_month", "-id")
        return JsonResponse(
            {"items": [_serialize_financial_forecast(row) for row in rows]}
        )
    if request.method != "POST":
        return method_not_allowed()
    body = parse_request_body(request) or {}
    try:
        fund_month = _fund_month_from_body(body, timezone.localdate().replace(day=1))
        exp_month = _parse_month_param(body.get("expenditure_as_of_month"))
        denied = _deny_engineer_outside_month(request.user, fund_month, exp_month)
        if denied:
            return denied
        existing = FinancialForecast.objects.filter(
            project=project, fund_required_month=fund_month
        ).first()
        if existing:
            return JsonResponse(
                {
                    "error": "A financial forecast already exists for this fund-required month",
                    "item": _serialize_financial_forecast(
                        _load_financial_forecast(existing.id)
                    ),
                },
                status=409,
            )
        row = FinancialForecast(
            project=project,
            fund_required_month=fund_month,
            created_by=request.user,
        )
        _apply_forecast_payload(row, body)
        row.save()
    except FieldEditError as exc:
        return JsonResponse({"error": exc.message}, status=exc.status)
    return JsonResponse(
        {"item": _serialize_financial_forecast(_load_financial_forecast(row.id))},
        status=201,
    )
