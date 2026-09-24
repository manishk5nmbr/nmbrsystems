import re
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
from django.db.models.deletion import ProtectedError
from django.db.models.functions import (Coalesce, Concat, Lower, Trim,
                                        TruncMonth)
from django.http import FileResponse, HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST
from openpyxl import Workbook
from openpyxl.utils import get_column_letter

from authentication.models import User as AuthUser
from core_app.view_helpers import (method_not_allowed, parse_bool,
                                   parse_date_value, parse_decimal, parse_int,
                                   parse_request_body, serialize_date)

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
from .presentations import (build_presentation_photos, build_presentation_preview,
                            build_presentation_setup, presentation_meta,
                            presentation_pptx_response,
                            preset_config_from_payload as presentation_preset_config,
                            serialize_preset as serialize_presentation_preset)
from .models import (DEFAULT_AGENCY_TYPES, DEFAULT_CONSULTANT_TYPES,
                     DEFAULT_EVENT_TYPES, DEFAULT_FACT_TYPES,
                     DEFAULT_ISSUE_CATEGORIES, DEFAULT_UNITS,
                     DEFAULT_COUNTRY_CODE, PROGRESSION_FILE_LIMIT,
                     PROGRESSION_PHOTO_LIMIT, ActivityEvent, ActivitySource,
                     Agency, AgencyStatus, AgencyStatusEvent, AgencyType,
                     AmountUnit, Block, Constituency, ConsultantMaster,
                     ConsultantType, Contract, Country, District, EventType,
                     FactType, FacilityType, IssueCategory,
                     FinancialForecast, FinancialReport, ImportBatch,
                     ImportBatchStatus, ImportIssue, InteractivePreset,
                     PresentationPreset,
                     Panchayat, PhysicalProgressPhoto, ProgressionFile,
                     ProgressionPhoto, ProgressSnapshot, Project, ProjectAgreement,
                     ProjectBill,
                     ProjectBillPayment, ProjectProgression, ProjectStatus,
                     ReportRun, Scheme, Subdivision, UnitMaster)
from .official_geo import (official_geo_payload, suggest_block,
                           suggest_constituency)
from .parser import (build_import_template_bytes, inspect_workbook_mapping,
                     parse_date, parse_district_wise, parse_number, slug)
from .services import (APPLY_REQUEST_BUDGET_SECONDS, CR_TO_RUPEES,
                       OFFICIAL_DISTRICT_KEYS, AgencyProfileError,
                       ConsultantProfileError, apply_agency_profile,
                       apply_consultant_profile, apply_import_batch,
                       create_import_batch, get_or_create_block,
                       get_or_create_constituency, get_or_create_district,
                       get_or_create_panchayat, get_or_create_scheme,
                       get_or_create_subdivision, infer_status,
                       parse_agency_status, remap_import_batch, resolve_agency,
                       retain_geo_names, seed_reference_data)
from .software_settings import upload_error

CREATE_FIELDS = [
    "district",
    "constituency",
    "subdivision",
    "block",
    "panchayat",
    "ward_no",
    "location",
    "gps_location",
    "latitude",
    "longitude",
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
    "actual_completion_date",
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
    return parse_date_value(value)


def _iso_date(value):
    if not value:
        return ""
    try:
        parsed = parse_date_value(value)
    except (TypeError, ValueError):
        return str(value)
    return serialize_date(parsed) or ""


def _serialize_batch(batch: ImportBatch, request=None):
    from .stored_files import stored_file_url

    actor = batch.imported_by
    return {
        "id": batch.id,
        "source_filename": batch.source_filename,
        "as_on_date": serialize_date(batch.as_on_date),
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
        # Download icon only when the upload file is still on disk/storage.
        "upload_url": stored_file_url(request, batch.upload, require_present=True),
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


def _ingest_preview(
    batch: ImportBatch, *, issue_limit=ISSUE_PREVIEW_LIMIT, mapping: dict | None = None
):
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
        "mapping": mapping
        if mapping is not None
        else _ingest_mapping(batch),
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
    return timezone.localtime(value).strftime("%d/%m/%Y %H:%M")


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
    "subdivision": "subdivision__name_en",
    "block": "block__name_en",
    "panchayat": "panchayat__name_en",
    "ward_no": "ward_no",
    "location": "location_text",
    "gps_location": "gps_location",
    "latitude": "latitude",
    "longitude": "longitude",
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
    "actual_completion_date": "actual_completion_date",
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


def _project_loa_url(project_id) -> str:
    from django.urls import reverse

    if not project_id:
        return ""
    return reverse("report_gen:project_loa_file", args=[project_id])


def _serialize_project(project: Project, sl_no=None, request=None):
    district = project.district
    loa_name = _loa_file_name(project)
    loa_url = (
        _project_loa_url(project.id) if loa_name or project.loa_issued_file else ""
    )
    return {
        "id": project.id,
        "sl_no": sl_no,
        "district": district.name_en if district else "",
        "constituency": project.constituency.name_en if project.constituency else "",
        "subdivision": project.subdivision.name_en if project.subdivision else "",
        "block": project.block.name_en if project.block else "",
        "panchayat": project.panchayat.name_en if project.panchayat else "",
        "ward_no": project.ward_no or "",
        "location": project.location_text,
        "gps_location": project.gps_location or "",
        "latitude": project.latitude or "",
        "longitude": project.longitude or "",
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
        "nit_publish_date": _iso_date(project.nit_publish_date_raw),
        "nit_publish_comment": project.nit_publish_comment or "",
        "tec_completed": _iso_date(project.tec_completed_raw),
        "tec_completed_comment": project.tec_completed_comment or "",
        "financial_complete": _iso_date(project.financial_complete_raw),
        "financial_complete_comment": project.financial_complete_comment or "",
        "loa_issued": _iso_date(project.loa_issued_raw),
        "loa_issued_file": loa_name,
        "loa_issued_file_url": loa_url,
        "loa_issued_note": project.loa_issued_note or "",
        "agency": getattr(project, "agency_name", None) or "",
        "agency_notes": getattr(project, "agency_notes", None) or "",
        "agreement_amount": getattr(project, "agreement_raw", None) or "",
        "agreement_amount_comments": getattr(project, "agreement_amount_comments", None)
        or "",
        "revised_amount": getattr(project, "revised_raw", None) or "",
        "agreement_date": _iso_date(getattr(project, "agreement_date_raw", None)),
        "work_order_date": _iso_date(getattr(project, "work_order_date_raw", None)),
        "start_date": _iso_date(getattr(project, "start_raw", None)),
        "duration_tentative": project.duration_tentative_raw or "",
        "duration_actual": project.duration_actual_raw or "",
        "completion_date": _iso_date(getattr(project, "completion_raw", None)),
        "actual_completion_date": _iso_date(
            getattr(project, "actual_completion_date", None)
        ),
        "physical_pct": _fmt_pct(getattr(project, "latest_physical", None)),
        "financial_pct": _fmt_pct(getattr(project, "latest_financial", None)),
        "current_status": getattr(project, "latest_status_text", None) or "",
        "remarks": getattr(project, "latest_remarks", None) or "",
        "expected_completion": _iso_date(
            project.expected_completion_raw or project.expected_completion_date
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
        | Q(gps_location__icontains=q)
        | Q(latitude__icontains=q)
        | Q(longitude__icontains=q)
        | Q(aa_amount_raw__icontains=q)
        | Q(aa_amount_comments__icontains=q)
        | Q(expected_completion_raw__icontains=q)
        | Q(district__name_en__icontains=q)
        | Q(constituency__name_en__icontains=q)
        | Q(subdivision__name_en__icontains=q)
        | Q(block__name_en__icontains=q)
        | Q(panchayat__name_en__icontains=q)
        | Q(ward_no__icontains=q)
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
    from authentication.access import apply_project_scope

    qs = apply_project_scope(qs, request)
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


def _date_text_or_filter(qs, field, raw):
    combined = Q()
    for part in _split_filter_values(raw):
        value = _norm_filter(part)
        if value == "":
            combined |= Q(**{f"{field}__isnull": True}) | Q(**{field: ""})
            continue
        try:
            parsed = _parse_date(value)
        except (TypeError, ValueError):
            combined |= Q(pk__in=[])
            continue
        variants = {
            parsed.strftime("%Y-%m-%d"),
            parsed.strftime("%d/%m/%Y"),
            parsed.strftime("%d-%m-%Y"),
            parsed.strftime("%d.%m.%Y"),
        }
        combined |= Q(**{f"{field}__in": variants})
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
        start = None
        for fmt in ("%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M"):
            try:
                start = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
        if start is None:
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
        "subdivision": "subdivision__name_en",
        "block": "block__name_en",
        "panchayat": "panchayat__name_en",
        "ward_no": "ward_no",
        "location": "location_text",
        "gps_location": "gps_location",
        "latitude": "latitude",
        "longitude": "longitude",
        "project_name": "project_name",
        "description": "description",
        "project_group_name": "project_group_name",
        "project_letter_num": "project_letter_num",
        "aa_amount": "aa_amount_raw",
        "aa_amount_comments": "aa_amount_comments",
        "revised_aa_amount": "revised_aa_amount_raw",
        "revised_aa_comments": "revised_aa_comments",
        "nit_publish_comment": "nit_publish_comment",
        "tec_completed_comment": "tec_completed_comment",
        "financial_complete_comment": "financial_complete_comment",
        "loa_issued_file": "loa_issued_file_name",
        "loa_issued_note": "loa_issued_note",
        "agency": "agency_name",
        "agency_notes": "agency_notes",
        "agreement_amount": "agreement_raw",
        "agreement_amount_comments": "agreement_amount_comments",
        "revised_amount": "revised_raw",
        "duration_tentative": "duration_tentative_raw",
        "duration_actual": "duration_actual_raw",
        "current_status": "latest_status_text",
        "remarks": "latest_remarks",
    }
    for param, field in exact.items():
        if param not in request.GET:
            continue
        qs = _exact_or_filter(qs, field, request.GET.get(param) or "")
    date_text = {
        "nit_publish_date": "nit_publish_date_raw",
        "tec_completed": "tec_completed_raw",
        "financial_complete": "financial_complete_raw",
        "loa_issued": "loa_issued_raw",
        "agreement_date": "agreement_date_raw",
        "work_order_date": "work_order_date_raw",
        "start_date": "start_raw",
        "completion_date": "completion_raw",
        "expected_completion": "expected_completion_raw",
    }
    for param, field in date_text.items():
        if param in request.GET:
            qs = _date_text_or_filter(qs, field, request.GET.get(param) or "")
    if "actual_completion_date" in request.GET:
        qs = _date_or_filter(
            qs,
            "actual_completion_date",
            request.GET.get("actual_completion_date") or "",
        )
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
    from .abstract import STATUS_PRIORITY_SORT_KEY, status_rank_annotation

    field = SORT_FIELDS.get(request.GET.get("sort") or "")
    direction = (request.GET.get("dir") or "asc").lower()
    sort_key = (request.GET.get("sort") or "").strip()
    if not field or sort_key == STATUS_PRIORITY_SORT_KEY:
        return qs.annotate(_status_display_rank=status_rank_annotation("status")).order_by(
            "_status_display_rank", "district__name_en", "source_row", "id"
        )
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
        actual_completion_date=Subquery(
            ProjectAgreement.objects.filter(project_id=OuterRef("pk"))
            .order_by("-agreement_date", "-id")
            .values("actual_completion_date")[:1]
        ),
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


def _serialize_district_row(name, region, division, stats, aa_in_crore=False):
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
    # Lifecycle AA amounts are stored in rupees; always format as crore for display.
    aa_cr = _fmt_cr(stats.get("aa_rupees"))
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
        "land_issue": land_issue,
        "aa_cr": aa_cr,
    }


def _empty_master_district_stats():
    return {
        "project_count": 0,
        "in_progress": 0,
        "completed": 0,
        "not_started": 0,
        "tender": 0,
        "held": 0,
        "unknowns": 0,
        "land_issue": 0,
        "aa_rupees": None,
    }


def _add_master_status(stats, status):
    stats["project_count"] += 1
    if status == ProjectStatus.IN_PROGRESS:
        stats["in_progress"] += 1
    elif status in {ProjectStatus.COMPLETED, ProjectStatus.HANDED_OVER}:
        stats["completed"] += 1
    elif status == ProjectStatus.NOT_STARTED:
        stats["not_started"] += 1
    elif status in {
        ProjectStatus.IN_TENDER,
        ProjectStatus.TENDER_FINALISED,
        ProjectStatus.LOA_ISSUED,
    }:
        stats["tender"] += 1
    elif status in {
        ProjectStatus.ON_HOLD,
        ProjectStatus.TO_BE_DROPPED,
        ProjectStatus.DROPPED,
    }:
        stats["held"] += 1
    elif status == ProjectStatus.LAND_ISSUE:
        stats["land_issue"] += 1
    else:
        stats["unknowns"] += 1


def _master_district_stat_map(request):
    from authentication.access import apply_project_scope

    from .master_grid import _latest, master_base_qs
    from .models import AdministrativeApproval

    qs = apply_project_scope(master_base_qs(), request).annotate(
        latest_aa=_latest(AdministrativeApproval, "amount", "-approval_date", "-id")
    )
    by_id = {}
    for row in qs.values("pk", "district_id", "status", "latest_aa"):
        key = row["district_id"]
        if key not in by_id:
            by_id[key] = _empty_master_district_stats()
        stats = by_id[key]
        _add_master_status(stats, row["status"] or "")
        amount = row["latest_aa"]
        if amount is None:
            continue
        current = stats["aa_rupees"]
        stats["aa_rupees"] = (Decimal("0") if current is None else current) + Decimal(
            str(amount)
        )
    return by_id


@csrf_exempt
@require_GET
def definitions(request):
    return JsonResponse({"master": "District wise report", "reports": REPORTS})


@csrf_exempt
@require_GET
def stats(request):
    from authentication.access import apply_district_scope, apply_project_scope

    from .master_grid import master_base_qs
    from .models import District, Scheme

    projects = apply_project_scope(master_base_qs(), request)
    status = projects.aggregate(
        completed=Count(
            "pk",
            filter=Q(status__in=[ProjectStatus.COMPLETED, ProjectStatus.HANDED_OVER]),
        ),
        in_progress=Count("pk", filter=Q(status=ProjectStatus.IN_PROGRESS)),
        not_started=Count("pk", filter=Q(status=ProjectStatus.NOT_STARTED)),
        tender=Count(
            "pk",
            filter=Q(
                status__in=[
                    ProjectStatus.IN_TENDER,
                    ProjectStatus.TENDER_FINALISED,
                    ProjectStatus.LOA_ISSUED,
                ]
            ),
        ),
        held=Count(
            "pk",
            filter=Q(
                status__in=[
                    ProjectStatus.ON_HOLD,
                    ProjectStatus.TO_BE_DROPPED,
                    ProjectStatus.DROPPED,
                ]
            ),
        ),
        blank=Count("pk", filter=Q(status="") | Q(status__isnull=True)),
        unknowns=Count("pk", filter=_unknown_status_q()),
        land_issue=Count("pk", filter=Q(status=ProjectStatus.LAND_ISSUE)),
    )
    funds = []
    for row in (
        projects.values("scheme__code", "scheme__name_en")
        .annotate(count=Count("pk"))
        .order_by("-count")
    ):
        code = row["scheme__code"] or ""
        label = FUND_LABELS.get(code, row["scheme__name_en"] or "Unassigned")
        if not code:
            label = "Unassigned"
        funds.append(
            {"code": code or "UNASSIGNED", "label": label, "count": row["count"]}
        )
    by_district = _master_district_stat_map(request)
    districts = [
        _serialize_district_row(
            d.name_en,
            d.region,
            d.division,
            by_district.get(d.id) or _empty_master_district_stats(),
            aa_in_crore=True,
        )
        for d in apply_district_scope(District.objects.all(), request).order_by(
            "name_en"
        )
    ]
    return JsonResponse(
        {
            "districts": apply_district_scope(District.objects.all(), request).count(),
            "projects": projects.count(),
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
    from authentication.access import apply_project_scope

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
        apply_project_scope(
            ProjectProgression.objects.filter(report_date__gte=history_start),
            request,
            field="project__district_id",
        )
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

    month_qs = apply_project_scope(
        ProjectProgression.objects.filter(
            report_date__gte=selected, report_date__lt=selected_end
        ),
        request,
        field="project__district_id",
    )
    projects_updated = month_qs.values("project_id").distinct().count()
    reports_filed = month_qs.count()
    scoped_projects = apply_project_scope(Project.objects.all(), request)
    project_total = scoped_projects.count()
    never_updated = scoped_projects.filter(progressions__isnull=True).count()
    in_progress_total = scoped_projects.filter(status=ProjectStatus.IN_PROGRESS).count()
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
                "report_date": serialize_date(row.report_date),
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
                "reports": apply_project_scope(
                    ProjectProgression.objects.all(),
                    request,
                    field="project__district_id",
                ).count(),
                "projects_with_report": scoped_projects.filter(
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


def _serialize_name_country(country):
    return {
        "id": country.id,
        "name": country.name,
        "code": country.code,
        "is_active": country.is_active,
        "projects": _project_count(country),
        "seeded": (country.code or "").upper() == DEFAULT_COUNTRY_CODE,
    }


def _serialize_agency_status_event(event, request=None):
    actor = event.changed_by
    file_url = ""
    if request and event.order_file:
        file_url = _media_abs(request, event.order_file)
    return {
        "id": event.id,
        "from_status": event.from_status or "",
        "from_status_label": (
            AgencyStatus(event.from_status).label if event.from_status else ""
        ),
        "to_status": event.to_status,
        "to_status_label": (
            AgencyStatus(event.to_status).label if event.to_status else ""
        ),
        "effected_from": serialize_date(event.effected_from),
        "effected_to": serialize_date(event.effected_to),
        "order_no": event.order_no or "",
        "order_date": serialize_date(event.order_date),
        "order_file": event.order_file_name
        or (Path(event.order_file.name).name if event.order_file else ""),
        "order_file_url": file_url,
        "remarks": event.remarks or "",
        "changed_by": (actor.get_full_name() or actor.username) if actor else "",
        "created_date": event.created_date.isoformat() if event.created_date else None,
    }


def _serialize_name_agency(agency, *, include_events=False, request=None):
    country = agency.country
    payload = {
        "id": agency.id,
        "name": agency.name,
        "registration_number": agency.registration_number or "",
        "company_type_id": agency.company_type_id,
        "company_type": agency.company_type.name if agency.company_type_id else "",
        "contact_no1": agency.contact_no1 or "",
        "contact_no2": agency.contact_no2 or "",
        "email_id": agency.email_id or "",
        "address": agency.address or "",
        "city": agency.city or "",
        "state": agency.state or "",
        "pin_code": agency.pin_code or "",
        "country_id": agency.country_id,
        "country_code": country.code if country else DEFAULT_COUNTRY_CODE,
        "country": country.name if country else "India",
        "cin_no": agency.cin_no or "",
        "pan_no": agency.pan_no or "",
        "gst_no": agency.gst_no or "",
        "aadhar_no": agency.aadhar_no or "",
        "registration_valid_from": serialize_date(agency.registration_valid_from),
        "registration_valid_to": serialize_date(agency.registration_valid_to),
        "current_status": agency.current_status or AgencyStatus.ACTIVE,
        "current_status_label": (
            AgencyStatus(agency.current_status).label
            if agency.current_status
            else AgencyStatus.ACTIVE.label
        ),
        "status_effected_from": serialize_date(agency.status_effected_from),
        "status_effected_to": serialize_date(agency.status_effected_to),
        "is_jv": agency.is_jv,
        "is_blacklisted": agency.is_blacklisted,
        "blacklist_count": getattr(agency, "blacklist_count", None),
        "projects": _project_count(agency),
    }
    if payload["blacklist_count"] is None:
        payload["blacklist_count"] = agency.status_events.filter(
            to_status=AgencyStatus.BLACKLISTED
        ).count()
    if include_events:
        payload["status_events"] = [
            _serialize_agency_status_event(event, request)
            for event in agency.status_events.select_related("changed_by")[:80]
        ]
    return payload


def _serialize_name_consultant(consultant):
    country = consultant.country
    return {
        "id": consultant.id,
        "name": consultant.name,
        "consultant_type_id": consultant.consultant_type_id,
        "consultant_type": (
            consultant.consultant_type.name if consultant.consultant_type_id else ""
        ),
        "contact_no1": consultant.contact_no1 or "",
        "contact_no2": consultant.contact_no2 or "",
        "city": consultant.city or "",
        "state": consultant.state or "",
        "pin_code": consultant.pin_code or "",
        "country_id": consultant.country_id,
        "country_code": country.code if country else DEFAULT_COUNTRY_CODE,
        "country": country.name if country else "India",
        "cin_no": consultant.cin_no or "",
        "pan_no": consultant.pan_no or "",
        "gst_no": consultant.gst_no or "",
        "aadhar_no": consultant.aadhar_no or "",
        "is_active": consultant.is_active,
        "projects": _master_project_count("consultants", consultant),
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


def _serialize_name_place(item):
    return {
        "id": item.id,
        "name": item.name_en,
        "district_id": item.district_id,
        "district": item.district.name_en if item.district_id else "",
        "projects": _project_count(item),
    }


def _district_scoped_spec(kind):
    return {
        "blocks": (Block, "Block", "block", _serialize_name_block),
        "constituencies": (
            Constituency,
            "Vidhan Sabha",
            "constituency",
            _serialize_name_constituency,
        ),
        "subdivisions": (
            Subdivision,
            "Sub Division",
            "subdivision",
            _serialize_name_place,
        ),
        "panchayats": (Panchayat, "Panchayat", "panchayat", _serialize_name_place),
    }.get(kind)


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


def _list_master_items(kind, request=None):
    if kind == "districts":
        from authentication.access import apply_district_scope

        qs = apply_district_scope(
            District.objects.annotate(project_count=Count("projects")), request
        ).order_by("name_en")
        return [_serialize_name_district(item) for item in qs]
    if kind == "agencies":
        qs = (
            Agency.objects.select_related("country", "company_type")
            .annotate(
                project_count=Count("contracts__project", distinct=True),
                blacklist_count=Count(
                    "status_events",
                    filter=Q(status_events__to_status=AgencyStatus.BLACKLISTED),
                ),
            )
            .order_by("name")
        )
        return [_serialize_name_agency(item) for item in qs]
    if kind == "consultants":
        qs = ConsultantMaster.objects.select_related(
            "country", "consultant_type"
        ).order_by("name")
        return [_serialize_name_consultant(item) for item in qs]
    if kind == "countries":
        qs = Country.objects.annotate(project_count=Count("agencies")).order_by("name")
        return [_serialize_name_country(item) for item in qs]
    if kind == "schemes":
        qs = Scheme.objects.annotate(project_count=Count("projects")).order_by("code")
        return [_serialize_name_scheme(item) for item in qs]
    spec = _district_scoped_spec(kind)
    if spec:
        model, _noun, _entity, serialize = spec
        qs = (
            model.objects.select_related("district")
            .annotate(project_count=Count("projects"))
            .order_by("district__name_en", "name_en")
        )
        return [serialize(item) for item in qs]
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
        if (
            body.get("current_status")
            and parse_agency_status(body.get("current_status")) is None
        ):
            return JsonResponse(
                {"error": "Status must be Active, De-barred, or Blacklisted"},
                status=400,
            )
        obj = Agency(name=name)
        try:
            apply_agency_profile(obj, {**body, "name": name}, user=request.user)
        except AgencyProfileError as exc:
            return JsonResponse({"error": str(exc)}, status=exc.status)
        _log_master_change(request, "agency", obj, obj.name, "name", "", obj.name)
        return JsonResponse(
            {"item": _serialize_name_agency(obj, include_events=True)}, status=201
        )
    if kind == "consultants":
        if not name:
            return JsonResponse({"error": "Name is required"}, status=400)
        if ConsultantMaster.objects.filter(name__iexact=name).exists():
            return JsonResponse({"error": "That consultant already exists"}, status=409)
        obj = ConsultantMaster(name=name)
        try:
            apply_consultant_profile(obj, {**body, "name": name}, user=request.user)
        except ConsultantProfileError as exc:
            return JsonResponse({"error": str(exc)}, status=exc.status)
        _log_master_change(request, "consultant", obj, obj.name, "name", "", obj.name)
        return JsonResponse({"item": _serialize_name_consultant(obj)}, status=201)
    if kind == "countries":
        code = _clean_name(body.get("code")).upper()
        if not code or not name:
            return JsonResponse(
                {"error": "Country code and name are required"}, status=400
            )
        if Country.objects.filter(code__iexact=code).exists():
            return JsonResponse(
                {"error": "That country code already exists"}, status=409
            )
        obj = Country.objects.create(
            code=code[:3],
            name=name,
            is_active=parse_bool(body.get("is_active"), True),
        )
        _log_master_change(request, "country", obj, obj.name, "name", "", obj.name)
        return JsonResponse({"item": _serialize_name_country(obj)}, status=201)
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
    spec = _district_scoped_spec(kind)
    if spec:
        model, noun, entity, serialize = spec
        district = _lookup_district(body)
        if not district:
            return JsonResponse({"error": "Choose a district"}, status=400)
        if not name:
            return JsonResponse({"error": "Name is required"}, status=400)
        if model.objects.filter(district=district, name_en__iexact=name).exists():
            return JsonResponse(
                {"error": f"That {noun.lower()} already exists"}, status=409
            )
        obj = model.objects.create(district=district, name_en=name)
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
    if kind == "consultants":
        return obj.project_assignments.values("project_id").distinct().count()
    if kind == "countries":
        return obj.agencies.count()
    return obj.projects.count()


def _master_kind_spec(kind):
    specs = {
        "districts": (District, "District", "district", "name_en"),
        "agencies": (Agency, "Agency", "agency", "name"),
        "consultants": (ConsultantMaster, "Consultant master", "consultant", "name"),
        "countries": (Country, "Country", "country", "name"),
        "schemes": (Scheme, "Scheme", "scheme", "name_en"),
        "blocks": (Block, "Block", "block", "name_en"),
        "constituencies": (Constituency, "Vidhan Sabha", "constituency", "name_en"),
        "subdivisions": (Subdivision, "Sub Division", "subdivision", "name_en"),
        "panchayats": (Panchayat, "Panchayat", "panchayat", "name_en"),
        "facilities": (FacilityType, "Facility type", "facility_type", "name_en"),
    }
    return specs.get(kind)


def _unused_master_qs(kind, district_id=None):
    if kind == "districts":
        linked = Project.objects.filter(
            Q(block__district_id=OuterRef("pk"))
            | Q(constituency__district_id=OuterRef("pk"))
            | Q(subdivision__district_id=OuterRef("pk"))
            | Q(panchayat__district_id=OuterRef("pk"))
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
    if kind == "consultants":
        return ConsultantMaster.objects.annotate(
            project_count=Count("project_assignments", distinct=True)
        ).filter(project_count=0)
    if kind == "countries":
        return (
            Country.objects.annotate(project_count=Count("agencies"))
            .filter(project_count=0)
            .exclude(code=DEFAULT_COUNTRY_CODE)
        )
    if kind == "schemes":
        return Scheme.objects.annotate(project_count=Count("projects")).filter(
            project_count=0
        )
    spec = _district_scoped_spec(kind)
    if spec:
        model = spec[0]
        qs = model.objects.annotate(project_count=Count("projects")).filter(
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
    "subdivisions",
    "panchayats",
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
    if _district_scoped_spec(kind):
        qs = qs.select_related("district")
    obj = qs.first()
    if not obj:
        return JsonResponse({"error": f"{noun} not found"}, status=404)
    if kind == "countries" and (obj.code or "").upper() == DEFAULT_COUNTRY_CODE:
        return JsonResponse(
            {"error": "India is the default country and cannot be removed."},
            status=409,
        )
    if kind == "districts":
        count = obj.projects.count()
        if not count:
            count = (
                Project.objects.filter(
                    Q(block__district=obj)
                    | Q(constituency__district=obj)
                    | Q(subdivision__district=obj)
                    | Q(panchayat__district=obj)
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
        obj = (
            Agency.objects.select_related("country", "company_type")
            .filter(pk=pk)
            .first()
        )
        if not obj:
            return JsonResponse({"error": "Agency not found"}, status=404)
        if not name:
            return JsonResponse({"error": "Name is required"}, status=400)
        if Agency.objects.exclude(pk=pk).filter(name__iexact=name).exists():
            return JsonResponse({"error": "That name is already in use"}, status=409)
        if (
            body.get("current_status")
            and parse_agency_status(body.get("current_status")) is None
        ):
            return JsonResponse(
                {"error": "Status must be Active, De-barred, or Blacklisted"},
                status=400,
            )
        old = obj.name
        old_status = obj.current_status
        old_type = obj.company_type.name if obj.company_type_id else ""
        try:
            apply_agency_profile(obj, {**body, "name": name}, user=request.user)
        except AgencyProfileError as exc:
            return JsonResponse({"error": str(exc)}, status=exc.status)
        obj.refresh_from_db()
        obj = (
            Agency.objects.select_related("country", "company_type")
            .filter(pk=obj.pk)
            .first()
            or obj
        )
        _log_master_change(request, "agency", obj, obj.name, "name", old, obj.name)
        _log_master_change(
            request,
            "agency",
            obj,
            obj.name,
            "current_status",
            old_status,
            obj.current_status,
        )
        _log_master_change(
            request,
            "agency",
            obj,
            obj.name,
            "company_type",
            old_type,
            obj.company_type.name if obj.company_type_id else "",
        )
        return JsonResponse({"item": _serialize_name_agency(obj, include_events=True)})
    if kind == "consultants":
        obj = (
            ConsultantMaster.objects.select_related("country", "consultant_type")
            .filter(pk=pk)
            .first()
        )
        if not obj:
            return JsonResponse({"error": "Consultant not found"}, status=404)
        if not name:
            return JsonResponse({"error": "Name is required"}, status=400)
        if ConsultantMaster.objects.exclude(pk=pk).filter(name__iexact=name).exists():
            return JsonResponse({"error": "That name is already in use"}, status=409)
        old = obj.name
        old_type = obj.consultant_type.name if obj.consultant_type_id else ""
        try:
            apply_consultant_profile(obj, {**body, "name": name}, user=request.user)
        except ConsultantProfileError as exc:
            return JsonResponse({"error": str(exc)}, status=exc.status)
        obj.refresh_from_db()
        obj = (
            ConsultantMaster.objects.select_related("country", "consultant_type")
            .filter(pk=obj.pk)
            .first()
            or obj
        )
        _log_master_change(request, "consultant", obj, obj.name, "name", old, obj.name)
        _log_master_change(
            request,
            "consultant",
            obj,
            obj.name,
            "consultant_type",
            old_type,
            obj.consultant_type.name if obj.consultant_type_id else "",
        )
        return JsonResponse({"item": _serialize_name_consultant(obj)})
    if kind == "countries":
        obj = Country.objects.filter(pk=pk).first()
        if not obj:
            return JsonResponse({"error": "Country not found"}, status=404)
        if not name:
            return JsonResponse({"error": "Name is required"}, status=400)
        code = _clean_name(body.get("code", obj.code)).upper() or obj.code
        if (
            obj.code or ""
        ).upper() == DEFAULT_COUNTRY_CODE and code != DEFAULT_COUNTRY_CODE:
            return JsonResponse(
                {"error": "The default country code IN cannot be changed."},
                status=409,
            )
        if Country.objects.exclude(pk=pk).filter(code__iexact=code).exists():
            return JsonResponse(
                {"error": "That country code already exists"}, status=409
            )
        old_name, old_code, old_active = obj.name, obj.code, obj.is_active
        obj.name = name
        obj.code = code[:3]
        if "is_active" in body:
            obj.is_active = parse_bool(body.get("is_active"), obj.is_active)
        obj.save(update_fields=["name", "code", "is_active", "updated_date"])
        _log_master_change(
            request, "country", obj, obj.name, "name", old_name, obj.name
        )
        _log_master_change(
            request, "country", obj, obj.name, "code", old_code, obj.code
        )
        _log_master_change(
            request,
            "country",
            obj,
            obj.name,
            "is_active",
            str(old_active),
            str(obj.is_active),
        )
        return JsonResponse({"item": _serialize_name_country(obj)})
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
    spec = _district_scoped_spec(kind)
    if spec:
        model, noun, entity, serialize = spec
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


def _agency_status_history_payload(agency, request=None):
    events = agency.status_events.select_related("changed_by")
    return {
        "agency_id": agency.id,
        "blacklist_count": events.filter(to_status=AgencyStatus.BLACKLISTED).count(),
        "events": [_serialize_agency_status_event(event, request) for event in events],
        "item": _serialize_name_agency(agency, include_events=True, request=request),
    }


@csrf_exempt
def agency_status_events(request, pk):
    agency = Agency.objects.select_related("country").filter(pk=pk).first()
    if not agency:
        return JsonResponse({"error": "Agency not found"}, status=404)
    if request.method == "GET":
        return JsonResponse(_agency_status_history_payload(agency, request))
    if request.method == "POST":
        denied = _admin_guard(request)
        if denied:
            return denied
        body = parse_request_body(request) or {}
        next_status = parse_agency_status(
            body.get("to_status") or body.get("current_status")
        )
        if not next_status:
            return JsonResponse({"error": "Choose the new status"}, status=400)
        if next_status == (agency.current_status or AgencyStatus.ACTIVE):
            return JsonResponse(
                {"error": "Choose a different status to add a history row"},
                status=400,
            )
        upload = request.FILES.get("order_file") or request.FILES.get("file")
        if upload:
            too_large = _reject_large_upload(upload, kind="pdf", noun="Order file")
            if too_large:
                return too_large
        try:
            event = apply_agency_profile(
                agency,
                {
                    "name": agency.name,
                    "current_status": next_status,
                    "status_effected_from": body.get("status_effected_from")
                    or body.get("effected_from"),
                    "status_effected_to": body.get("status_effected_to")
                    or body.get("effected_to"),
                    "order_no": body.get("order_no"),
                    "order_date": body.get("order_date"),
                    "remarks": body.get("remarks"),
                },
                user=request.user,
            )
        except AgencyProfileError as exc:
            return JsonResponse({"error": str(exc)}, status=exc.status)
        if event and upload:
            event.order_file = upload
            event.order_file_name = (upload.name or "")[:255]
            event.save(update_fields=["order_file", "order_file_name", "updated_date"])
        agency.refresh_from_db()
        return JsonResponse(_agency_status_history_payload(agency, request), status=201)
    return method_not_allowed()


@csrf_exempt
def names_collection(request, kind):
    if request.method == "GET":
        items = _list_master_items(kind, request)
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
    from authentication.access import apply_district_scope, apply_project_scope

    from .master_grid import master_base_qs

    by_district = _master_district_stat_map(request)
    qs = apply_district_scope(District.objects.all(), request).order_by("name_en")
    districts = [
        _serialize_district_row(
            d.name_en,
            d.region,
            d.division,
            by_district.get(d.id) or _empty_master_district_stats(),
            aa_in_crore=True,
        )
        for d in qs
    ]
    scoped_projects = apply_project_scope(master_base_qs(), request)
    unassigned_stats = by_district.get(None)
    unassigned = None
    if unassigned_stats and unassigned_stats["project_count"]:
        unassigned = _serialize_district_row(
            "Unassigned", "", "", unassigned_stats, aa_in_crore=True
        )
    return JsonResponse(
        {
            "districts": districts,
            "unassigned": unassigned,
            "total_projects": scoped_projects.count(),
        }
    )


@csrf_exempt
@require_GET
def filter_options(request):
    from authentication.access import apply_district_scope, apply_project_scope

    district = (request.GET.get("district") or "").strip()
    districts = [
        {
            "name": d["name_en"],
            "region": d["region"],
            "division": d["division"],
            "count": d["count"],
        }
        for d in apply_district_scope(
            District.objects.annotate(count=Count("projects")), request
        )
        .order_by("name_en")
        .values("name_en", "region", "division", "count")
    ]
    unassigned_count = apply_project_scope(
        Project.objects.filter(district__isnull=True), request
    ).count()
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
        "district",
        "subdivision",
        "block",
        "panchayat",
        "scheme",
        "facility_type",
        "constituency",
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
    from authentication.access import apply_project_scope

    qs = apply_project_scope(
        Project.objects.select_related(
            "district",
            "subdivision",
            "block",
            "panchayat",
            "scheme",
            "constituency",
        ),
        request,
    )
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
            "subdivision": _facet_values(qs, "subdivision__name_en"),
            "block": _facet_values(qs, "block__name_en"),
            "panchayat": _facet_values(qs, "panchayat__name_en"),
            "ward_no": _facet_values(qs, "ward_no"),
            "location": _facet_values(qs, "location_text"),
            "gps_location": _facet_values(qs, "gps_location"),
            "latitude": _facet_values(qs, "latitude"),
            "longitude": _facet_values(qs, "longitude"),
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
            "nit_publish_date": _facet_values(qs, "nit_publish_date_raw", _iso_date),
            "nit_publish_comment": _facet_values(qs, "nit_publish_comment"),
            "tec_completed": _facet_values(qs, "tec_completed_raw", _iso_date),
            "tec_completed_comment": _facet_values(qs, "tec_completed_comment"),
            "financial_complete": _facet_values(
                qs, "financial_complete_raw", _iso_date
            ),
            "financial_complete_comment": _facet_values(
                qs, "financial_complete_comment"
            ),
            "loa_issued": _facet_values(qs, "loa_issued_raw", _iso_date),
            "loa_issued_file": _facet_values(qs, "loa_issued_file_name"),
            "loa_issued_note": _facet_values(qs, "loa_issued_note"),
            "agency": _facet_values(qs, "agency_name"),
            "agency_notes": _facet_values(qs, "agency_notes"),
            "agreement_amount": _facet_values(qs, "agreement_raw"),
            "agreement_amount_comments": _facet_values(qs, "agreement_amount_comments"),
            "revised_amount": _facet_values(qs, "revised_raw"),
            "agreement_date": _facet_values(qs, "agreement_date_raw", _iso_date),
            "work_order_date": _facet_values(qs, "work_order_date_raw", _iso_date),
            "start_date": _facet_values(qs, "start_raw", _iso_date),
            "duration_tentative": _facet_values(qs, "duration_tentative_raw"),
            "duration_actual": _facet_values(qs, "duration_actual_raw"),
            "completion_date": _facet_values(qs, "completion_raw", _iso_date),
            "actual_completion_date": _facet_values(
                qs, "actual_completion_date", _iso_date
            ),
            "physical_pct": _facet_values(qs, "latest_physical", _fmt_pct),
            "financial_pct": _facet_values(qs, "latest_financial", _fmt_pct),
            "status_label": _status_label_facets(qs),
            "current_status": _facet_values(qs, "latest_status_text"),
            "remarks": _facet_values(qs, "latest_remarks"),
            "expected_completion": _facet_values(
                qs, "expected_completion_raw", _iso_date
            ),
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
            "district",
            "subdivision",
            "block",
            "panchayat",
            "scheme",
            "facility_type",
            "constituency",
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
    elif field == "subdivision":
        if not value.strip():
            project.subdivision = None
        elif not project.district:
            raise FieldEditError("Set the district first")
        else:
            project.subdivision = get_or_create_subdivision(
                project.district, value[:255]
            )
    elif field == "block":
        if not value.strip():
            project.block = None
        elif not project.district:
            raise FieldEditError("Set the district first")
        else:
            project.block = get_or_create_block(project.district, value[:255])
    elif field == "panchayat":
        if not value.strip():
            project.panchayat = None
        elif not project.district:
            raise FieldEditError("Set the district first")
        else:
            project.panchayat = get_or_create_panchayat(project.district, value[:255])
    elif field == "ward_no":
        project.ward_no = value.strip()
    elif field == "location":
        project.location_text = value[:500]
    elif field == "gps_location":
        project.gps_location = value[:255]
    elif field == "latitude":
        project.latitude = value[:40]
    elif field == "longitude":
        project.longitude = value[:40]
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
        amount, _raw = parse_number(value)
        contract.agreement_amount_raw = value
        contract.agreement_amount_rupees = (
            (amount * CR_TO_RUPEES) if amount is not None else None
        )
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
    elif field == "actual_completion_date":
        agreement = (
            ProjectAgreement.objects.filter(project=project)
            .order_by("-agreement_date", "-id")
            .first()
        )
        if agreement is None:
            raise FieldEditError("Add a project agreement first")
        agreement.actual_completion_date = _parse_date(value) if value.strip() else None
        agreement.save()
    elif field in {"physical_pct", "financial_pct", "current_status", "remarks"}:
        snap = _active_snapshot(project)
        prog = _active_progression(project)
        if field == "physical_pct":
            amount, _raw = parse_number(value.replace("%", ""))
            if amount is not None and not Decimal("0") <= amount <= Decimal("100"):
                raise FieldEditError("Physical progress must be between 0 and 100")
            snap.physical_pct = amount
            prog.physical_pct = amount
        elif field == "financial_pct":
            amount, _raw = parse_number(value.replace("%", ""))
            if amount is not None and not Decimal("0") <= amount <= Decimal("100"):
                raise FieldEditError("Financial progress must be between 0 and 100")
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
    role = getattr(user, "role", None)
    return bool(
        user
        and user.is_authenticated
        and (
            role in {AuthUser.Role.ADMIN, getattr(AuthUser.Role, "SU", "SU")}
            or user.is_superuser
        )
    )


def _is_reports_su(user) -> bool:
    return bool(
        user
        and user.is_authenticated
        and getattr(user, "role", None) == getattr(AuthUser.Role, "SU", "SU")
    )


def _can_edit_progressions(user) -> bool:
    from authentication.access import can_edit

    return can_edit(user)


def _deny_report_write(user, operation: str, *dates, created=None, owner=None):
    from authentication.access import can_add, record_mutation_error

    if operation == "add":
        if not can_add(user):
            return JsonResponse({"error": "Add access required"}, status=403)
        return _deny_engineer_outside_month(user, *dates)
    if operation in {"edit", "delete"}:
        message = record_mutation_error(user, operation, created, owner)
        if message:
            return JsonResponse({"error": message}, status=403)
        return None
    return JsonResponse({"error": "Write access required"}, status=403)


def _deny_district_access(user, district_id):
    from authentication.access import can_access_district

    if can_access_district(user, district_id):
        return None
    return JsonResponse({"error": "This district is outside your access"}, status=403)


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
    from authentication.access import can_access_district, can_edit

    if not can_edit(request.user):
        return JsonResponse({"error": "Edit access required"}, status=403)
    if not _is_reports_admin(request.user):
        return JsonResponse({"error": "Admin access required"}, status=403)
    project = (
        Project.objects.filter(pk=project_id)
        .select_related(
            "district",
            "subdivision",
            "block",
            "panchayat",
            "scheme",
            "constituency",
        )
        .first()
    )
    if not project:
        return JsonResponse({"error": "Project not found"}, status=404)
    if not can_access_district(request.user, project.district_id):
        return JsonResponse(
            {"error": "This district is outside your access"}, status=403
        )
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
    from authentication.access import can_add

    if not can_add(request.user):
        return JsonResponse({"error": "Add access required"}, status=403)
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
            from authentication.access import can_access_district

            if not can_access_district(request.user, project.district_id):
                raise FieldEditError("This district is outside your access", 403)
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
    from authentication.access import can_access_district, can_delete

    if not can_delete(request.user):
        return JsonResponse({"error": "Delete access required"}, status=403)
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
    if not can_access_district(request.user, project.district_id):
        return JsonResponse(
            {"error": "This district is outside your access"}, status=403
        )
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


def _stream_project_loa(request, project_id):
    from authentication.access import can_access_district, can_view

    from .models import TenderDetail
    from .stored_files import error_response, file_response

    if not can_view(request.user):
        return error_response("View access required", 403)
    project = Project.objects.filter(pk=project_id).first()
    if not project:
        return error_response("Project not found", 404)
    if not can_access_district(request.user, project.district_id):
        return error_response("View access required", 403)
    stored = project.loa_issued_file
    instance = project
    field_name = "loa_issued_file"
    try:
        has_file = bool(stored and stored.name)
    except ValueError:
        has_file = False
    if not has_file:
        tender = (
            TenderDetail.objects.filter(project_id=project_id)
            .exclude(loa_attachment="")
            .order_by("-id")
            .first()
        )
        if tender is not None:
            stored = tender.loa_attachment
            instance = tender
            field_name = "loa_attachment"
            try:
                has_file = bool(stored and stored.name)
            except ValueError:
                has_file = False
    if not has_file:
        return error_response("File not found", 404)
    try:
        return file_response(instance, field_name, stored)
    except ValueError as exc:
        return error_response(str(exc), 404)


@login_required
@csrf_exempt
def project_loa_file(request, project_id):
    if request.method == "GET":
        return _stream_project_loa(request, project_id)
    if request.method != "POST":
        return method_not_allowed()
    if not _is_reports_admin(request.user):
        return JsonResponse({"error": "Admin access required"}, status=403)
    project = Project.objects.filter(pk=project_id).first()
    if not project:
        return JsonResponse({"error": "Project not found"}, status=404)
    upload = request.FILES.get("file")
    if not upload:
        return JsonResponse({"error": "Choose a LoA file to upload"}, status=400)
    too_large = _reject_large_upload(upload, kind="pdf", noun="LoA file")
    if too_large:
        return too_large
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
                "district",
                "subdivision",
                "block",
                "panchayat",
                "scheme",
                "constituency",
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


def _ingest_batches_payload(request, limit=200):
    qs = (
        ImportBatch.objects.select_related("imported_by")
        .defer("parsed_rows")
        .order_by("-id")
    )
    total = qs.count()
    return {
        "count": total,
        "batches": [_serialize_batch(batch, request) for batch in qs[:limit]],
    }


@login_required
@csrf_exempt
def ingest_upload(request):
    if request.method == "GET":
        return JsonResponse(_ingest_batches_payload(request))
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
            "batch": _serialize_batch(batch, request),
            **_ingest_preview(batch, mapping=mapping),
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


@login_required
@require_GET
def ingest_file(request, batch_id):
    from urllib.parse import quote

    from .stored_files import error_response, file_response, stored_file_present

    batch = ImportBatch.objects.filter(pk=batch_id).first()
    if batch is None:
        return error_response("Batch not found", 404)
    stored = batch.upload
    if not stored_file_present(stored):
        return error_response("File not found", 404)
    try:
        response = file_response(batch, "upload", stored)
    except ValueError as exc:
        return error_response(str(exc), 404)
    name = (
        "".join(
            ch
            for ch in str(batch.source_filename or "import.xlsx")
            if ch not in '"\\\r\n'
        )[:180].strip()
        or "import.xlsx"
    )
    response["Content-Disposition"] = (
        f"attachment; filename=\"{name}\"; filename*=UTF-8''{quote(name)}"
    )
    return response


@csrf_exempt
@require_POST
def ingest_clear(request):
    denied = _admin_guard(request)
    if denied:
        return denied
    body = parse_request_body(request) or {}
    password = str(body.get("password") or "")
    if not password:
        return JsonResponse(
            {"error": "Password is required to clear the register"}, status=400
        )
    if not request.user.check_password(password):
        return JsonResponse({"error": "Invalid password"}, status=403)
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
    return JsonResponse(
        {"batch": _serialize_batch(batch, request), **_ingest_preview(batch)}
    )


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
            "batch": _serialize_batch(batch, request),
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
            {"error": "Batch was rejected", "batch": _serialize_batch(batch, request)},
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
            {
                "error": str(exc),
                "batch": _serialize_batch(batch, request),
                "done": False,
            },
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
            "batch": _serialize_batch(batch, request),
            **result,
        }
    )


@csrf_exempt
@require_GET
def report_preview(request, code):
    code = (code or "").upper()
    as_on = _parse_date(request.GET.get("as_on_date"))
    try:
        return JsonResponse(build_report_preview(code, as_on, request))
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)


PROJECT_EXPORT_COLUMNS = [
    ("district", "District Name"),
    ("constituency", "Vidhan Sabha"),
    ("subdivision", "Sub Division"),
    ("block", "Block"),
    ("panchayat", "Panchayat"),
    ("ward_no", "Ward No."),
    ("location", "Location"),
    ("gps_location", "GPS Location"),
    ("latitude", "Latitude"),
    ("longitude", "Longitude"),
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
    ("actual_completion_date", "Actual Date of Completion"),
]

MASTER_EXPORT_COLUMNS = [
    ("district", "District Name"),
    ("constituency", "Vidhan Sabha"),
    ("subdivision", "Subdivision"),
    ("block", "Block"),
    ("panchayat", "Panchayat"),
    ("ward_no", "Ward"),
    ("location", "Location"),
    ("project_name", "Name of Project"),
    ("fund", "Source of Fund"),
    ("aa_amount", "A. A Amount (Cr)"),
    ("aa_amount_comments", "A.A Comments"),
    ("revised_aa_amount", "Revised A.A. Amount (In Cr.)"),
    ("nit_publish_date", "NIT Publish Date"),
    ("tec_completed", "TEC Completed"),
    ("financial_complete", "Financial Complete"),
    ("loa_issued", "LoA Issued"),
    ("agency", "Name of Agency"),
    ("agency_notes", "Agency Notes"),
    ("agreement_amount", "Agreement Amount (Cr.)"),
    ("agreement_amount_comments", "Agreement Amount Comments"),
    ("revised_amount", "Revised Amount (In Cr.)"),
    ("agreement_date", "Agreement Date"),
    ("work_order_date", "Work Order Date"),
    ("start_date", "Date of Start"),
    ("duration_tentative", "Duration \n In Month"),
    ("completion_date", "Date of Completion"),
    ("physical_pct", "Present Physical (%)"),
    ("financial_pct", "Present Financial (%)"),
    ("previous_physical_pct", "Previous Physical \n (%)"),
    ("previous_financial_pct", "Previous Financial \n (%)"),
    ("difference_physical_pct", "Difference in Physical (%)"),
    ("difference_financial_pct", "Difference in Financial (%)"),
    ("current_status", "Current Status"),
    ("remarks", "Remarks"),
    ("expected_completion", "Expected date of Completion"),
    ("actual_completion_date", "Actual Date of Completion"),
    ("land_issue_details", "Land Issue Details"),
    ("bill_amount_hq", "Bill Amount Submitted in (HQ)"),
    ("bill_submitted_date", "Date of Bill Submitted"),
    ("expenditure", "Financial expenditure incurred (in Cr.)"),
    ("fund_requirement", "Up to Date Fund required in current month (In Cr)"),
    ("fund_requirement_2026_09", "Fund requirement for September'26 (In Cr)"),
    ("fund_requirement_2026_10", "Fund requirement for October'26 (In Cr)"),
    ("fund_requirement_2026_11", "Fund requirement for November'26 (In Cr)"),
    ("fund_requirement_2026_12", "Fund requirement for December'26 (In Cr)"),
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
    from .abstract import STATUS_PRIORITY_SORT_KEY, status_display_rank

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
    sort_key = (sort_key or "").strip()
    if not sort_key or sort_key == STATUS_PRIORITY_SORT_KEY or sort_key == "sl_no":
        rows = sorted(
            rows,
            key=lambda row: (
                status_display_rank(row.get("status") or ""),
                str(row.get("district") or "").lower(),
                str(row.get("project_name") or "").lower(),
                row.get("id") or 0,
            ),
        )
    else:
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
        "district",
        "subdivision",
        "block",
        "panchayat",
        "scheme",
        "facility_type",
        "constituency",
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
    from .column_layouts import ordered_column_pairs

    return _xlsx_response(
        ordered_column_pairs("projects", list(PROJECT_EXPORT_COLUMNS)),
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
    sheet = (payload.get("sheet") or "").strip()
    if code in {"ABS", "ABSTRACT", "R14"}:
        from .abstract import export_abstract_preview

        try:
            return export_abstract_preview(
                as_on, sheet, request, payload.get("filters")
            )
        except ValueError as exc:
            return JsonResponse({"error": str(exc)}, status=400)
    try:
        preview = build_report_preview(code, as_on, request)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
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
        request,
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
                request,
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


def _serialize_presentation_preset_row(row):
    item = serialize_presentation_preset(row)
    item["created_date"] = _fmt_dt(row.created_date)
    item["updated_date"] = _fmt_dt(row.updated_date)
    return item


@login_required
@csrf_exempt
@require_GET
def presentations_meta_view(request):
    return JsonResponse(presentation_meta(request))


@login_required
@csrf_exempt
@require_POST
def presentations_setup(request):
    payload = parse_request_body(request) or {}
    as_on = _parse_date(payload.get("as_on_date"))
    try:
        return JsonResponse(
            build_presentation_setup(
                as_on,
                payload.get("setup_filters"),
                request,
            )
        )
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)


@login_required
@csrf_exempt
@require_POST
def presentations_photos(request):
    payload = parse_request_body(request) or {}
    as_on = _parse_date(payload.get("as_on_date"))
    try:
        return JsonResponse(
            build_presentation_photos(
                as_on,
                payload.get("setup_filters"),
                payload.get("photo_filters"),
                request,
                payload.get("limit") or 200,
            )
        )
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)


def _presentation_payload(request):
    payload = parse_request_body(request) or {}
    as_on = _parse_date(payload.get("as_on_date"))
    settings = payload.get("settings") or {}
    if payload.get("title") and isinstance(settings, dict) and not settings.get("title"):
        settings = {**settings, "title": payload.get("title")}
    preview = build_presentation_preview(
        payload.get("template"),
        payload.get("title") or "",
        as_on,
        payload.get("setup_filters"),
        settings,
        request,
    )
    return payload, as_on, preview, settings


def _public_presentation_preview(preview):
    """Drop heavy logo bytes from the JSON preview; export still rebuilds with settings."""
    data = dict(preview or {})
    slides = []
    has_logo = False
    for slide in data.get("slides") or []:
        item = dict(slide)
        if item.get("logo_data_url"):
            has_logo = True
            item["has_logo"] = True
            item["logo_data_url"] = ""
        slides.append(item)
    data["slides"] = slides
    settings = dict(data.get("settings") or {})
    if settings.get("logo_data_url"):
        has_logo = True
        settings["logo_data_url"] = ""
        settings["logo_set"] = True
    data["settings"] = settings
    data["has_logo"] = has_logo
    return data


@login_required
@csrf_exempt
@require_POST
def presentations_preview(request):
    try:
        _payload, _as_on, preview, _settings = _presentation_payload(request)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse(_public_presentation_preview(preview))


@login_required
@csrf_exempt
@require_POST
def presentations_export(request):
    try:
        payload, as_on, preview, settings = _presentation_payload(request)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    try:
        return presentation_pptx_response(preview, as_on, settings=settings)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)


@login_required
@csrf_exempt
def presentations_presets(request):
    if request.method == "GET":
        rows = PresentationPreset.objects.select_related("created_by")
        return JsonResponse(
            {"items": [_serialize_presentation_preset_row(row) for row in rows]}
        )
    if request.method != "POST":
        return method_not_allowed()
    payload = parse_request_body(request) or {}
    try:
        fields = presentation_preset_config(payload)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    row = PresentationPreset.objects.create(created_by=request.user, **fields)
    return JsonResponse(
        {"item": _serialize_presentation_preset_row(row)},
        status=201,
    )


def _presentation_preset_or_404(preset_id):
    try:
        return PresentationPreset.objects.select_related("created_by").get(pk=preset_id)
    except PresentationPreset.DoesNotExist:
        return None


@login_required
@csrf_exempt
@require_POST
def presentations_preset_item(request, preset_id):
    row = _presentation_preset_or_404(preset_id)
    if row is None:
        return JsonResponse({"error": "Saved presentation not found."}, status=404)
    payload = parse_request_body(request) or {}
    try:
        fields = presentation_preset_config(payload)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    for key, value in fields.items():
        setattr(row, key, value)
    row.save()
    return JsonResponse({"item": _serialize_presentation_preset_row(row)})


@login_required
@csrf_exempt
@require_POST
def presentations_preset_delete(request, preset_id):
    row = _presentation_preset_or_404(preset_id)
    if row is None:
        return JsonResponse({"error": "Saved presentation not found."}, status=404)
    row.delete()
    return JsonResponse({"message": "Saved presentation removed.", "id": preset_id})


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
            {"error": "as_on_date (DD/MM/YYYY) is required"}, status=400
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
                "as_on_date": serialize_date(run.as_on_date),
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
            "as_on_date": serialize_date(r.as_on_date),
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


def _media_abs(request, field):
    from .stored_files import stored_file_url

    return stored_file_url(request, field)


@require_GET
def stored_file(request, token=""):
    from .stored_files import (error_response, file_response,
                               resolve_stored_file)

    if not request.user.is_authenticated:
        return error_response("Login required", 401)
    token = (request.GET.get("t") or token or "").strip()
    if not token:
        return error_response("Invalid file link", 404)
    try:
        instance, field_name, stored = resolve_stored_file(request.user, token)
    except PermissionError:
        return error_response("View access required", 403)
    except ValueError as exc:
        return error_response(str(exc), 404)
    try:
        return file_response(instance, field_name, stored)
    except ValueError as exc:
        return error_response(str(exc), 404)


def _google_maps_url(lat, lng) -> str:
    if lat in (None, "") or lng in (None, ""):
        return ""
    return f"https://www.google.com/maps?q={lat},{lng}"


def _serialize_progression_photo(request, photo: ProgressionPhoto):
    lat = "" if photo.latitude is None else str(photo.latitude)
    lng = "" if photo.longitude is None else str(photo.longitude)
    return {
        "id": photo.id,
        "url": _media_abs(request, photo.image),
        "caption": photo.caption,
        "original_name": photo.original_name,
        "latitude": lat,
        "longitude": lng,
        "address": photo.address,
        "map_url": _google_maps_url(lat, lng),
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
        "report_date": serialize_date(row.report_date),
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
        "created_by_id": row.created_by_id,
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


def _progression_spend_limit_rupees(project_id):
    contract = (
        Contract.objects.filter(project_id=project_id, is_active=True)
        .order_by("-id")
        .first()
    )
    if not contract:
        return Decimal("0")
    return (contract.agreement_amount_rupees or Decimal("0")) + (
        contract.revised_amount_rupees or Decimal("0")
    )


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
    for value, label in (
        (row.physical_pct, "Physical progress"),
        (row.financial_pct, "Financial progress"),
    ):
        if value is not None and (value < Decimal("0") or value > Decimal("100")):
            raise FieldEditError(f"{label} must be between 0 and 100")
    if row.amount_spent_rupees is not None:
        if row.amount_spent_rupees < 0:
            raise FieldEditError("Expenditure amount cannot be negative")
        limit = _progression_spend_limit_rupees(row.project_id)
        if row.amount_spent_rupees > limit:
            raise FieldEditError(
                "Expenditure amount cannot exceed agreement amount plus revised amount "
                f"({_fmt_cr(limit)} Cr.)"
            )


def _upload_error(upload, *, kind=None, noun=None):
    return upload_error(upload, kind=kind, noun=noun)


def _reject_large_upload(upload, *, kind=None, noun=None):
    error = _upload_error(upload, kind=kind, noun=noun)
    if error:
        return JsonResponse({"error": error}, status=400)
    return None


@login_required
@csrf_exempt
def project_progressions(request, project_id):
    project = Project.objects.filter(pk=project_id).first()
    if not project:
        return JsonResponse({"error": "Project not found"}, status=404)
    blocked = _deny_district_access(request.user, project.district_id)
    if blocked:
        return blocked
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
        blocked = _deny_district_access(request.user, project.district_id)
        if blocked:
            return blocked
        body = parse_request_body(request) or {}
        report_date = _parse_date(body.get("report_date")) or timezone.localdate()
        denied = _deny_report_write(request.user, "add", report_date)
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
            from .projections import recalculate_project_projections

            recalculate_project_projections(project.id)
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
    blocked = _deny_district_access(request.user, row.project.district_id)
    if blocked:
        return blocked
    denied = _deny_report_write(
        request.user,
        "edit",
        row.report_date,
        new_date,
        created=row.created_date,
        owner=row.created_by_id,
    )
    if denied:
        return denied
    try:
        _apply_progression_payload(row, body)
        row.save()
        _sync_snapshot_from_progression(row)
        from .projections import recalculate_project_projections

        recalculate_project_projections(row.project_id)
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
    blocked = _deny_district_access(request.user, row.project.district_id)
    if blocked:
        return blocked
    denied = _deny_report_write(
        request.user,
        "delete",
        row.report_date,
        created=row.created_date,
        owner=row.created_by_id,
    )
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
    project_id = row.project_id
    row.delete()
    from .projections import recalculate_project_projections

    recalculate_project_projections(project_id)
    return JsonResponse({"message": "Progression report deleted"})


def _save_progression_photo(request, row: ProjectProgression):
    upload = request.FILES.get("file") or request.FILES.get("image")
    if not upload:
        return JsonResponse({"error": "Choose a photo to upload"}, status=400)
    too_large = _reject_large_upload(upload, kind="image", noun="Photo")
    if too_large:
        return too_large
    if row.photos.count() >= PROGRESSION_PHOTO_LIMIT:
        return JsonResponse(
            {"error": f"At most {PROGRESSION_PHOTO_LIMIT} photos per report"},
            status=400,
        )
    try:
        latitude = parse_decimal(request.POST.get("latitude"))
        longitude = parse_decimal(request.POST.get("longitude"))
    except (InvalidOperation, ValueError, TypeError):
        latitude = None
        longitude = None
    photo = ProgressionPhoto.objects.create(
        progression=row,
        image=upload,
        caption=str(request.POST.get("caption") or "")[:255],
        original_name=(upload.name or "")[:255],
        latitude=latitude,
        longitude=longitude,
        address=str(request.POST.get("address") or "")[:500],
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
    too_large = _reject_large_upload(upload, kind="pdf", noun="File")
    if too_large:
        return too_large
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
    blocked = _deny_district_access(request.user, row.project.district_id)
    if blocked:
        return blocked
    denied = _deny_report_write(
        request.user,
        "edit",
        row.report_date,
        created=row.created_date,
        owner=row.created_by_id,
    )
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
    blocked = _deny_district_access(request.user, row.project.district_id)
    if blocked:
        return blocked
    denied = _deny_report_write(
        request.user,
        "edit",
        row.report_date,
        created=row.created_date,
        owner=row.created_by_id,
    )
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
    blocked = _deny_district_access(request.user, row.project.district_id)
    if blocked:
        return blocked
    denied = _deny_report_write(
        request.user,
        "edit",
        row.report_date,
        created=row.created_date,
        owner=row.created_by_id,
    )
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
    blocked = _deny_district_access(request.user, row.project.district_id)
    if blocked:
        return blocked
    denied = _deny_report_write(
        request.user,
        "edit",
        row.report_date,
        created=row.created_date,
        owner=row.created_by_id,
    )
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


def _serialize_financial_report(row: ProjectBill, request=None):
    actor = ""
    if row.created_by_id and row.created_by:
        actor = row.created_by.get_full_name() or row.created_by.username
    project = row.project
    proof_url = _media_abs(request, row.attachment) if row.attachment else ""
    payment = (
        row.payments.order_by("-payment_date", "-id").first()
        if hasattr(row, "payments")
        else None
    )
    return {
        "id": row.id,
        "project_id": row.project_id,
        "project_name": project.project_name if project else "",
        "district": project.district.name_en if project and project.district else "",
        "project_group_name": (project.project_group_name or "") if project else "",
        "linked_to": "project",
        "bill_amount": _fmt_cr(row.amount_submitted_hq),
        "bill_amount_hq": _fmt_cr(row.amount_submitted_hq),
        "bill_proof": row.attachment_name
        or (Path(row.attachment.name).name if row.attachment else ""),
        "bill_proof_url": proof_url,
        "bill_date": _iso_date(row.ra_bill_date),
        "bill_submitted_date": _iso_date(row.submitted_date),
        "bill_reimbursed_date": _iso_date(
            payment.payment_date if payment else None
        ),
        "remarks": "",
        "created_date": _fmt_dt(row.created_on),
        "updated_date": _fmt_dt(row.updated_on),
        "created_by": actor,
        "created_by_id": row.created_by_id,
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
        "created_by_id": row.created_by_id,
    }


def _financial_qs_for_project(project: Project):
    return ProjectBill.objects.filter(project=project).select_related(
        "project", "project__district", "created_by"
    ).prefetch_related("payments")


def _forecast_qs_for_project(project: Project):
    return FinancialForecast.objects.filter(project=project).select_related(
        "project", "project__district", "created_by"
    )


def _apply_financial_payload(row: ProjectBill, body: dict):
    if "bill_submitted_date" in body:
        parsed = _parse_date(body.get("bill_submitted_date"))
        if not parsed:
            raise FieldEditError("Bill submitted date is required", 400)
        row.submitted_date = parsed
    if "bill_date" in body:
        row.ra_bill_date = _parse_date(body.get("bill_date"))
    if "bill_reimbursed_date" in body:
        paid_on = _parse_date(body.get("bill_reimbursed_date"))
        payment = (
            row.payments.order_by("-payment_date", "-id").first() if row.pk else None
        )
        if paid_on is None and payment is not None:
            payment.payment_date = None
            payment.save(update_fields=["payment_date", "updated_on"])
        elif paid_on is not None:
            if payment is None:
                if not row.pk:
                    row.save()
                payment = ProjectBillPayment(
                    project_id=row.project_id,
                    bill=row,
                    created_by=row.created_by,
                )
            payment.payment_date = paid_on
            if payment.amount_paid is None:
                payment.amount_paid = row.amount_submitted_hq
            payment.save()
    amount_raw = body.get("bill_amount", body.get("bill_amount_hq"))
    if "bill_amount" in body or "bill_amount_hq" in body:
        rupees, _raw = _cr_from_input(amount_raw)
        row.amount_submitted_hq = rupees


def _apply_bill_proof(row: ProjectBill, request, body: dict):
    remove = str(body.get("remove_bill_proof") or "").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    if remove:
        if row.attachment:
            try:
                row.attachment.delete(save=False)
            except OSError:
                pass
        row.attachment = ""
        row.attachment_name = ""
        return
    upload = request.FILES.get("bill_proof") or request.FILES.get("file")
    if not upload:
        return
    error = _upload_error(upload, noun="Bill proof")
    if error:
        raise FieldEditError(error, 400)
    if row.attachment:
        try:
            row.attachment.delete(save=False)
        except OSError:
            pass
    row.attachment = upload
    row.attachment_name = (upload.name or "")[:255]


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
    from authentication.access import apply_project_scope

    today = timezone.localdate()
    current = today.replace(day=1)
    selected = _parse_month_param(request.GET.get("month"))
    if selected is None:
        latest = (
            apply_project_scope(
                ProjectBill.objects.all(), request, field="project__district_id"
            )
            .order_by("-submitted_date")
            .values_list("submitted_date", flat=True)
            .first()
        )
        selected = latest.replace(day=1) if latest else current
    selected_end = _shift_month(selected, 1)
    history_start = _shift_month(current, -17)
    month_counts = {}
    for row in (
        apply_project_scope(
            ProjectBill.objects.filter(submitted_date__gte=history_start),
            request,
            field="project__district_id",
        )
        .annotate(month=TruncMonth("submitted_date"))
        .values("month")
        .annotate(
            reports=Count("id"),
            bill_amount_hq=Sum("amount_submitted_hq"),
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
    month_qs = apply_project_scope(
        ProjectBill.objects.filter(
            submitted_date__gte=selected, submitted_date__lt=selected_end
        ),
        request,
        field="project__district_id",
    )
    month_agg = month_qs.aggregate(
        reports=Count("id"),
        projects=Count("project_id", distinct=True),
        bill_amount_hq=Sum("amount_submitted_hq"),
        groups=Count(
            "project__project_group_name",
            filter=~Q(project__project_group_name=""),
            distinct=True,
        ),
    )
    totals = apply_project_scope(
        ProjectBill.objects.all(), request, field="project__district_id"
    ).aggregate(
        reports=Count("id"),
        projects=Count("project_id", distinct=True),
        bill_amount_hq=Sum("amount_submitted_hq"),
    )
    group_rows = [
        {
            "name": row["project__project_group_name"] or "Unassigned",
            "reports": row["reports"],
            "bill_amount_hq": _fmt_cr(row["bill_amount_hq"]),
        }
        for row in (
            month_qs.exclude(project__project_group_name="")
            .values("project__project_group_name")
            .annotate(
                reports=Count("id"),
                bill_amount_hq=Sum("amount_submitted_hq"),
            )
            .order_by("-reports", "project__project_group_name")
        )
    ]
    recent = [
        _serialize_financial_report(row, request)
        for row in month_qs.select_related(
            "project", "project__district", "created_by"
        )
        .prefetch_related("payments")
        .order_by("-submitted_date", "-id")[:80]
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
    return (
        ProjectBill.objects.select_related(
            "project", "project__district", "created_by"
        )
        .prefetch_related("payments")
        .get(pk=pk)
    )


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
        from authentication.access import apply_project_scope

        qs = apply_project_scope(
            ProjectBill.objects.select_related(
                "project", "project__district", "created_by"
            ).prefetch_related("payments"),
            request,
            field="project__district_id",
        ).order_by("-submitted_date", "-id")
        group = (request.GET.get("group") or "").strip()
        if group:
            qs = qs.filter(project__project_group_name__iexact=group)
        return JsonResponse(
            {"items": [_serialize_financial_report(row, request) for row in qs[:200]]}
        )
    if request.method != "POST":
        return method_not_allowed()
    body = parse_request_body(request) or {}
    try:
        project, _group = _resolve_financial_link(body)
        report_date = (
            _parse_date(body.get("bill_submitted_date")) or timezone.localdate()
        )
        denied = _deny_report_write(request.user, "add", report_date)
        if denied:
            return denied
        if project:
            blocked = _deny_district_access(request.user, project.district_id)
            if blocked:
                return blocked
        row = ProjectBill(
            project=project,
            submitted_date=report_date,
            created_by=request.user,
        )
        _persist_financial_report(row, request, body)
        if not row.submitted_date:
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
        ProjectBill.objects.select_related(
            "project", "project__district", "created_by"
        )
        .prefetch_related("payments")
        .filter(pk=report_id)
        .first()
    )
    if not row:
        return JsonResponse({"error": "Financial report not found"}, status=404)
    blocked = _deny_district_access(
        request.user, row.project.district_id if row.project_id else None
    )
    if blocked:
        return blocked
    if request.method == "GET":
        return JsonResponse({"item": _serialize_financial_report(row, request)})
    if request.method != "POST":
        return method_not_allowed()
    body = parse_request_body(request) or {}
    new_date = (
        _parse_date(body.get("bill_submitted_date"))
        if "bill_submitted_date" in body
        else row.submitted_date
    )
    blocked = _deny_district_access(
        request.user, row.project.district_id if row.project_id else None
    )
    if blocked:
        return blocked
    denied = _deny_report_write(
        request.user,
        "edit",
        row.submitted_date,
        new_date,
        created=row.created_on,
        owner=row.created_by_id,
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
    row = ProjectBill.objects.filter(pk=report_id).first()
    if not row:
        return JsonResponse({"error": "Financial report not found"}, status=404)
    blocked = _deny_district_access(
        request.user, row.project.district_id if row.project_id else None
    )
    if blocked:
        return blocked
    denied = _deny_report_write(
        request.user,
        "delete",
        row.submitted_date,
        created=row.created_on,
        owner=row.created_by_id,
    )
    if denied:
        return denied
    if row.attachment:
        try:
            row.attachment.delete(save=False)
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
    blocked = _deny_district_access(request.user, project.district_id)
    if blocked:
        return blocked
    if request.method == "GET":
        rows = _financial_qs_for_project(project).order_by("-submitted_date", "-id")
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
        linked, _group = _resolve_financial_link(body, project=project)
        report_date = (
            _parse_date(body.get("bill_submitted_date")) or timezone.localdate()
        )
        denied = _deny_report_write(request.user, "add", report_date)
        if denied:
            return denied
        blocked = _deny_district_access(request.user, (linked or project).district_id)
        if blocked:
            return blocked
        row = ProjectBill(
            project=linked,
            submitted_date=report_date,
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
        from authentication.access import apply_project_scope

        qs = apply_project_scope(
            FinancialForecast.objects.select_related(
                "project", "project__district", "created_by"
            ),
            request,
            field="project__district_id",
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
        denied = _deny_report_write(request.user, "add", fund_month, exp_month)
        if denied:
            return denied
        if project:
            blocked = _deny_district_access(request.user, project.district_id)
            if blocked:
                return blocked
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
    blocked = _deny_district_access(
        request.user, row.project.district_id if row.project_id else None
    )
    if blocked:
        return blocked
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
    blocked = _deny_district_access(
        request.user, row.project.district_id if row.project_id else None
    )
    if blocked:
        return blocked
    denied = _deny_report_write(
        request.user,
        "edit",
        row.fund_required_month,
        new_month,
        row.expenditure_as_of_month,
        new_exp,
        created=row.created_date,
        owner=row.created_by_id,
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
    blocked = _deny_district_access(
        request.user, row.project.district_id if row.project_id else None
    )
    if blocked:
        return blocked
    denied = _deny_report_write(
        request.user,
        "delete",
        row.fund_required_month,
        row.expenditure_as_of_month,
        created=row.created_date,
        owner=row.created_by_id,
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
    blocked = _deny_district_access(request.user, project.district_id)
    if blocked:
        return blocked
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
        denied = _deny_report_write(request.user, "add", fund_month, exp_month)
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


@login_required
@csrf_exempt
def column_layouts(request):
    from .column_layouts import report_specs, serialize_layout
    from .models import ReportColumnLayout

    if request.method != "GET":
        return method_not_allowed()
    saved = {
        row.code: {
            "column_keys": row.column_keys,
            "hidden_keys": row.hidden_keys if isinstance(row.hidden_keys, list) else [],
        }
        for row in ReportColumnLayout.objects.all()
    }
    items = []
    for spec in report_specs():
        row = saved.get(spec["code"]) or {}
        payload = serialize_layout(
            spec["code"],
            row.get("column_keys"),
            row.get("hidden_keys"),
        )
        if payload:
            items.append(payload)
    return JsonResponse({"items": items, "can_edit": _is_reports_su(request.user)})


@login_required
@csrf_exempt
def column_layout_item(request, code):
    from .column_layouts import (
        serialize_layout,
        sync_interactive_preset_columns,
        validate_column_keys,
        validate_hidden_keys,
    )
    from .models import ReportColumnLayout

    code = (code or "").strip()
    if request.method == "GET":
        payload = serialize_layout(code)
        if not payload:
            return JsonResponse({"error": "Unknown report"}, status=404)
        payload["can_edit"] = _is_reports_su(request.user)
        return JsonResponse(payload)
    if request.method != "POST":
        return method_not_allowed()
    if not _is_reports_su(request.user):
        return JsonResponse({"error": "Super User access required"}, status=403)
    body = parse_request_body(request) or {}
    try:
        keys = validate_column_keys(code, body.get("column_keys"))
        hidden = validate_hidden_keys(code, body.get("hidden_keys"), keys)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    row, _created = ReportColumnLayout.objects.update_or_create(
        code=code,
        defaults={
            "column_keys": keys,
            "hidden_keys": hidden,
            "updated_by": request.user,
        },
    )
    sync_interactive_preset_columns(code, keys, hidden)
    payload = serialize_layout(code, row.column_keys, row.hidden_keys)
    payload["can_edit"] = True
    return JsonResponse(payload)


def _serialize_agency_type(item):
    seeded = {(code or "").upper() for code, _name in DEFAULT_AGENCY_TYPES}
    agencies = getattr(item, "agency_count", None)
    if agencies is None:
        agencies = item.agencies.count()
    return {
        "id": item.id,
        "name": item.name,
        "code": item.code,
        "sort_order": item.sort_order,
        "is_active": item.is_active,
        "agencies": agencies,
        "seeded": (item.code or "").upper() in seeded,
    }


def _agency_type_code(name: str) -> str:
    text = re.sub(r"[^A-Za-z0-9]+", "_", (name or "").strip()).strip("_").upper()
    return (text or "TYPE")[:40]


def _unique_agency_type_code(name: str, *, exclude_id=None) -> str:
    base = _agency_type_code(name)
    code = base
    n = 2
    qs = AgencyType.objects.all()
    if exclude_id:
        qs = qs.exclude(pk=exclude_id)
    while qs.filter(code=code).exists():
        suffix = f"_{n}"
        code = f"{base[: 40 - len(suffix)]}{suffix}"
        n += 1
    return code


def _agency_type_qs():
    return AgencyType.objects.annotate(agency_count=Count("agencies")).order_by(
        "sort_order", "name"
    )


@login_required
@csrf_exempt
def software_settings(request):
    from .software_settings import (save_file_upload_limits,
                                    save_presentation_default_logo,
                                    save_tender_agency_statuses,
                                    serialize_software_settings)

    if request.method == "GET":
        return JsonResponse(
            serialize_software_settings(can_edit=_is_reports_su(request.user))
        )
    if request.method != "POST":
        return method_not_allowed()
    if not _is_reports_su(request.user):
        return JsonResponse({"error": "Super User access required"}, status=403)
    body = parse_request_body(request) or {}
    if "tender_agency_statuses" in body:
        save_tender_agency_statuses(
            body.get("tender_agency_statuses"), user=request.user
        )
    if any(key in body for key in ("max_image_mb", "max_pdf_mb", "file_upload_limits")):
        try:
            save_file_upload_limits(body, user=request.user)
        except ValueError as exc:
            return JsonResponse({"error": str(exc)}, status=400)
    if any(
        key in body
        for key in (
            "presentation_logo_data_url",
            "presentation_logo_name",
            "clear_presentation_logo",
            "presentation_logo",
        )
    ):
        try:
            save_presentation_default_logo(body, user=request.user)
        except ValueError as exc:
            return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse(serialize_software_settings(can_edit=True))


@login_required
@csrf_exempt
def agency_types(request):
    if request.method == "GET":
        return JsonResponse(
            {
                "items": [_serialize_agency_type(item) for item in _agency_type_qs()],
                "can_edit": _is_reports_su(request.user),
            }
        )
    if request.method != "POST":
        return method_not_allowed()
    if not _is_reports_su(request.user):
        return JsonResponse({"error": "Super User access required"}, status=403)
    body = parse_request_body(request) or {}
    name = _clean_name(body.get("name"))
    if not name:
        return JsonResponse({"error": "Company type name is required"}, status=400)
    if AgencyType.objects.filter(name__iexact=name).exists():
        return JsonResponse({"error": "That company type already exists"}, status=409)
    requested = _clean_name(body.get("code")).upper().replace(" ", "_")
    code = requested[:40] if requested else _unique_agency_type_code(name)
    if AgencyType.objects.filter(code__iexact=code).exists():
        if requested:
            return JsonResponse(
                {"error": "That company type code already exists"}, status=409
            )
        code = _unique_agency_type_code(name)
    last = AgencyType.objects.order_by("-sort_order").first()
    obj = AgencyType.objects.create(
        name=name,
        code=code,
        sort_order=parse_int(body.get("sort_order"))
        or ((last.sort_order + 1) if last else 1),
        is_active=parse_bool(body.get("is_active"), True),
    )
    record_activity(
        actor=request.user,
        source=ActivitySource.CELL,
        entity_type="agency_type",
        entity_id=obj.id,
        entity_label=obj.name,
        field="name",
        old_value="",
        new_value=obj.name,
        meta={"action": "create"},
    )
    return JsonResponse({"item": _serialize_agency_type(obj)}, status=201)


@login_required
@csrf_exempt
@require_POST
def agency_type_item(request, pk):
    if not _is_reports_su(request.user):
        return JsonResponse({"error": "Super User access required"}, status=403)
    obj = AgencyType.objects.filter(pk=pk).first()
    if not obj:
        return JsonResponse({"error": "Company type not found"}, status=404)
    body = parse_request_body(request) or {}
    name = _clean_name(body.get("name", obj.name))
    if not name:
        return JsonResponse({"error": "Company type name is required"}, status=400)
    if AgencyType.objects.exclude(pk=pk).filter(name__iexact=name).exists():
        return JsonResponse({"error": "That company type already exists"}, status=409)
    old_name, old_active = obj.name, obj.is_active
    obj.name = name
    if "code" in body:
        code = _clean_name(body.get("code")).upper().replace(" ", "_")[:40] or obj.code
        if AgencyType.objects.exclude(pk=pk).filter(code__iexact=code).exists():
            return JsonResponse(
                {"error": "That company type code already exists"}, status=409
            )
        obj.code = code
    if "sort_order" in body:
        obj.sort_order = parse_int(body.get("sort_order")) or 0
    if "is_active" in body:
        obj.is_active = parse_bool(body.get("is_active"), obj.is_active)
    obj.save()
    _log_master_change(
        request, "agency_type", obj, obj.name, "name", old_name, obj.name
    )
    _log_master_change(
        request,
        "agency_type",
        obj,
        obj.name,
        "is_active",
        "Yes" if old_active else "No",
        "Yes" if obj.is_active else "No",
    )
    return JsonResponse({"item": _serialize_agency_type(obj)})


@login_required
@csrf_exempt
@require_POST
def agency_type_delete(request, pk):
    if not _is_reports_su(request.user):
        return JsonResponse({"error": "Super User access required"}, status=403)
    obj = AgencyType.objects.filter(pk=pk).first()
    if not obj:
        return JsonResponse({"error": "Company type not found"}, status=404)
    count = obj.agencies.count()
    if count:
        word = "agency" if count == 1 else "agencies"
        return JsonResponse(
            {
                "error": (
                    f"This company type is used by {count} {word}. "
                    "Move those agencies first."
                )
            },
            status=409,
        )
    label = obj.name
    obj_id = obj.id
    try:
        obj.delete()
    except ProtectedError:
        return JsonResponse(
            {"error": "This company type is still in use and cannot be removed."},
            status=409,
        )
    record_activity(
        actor=request.user,
        source=ActivitySource.CELL,
        entity_type="agency_type",
        entity_id=obj_id,
        entity_label=label,
        field="",
        old_value=label,
        new_value="",
        meta={"action": "delete"},
    )
    return JsonResponse({"message": "Removed company type", "id": obj_id})


def _serialize_consultant_type(item):
    seeded = {name.casefold() for name in DEFAULT_CONSULTANT_TYPES}
    consultants = getattr(item, "consultant_count", None)
    if consultants is None:
        consultants = item.consultants.count()
    return {
        "id": item.id,
        "name": item.name,
        "is_active": item.is_active,
        "consultants": consultants,
        "seeded": (item.name or "").casefold() in seeded,
    }


def _consultant_type_qs():
    return ConsultantType.objects.annotate(
        consultant_count=Count("consultants")
    ).order_by("name")


@login_required
@csrf_exempt
def consultant_types(request):
    if request.method == "GET":
        return JsonResponse(
            {
                "items": [
                    _serialize_consultant_type(item) for item in _consultant_type_qs()
                ],
                "can_edit": _is_reports_su(request.user),
            }
        )
    if request.method != "POST":
        return method_not_allowed()
    if not _is_reports_su(request.user):
        return JsonResponse({"error": "Super User access required"}, status=403)
    body = parse_request_body(request) or {}
    name = _clean_name(body.get("name"))
    if not name:
        return JsonResponse({"error": "Consultant type name is required"}, status=400)
    if ConsultantType.objects.filter(name__iexact=name).exists():
        return JsonResponse(
            {"error": "That consultant type already exists"}, status=409
        )
    obj = ConsultantType.objects.create(
        name=name, is_active=parse_bool(body.get("is_active"), True)
    )
    record_activity(
        actor=request.user,
        source=ActivitySource.CELL,
        entity_type="consultant_type",
        entity_id=obj.id,
        entity_label=obj.name,
        field="name",
        old_value="",
        new_value=obj.name,
        meta={"action": "create"},
    )
    return JsonResponse({"item": _serialize_consultant_type(obj)}, status=201)


@login_required
@csrf_exempt
@require_POST
def consultant_type_item(request, pk):
    if not _is_reports_su(request.user):
        return JsonResponse({"error": "Super User access required"}, status=403)
    obj = ConsultantType.objects.filter(pk=pk).first()
    if not obj:
        return JsonResponse({"error": "Consultant type not found"}, status=404)
    body = parse_request_body(request) or {}
    name = _clean_name(body.get("name", obj.name))
    if not name:
        return JsonResponse({"error": "Consultant type name is required"}, status=400)
    if ConsultantType.objects.exclude(pk=pk).filter(name__iexact=name).exists():
        return JsonResponse(
            {"error": "That consultant type already exists"}, status=409
        )
    old_name, old_active = obj.name, obj.is_active
    obj.name = name
    if "is_active" in body:
        obj.is_active = parse_bool(body.get("is_active"), obj.is_active)
    obj.save()
    _log_master_change(
        request, "consultant_type", obj, obj.name, "name", old_name, obj.name
    )
    _log_master_change(
        request,
        "consultant_type",
        obj,
        obj.name,
        "is_active",
        "Yes" if old_active else "No",
        "Yes" if obj.is_active else "No",
    )
    return JsonResponse({"item": _serialize_consultant_type(obj)})


@login_required
@csrf_exempt
@require_POST
def consultant_type_delete(request, pk):
    if not _is_reports_su(request.user):
        return JsonResponse({"error": "Super User access required"}, status=403)
    obj = ConsultantType.objects.filter(pk=pk).first()
    if not obj:
        return JsonResponse({"error": "Consultant type not found"}, status=404)
    count = obj.consultants.count()
    assigned = obj.project_consultants.count()
    if count or assigned:
        word = "consultant" if count == 1 else "consultants"
        return JsonResponse(
            {
                "error": (
                    f"This consultant type is used by {count} {word}. "
                    "Move those consultants first."
                )
            },
            status=409,
        )
    label = obj.name
    obj_id = obj.id
    try:
        obj.delete()
    except ProtectedError:
        return JsonResponse(
            {"error": "This consultant type is still in use and cannot be removed."},
            status=409,
        )
    record_activity(
        actor=request.user,
        source=ActivitySource.CELL,
        entity_type="consultant_type",
        entity_id=obj_id,
        entity_label=label,
        field="",
        old_value=label,
        new_value="",
        meta={"action": "delete"},
    )
    return JsonResponse({"message": "Removed consultant type", "id": obj_id})


def _serialize_event_type(item):
    events = getattr(item, "event_count", None)
    if events is None:
        events = item.project_events.count()
    return {
        "id": item.id,
        "name": item.name,
        "is_active": item.is_active,
        "events": events,
        "seeded": (item.name or "").casefold()
        in {name.casefold() for name in DEFAULT_EVENT_TYPES},
    }


def _event_type_qs():
    return EventType.objects.annotate(event_count=Count("project_events")).order_by(
        "name"
    )


@login_required
@csrf_exempt
def event_types(request):
    if request.method == "GET":
        return JsonResponse(
            {
                "items": [_serialize_event_type(item) for item in _event_type_qs()],
                "can_edit": _is_reports_su(request.user),
            }
        )
    if request.method != "POST":
        return method_not_allowed()
    if not _is_reports_su(request.user):
        return JsonResponse({"error": "Super User access required"}, status=403)
    body = parse_request_body(request) or {}
    name = _clean_name(body.get("name"))
    if not name:
        return JsonResponse({"error": "Event type name is required"}, status=400)
    if EventType.objects.filter(name__iexact=name).exists():
        return JsonResponse({"error": "That event type already exists"}, status=409)
    obj = EventType.objects.create(
        name=name, is_active=parse_bool(body.get("is_active"), True)
    )
    record_activity(
        actor=request.user,
        source=ActivitySource.CELL,
        entity_type="event_type",
        entity_id=obj.id,
        entity_label=obj.name,
        field="name",
        old_value="",
        new_value=obj.name,
        meta={"action": "create"},
    )
    return JsonResponse({"item": _serialize_event_type(obj)}, status=201)


@login_required
@csrf_exempt
@require_POST
def event_type_item(request, pk):
    if not _is_reports_su(request.user):
        return JsonResponse({"error": "Super User access required"}, status=403)
    obj = EventType.objects.filter(pk=pk).first()
    if not obj:
        return JsonResponse({"error": "Event type not found"}, status=404)
    body = parse_request_body(request) or {}
    name = _clean_name(body.get("name", obj.name))
    if not name:
        return JsonResponse({"error": "Event type name is required"}, status=400)
    if EventType.objects.exclude(pk=pk).filter(name__iexact=name).exists():
        return JsonResponse({"error": "That event type already exists"}, status=409)
    old_name, old_active = obj.name, obj.is_active
    obj.name = name
    if "is_active" in body:
        obj.is_active = parse_bool(body.get("is_active"), obj.is_active)
    obj.save()
    _log_master_change(request, "event_type", obj, obj.name, "name", old_name, obj.name)
    _log_master_change(
        request,
        "event_type",
        obj,
        obj.name,
        "is_active",
        "Yes" if old_active else "No",
        "Yes" if obj.is_active else "No",
    )
    return JsonResponse({"item": _serialize_event_type(obj)})


@login_required
@csrf_exempt
@require_POST
def event_type_delete(request, pk):
    if not _is_reports_su(request.user):
        return JsonResponse({"error": "Super User access required"}, status=403)
    obj = EventType.objects.filter(pk=pk).first()
    if not obj:
        return JsonResponse({"error": "Event type not found"}, status=404)
    if obj.project_events.exists():
        return JsonResponse(
            {"error": "This event type is used by project events and cannot be removed."},
            status=409,
        )
    label, obj_id = obj.name, obj.id
    obj.delete()
    record_activity(
        actor=request.user,
        source=ActivitySource.CELL,
        entity_type="event_type",
        entity_id=obj_id,
        entity_label=label,
        field="",
        old_value=label,
        new_value="",
        meta={"action": "delete"},
    )
    return JsonResponse({"message": "Removed event type", "id": obj_id})


def _serialize_fact_type(item):
    facts = getattr(item, "fact_count", None)
    if facts is None:
        facts = item.project_facts.count()
    return {
        "id": item.id,
        "name": item.name,
        "is_active": item.is_active,
        "facts": facts,
        "seeded": (item.name or "").casefold()
        in {name.casefold() for name in DEFAULT_FACT_TYPES},
    }


def _fact_type_qs():
    return FactType.objects.annotate(fact_count=Count("project_facts")).order_by(
        "name"
    )


@login_required
@csrf_exempt
def fact_types(request):
    if request.method == "GET":
        return JsonResponse(
            {
                "items": [_serialize_fact_type(item) for item in _fact_type_qs()],
                "can_edit": _is_reports_su(request.user),
            }
        )
    if request.method != "POST":
        return method_not_allowed()
    if not _is_reports_su(request.user):
        return JsonResponse({"error": "Super User access required"}, status=403)
    body = parse_request_body(request) or {}
    name = _clean_name(body.get("name"))
    if not name:
        return JsonResponse({"error": "Fact type name is required"}, status=400)
    if FactType.objects.filter(name__iexact=name).exists():
        return JsonResponse({"error": "That fact type already exists"}, status=409)
    obj = FactType.objects.create(
        name=name, is_active=parse_bool(body.get("is_active"), True)
    )
    record_activity(
        actor=request.user,
        source=ActivitySource.CELL,
        entity_type="fact_type",
        entity_id=obj.id,
        entity_label=obj.name,
        field="name",
        old_value="",
        new_value=obj.name,
        meta={"action": "create"},
    )
    return JsonResponse({"item": _serialize_fact_type(obj)}, status=201)


@login_required
@csrf_exempt
@require_POST
def fact_type_item(request, pk):
    if not _is_reports_su(request.user):
        return JsonResponse({"error": "Super User access required"}, status=403)
    obj = FactType.objects.filter(pk=pk).first()
    if not obj:
        return JsonResponse({"error": "Fact type not found"}, status=404)
    body = parse_request_body(request) or {}
    name = _clean_name(body.get("name", obj.name))
    if not name:
        return JsonResponse({"error": "Fact type name is required"}, status=400)
    if FactType.objects.exclude(pk=pk).filter(name__iexact=name).exists():
        return JsonResponse({"error": "That fact type already exists"}, status=409)
    old_name, old_active = obj.name, obj.is_active
    obj.name = name
    if "is_active" in body:
        obj.is_active = parse_bool(body.get("is_active"), obj.is_active)
    obj.save()
    _log_master_change(request, "fact_type", obj, obj.name, "name", old_name, obj.name)
    _log_master_change(
        request,
        "fact_type",
        obj,
        obj.name,
        "is_active",
        "Yes" if old_active else "No",
        "Yes" if obj.is_active else "No",
    )
    return JsonResponse({"item": _serialize_fact_type(obj)})


@login_required
@csrf_exempt
@require_POST
def fact_type_delete(request, pk):
    if not _is_reports_su(request.user):
        return JsonResponse({"error": "Super User access required"}, status=403)
    obj = FactType.objects.filter(pk=pk).first()
    if not obj:
        return JsonResponse({"error": "Fact type not found"}, status=404)
    if obj.project_facts.exists():
        return JsonResponse(
            {"error": "This fact type is used by project facts and cannot be removed."},
            status=409,
        )
    label, obj_id = obj.name, obj.id
    obj.delete()
    record_activity(
        actor=request.user,
        source=ActivitySource.CELL,
        entity_type="fact_type",
        entity_id=obj_id,
        entity_label=label,
        field="",
        old_value=label,
        new_value="",
        meta={"action": "delete"},
    )
    return JsonResponse({"message": "Removed fact type", "id": obj_id})


def _serialize_unit(item):
    facts = getattr(item, "fact_count", None)
    if facts is None:
        facts = item.project_facts.count()
    return {
        "id": item.id,
        "name": item.name,
        "is_active": item.is_active,
        "facts": facts,
        "seeded": (item.name or "").casefold()
        in {name.casefold() for name in DEFAULT_UNITS},
    }


def _unit_qs():
    return UnitMaster.objects.annotate(fact_count=Count("project_facts")).order_by(
        "name"
    )


@login_required
@csrf_exempt
def units(request):
    if request.method == "GET":
        return JsonResponse(
            {
                "items": [_serialize_unit(item) for item in _unit_qs()],
                "can_edit": _is_reports_su(request.user),
            }
        )
    if request.method != "POST":
        return method_not_allowed()
    if not _is_reports_su(request.user):
        return JsonResponse({"error": "Super User access required"}, status=403)
    body = parse_request_body(request) or {}
    name = _clean_name(body.get("name"))
    if not name:
        return JsonResponse({"error": "Unit name is required"}, status=400)
    if UnitMaster.objects.filter(name__iexact=name).exists():
        return JsonResponse({"error": "That unit already exists"}, status=409)
    obj = UnitMaster.objects.create(
        name=name, is_active=parse_bool(body.get("is_active"), True)
    )
    record_activity(
        actor=request.user,
        source=ActivitySource.CELL,
        entity_type="unit",
        entity_id=obj.id,
        entity_label=obj.name,
        field="name",
        old_value="",
        new_value=obj.name,
        meta={"action": "create"},
    )
    return JsonResponse({"item": _serialize_unit(obj)}, status=201)


@login_required
@csrf_exempt
@require_POST
def unit_item(request, pk):
    if not _is_reports_su(request.user):
        return JsonResponse({"error": "Super User access required"}, status=403)
    obj = UnitMaster.objects.filter(pk=pk).first()
    if not obj:
        return JsonResponse({"error": "Unit not found"}, status=404)
    body = parse_request_body(request) or {}
    name = _clean_name(body.get("name", obj.name))
    if not name:
        return JsonResponse({"error": "Unit name is required"}, status=400)
    if UnitMaster.objects.exclude(pk=pk).filter(name__iexact=name).exists():
        return JsonResponse({"error": "That unit already exists"}, status=409)
    old_name, old_active = obj.name, obj.is_active
    obj.name = name
    if "is_active" in body:
        obj.is_active = parse_bool(body.get("is_active"), obj.is_active)
    obj.save()
    _log_master_change(request, "unit", obj, obj.name, "name", old_name, obj.name)
    _log_master_change(
        request,
        "unit",
        obj,
        obj.name,
        "is_active",
        "Yes" if old_active else "No",
        "Yes" if obj.is_active else "No",
    )
    return JsonResponse({"item": _serialize_unit(obj)})


@login_required
@csrf_exempt
@require_POST
def unit_delete(request, pk):
    if not _is_reports_su(request.user):
        return JsonResponse({"error": "Super User access required"}, status=403)
    obj = UnitMaster.objects.filter(pk=pk).first()
    if not obj:
        return JsonResponse({"error": "Unit not found"}, status=404)
    if obj.project_facts.exists():
        return JsonResponse(
            {"error": "This unit is used by project facts and cannot be removed."},
            status=409,
        )
    label, obj_id = obj.name, obj.id
    obj.delete()
    record_activity(
        actor=request.user,
        source=ActivitySource.CELL,
        entity_type="unit",
        entity_id=obj_id,
        entity_label=label,
        field="",
        old_value=label,
        new_value="",
        meta={"action": "delete"},
    )
    return JsonResponse({"message": "Removed unit", "id": obj_id})


def _serialize_issue_category(item):
    issues = getattr(item, "issue_count", None)
    if issues is None:
        issues = item.project_issues.count()
    return {
        "id": item.id,
        "name": item.name,
        "is_active": item.is_active,
        "issues": issues,
        "seeded": (item.name or "").casefold()
        in {name.casefold() for name in DEFAULT_ISSUE_CATEGORIES},
    }


def _issue_category_qs():
    return IssueCategory.objects.annotate(
        issue_count=Count("project_issues")
    ).order_by("name")


@login_required
@csrf_exempt
def issue_categories(request):
    if request.method == "GET":
        return JsonResponse(
            {
                "items": [
                    _serialize_issue_category(item) for item in _issue_category_qs()
                ],
                "can_edit": _is_reports_su(request.user),
            }
        )
    if request.method != "POST":
        return method_not_allowed()
    if not _is_reports_su(request.user):
        return JsonResponse({"error": "Super User access required"}, status=403)
    body = parse_request_body(request) or {}
    name = _clean_name(body.get("name"))
    if not name:
        return JsonResponse({"error": "Issue category name is required"}, status=400)
    if IssueCategory.objects.filter(name__iexact=name).exists():
        return JsonResponse({"error": "That issue category already exists"}, status=409)
    obj = IssueCategory.objects.create(
        name=name, is_active=parse_bool(body.get("is_active"), True)
    )
    record_activity(
        actor=request.user,
        source=ActivitySource.CELL,
        entity_type="issue_category",
        entity_id=obj.id,
        entity_label=obj.name,
        field="name",
        old_value="",
        new_value=obj.name,
        meta={"action": "create"},
    )
    return JsonResponse({"item": _serialize_issue_category(obj)}, status=201)


@login_required
@csrf_exempt
@require_POST
def issue_category_item(request, pk):
    if not _is_reports_su(request.user):
        return JsonResponse({"error": "Super User access required"}, status=403)
    obj = IssueCategory.objects.filter(pk=pk).first()
    if not obj:
        return JsonResponse({"error": "Issue category not found"}, status=404)
    body = parse_request_body(request) or {}
    name = _clean_name(body.get("name", obj.name))
    if not name:
        return JsonResponse({"error": "Issue category name is required"}, status=400)
    if IssueCategory.objects.exclude(pk=pk).filter(name__iexact=name).exists():
        return JsonResponse({"error": "That issue category already exists"}, status=409)
    old_name, old_active = obj.name, obj.is_active
    obj.name = name
    if "is_active" in body:
        obj.is_active = parse_bool(body.get("is_active"), obj.is_active)
    obj.save()
    _log_master_change(
        request, "issue_category", obj, obj.name, "name", old_name, obj.name
    )
    _log_master_change(
        request,
        "issue_category",
        obj,
        obj.name,
        "is_active",
        "Yes" if old_active else "No",
        "Yes" if obj.is_active else "No",
    )
    return JsonResponse({"item": _serialize_issue_category(obj)})


@login_required
@csrf_exempt
@require_POST
def issue_category_delete(request, pk):
    if not _is_reports_su(request.user):
        return JsonResponse({"error": "Super User access required"}, status=403)
    obj = IssueCategory.objects.filter(pk=pk).first()
    if not obj:
        return JsonResponse({"error": "Issue category not found"}, status=404)
    if obj.project_issues.exists():
        return JsonResponse(
            {
                "error": (
                    "This issue category is used by project issues and cannot be removed."
                )
            },
            status=409,
        )
    label, obj_id = obj.name, obj.id
    obj.delete()
    record_activity(
        actor=request.user,
        source=ActivitySource.CELL,
        entity_type="issue_category",
        entity_id=obj_id,
        entity_label=label,
        field="",
        old_value=label,
        new_value="",
        meta={"action": "delete"},
    )
    return JsonResponse({"message": "Removed issue category", "id": obj_id})


@login_required
@require_GET
def tender_agency_picker(request):
    from .software_settings import (serialize_tender_agency_option,
                                    serialize_tender_agency_settings,
                                    tender_agency_queryset,
                                    tender_agency_statuses)

    include_id = parse_int(request.GET.get("include_id"))
    items = [
        serialize_tender_agency_option(agency)
        for agency in tender_agency_queryset(include_id)
    ]
    return JsonResponse(
        {
            "items": items,
            "statuses": tender_agency_statuses(),
            **serialize_tender_agency_settings(can_edit=_is_reports_su(request.user)),
        }
    )


@login_required
@require_GET
def record_audit_list(request):
    from authentication.access import is_state_level

    from .audit import RecordAudit, serialize_audit

    if not is_state_level(request.user):
        return JsonResponse({"error": "Admin access required"}, status=403)
    qs = RecordAudit.objects.select_related("actor", "restored_by")
    table = (request.GET.get("table") or "").strip()
    if table:
        qs = qs.filter(table_name=table)
    record_id = parse_int(request.GET.get("record_id"))
    if record_id:
        qs = qs.filter(record_id=record_id)
    action = (request.GET.get("action") or "").strip()
    if action:
        qs = qs.filter(action=action)
    limit = parse_int(request.GET.get("limit")) or 50
    limit = min(max(limit, 1), 200)
    items = [serialize_audit(row) for row in qs[:limit]]
    return JsonResponse({"items": items, "count": qs.count()})


@login_required
@csrf_exempt
@require_POST
def record_audit_restore(request, audit_id):
    from authentication.access import is_state_level

    from .audit import RecordAudit, restore_audit, serialize_audit

    if not is_state_level(request.user):
        return JsonResponse({"error": "Admin access required"}, status=403)
    try:
        audit = RecordAudit.objects.get(pk=audit_id)
    except RecordAudit.DoesNotExist:
        return JsonResponse({"error": "Audit record not found"}, status=404)
    restored = restore_audit(audit, request.user)
    return JsonResponse({"audit": serialize_audit(audit), "record_id": restored.pk})


def _lifecycle_project(request, project_id):
    from authentication.access import can_view

    project = Project.objects.filter(pk=project_id).first()
    if not project:
        return None, JsonResponse({"error": "Project not found"}, status=404)
    blocked = _deny_district_access(request.user, project.district_id)
    if blocked:
        return None, blocked
    if request.method == "GET" and not can_view(request.user):
        return None, JsonResponse({"error": "View access required"}, status=403)
    return project, None


@login_required
@csrf_exempt
@require_GET
def project_lifecycle_reuse_options(request, project_id, kind):
    from .lifecycle import (REUSABLE_FILE_KEYS, reuse_queryset,
                            serialize_reuse_option)

    if kind not in REUSABLE_FILE_KEYS:
        return JsonResponse({"error": "This record type cannot be reused"}, status=404)
    project, error = _lifecycle_project(request, project_id)
    if error:
        return error
    rows = reuse_queryset(kind, request).select_related("project__district")
    query = (request.GET.get("q") or "").strip()
    if query:
        match = Q(project__project_name__icontains=query)
        for key in REUSABLE_FILE_KEYS[kind]:
            match |= Q(**{f"{key}_name__icontains": query})
        rows = rows.filter(match)
    rows = rows.order_by("-updated_on", "-id")
    same = list(rows.filter(project=project))
    others = list(rows.exclude(project=project)[:50])
    return JsonResponse(
        {
            "items": [
                serialize_reuse_option(request, kind, row, project.id)
                for row in same + others
            ]
        }
    )


def _serialize_lifecycle_bundle(request, project):
    from authentication.access import can_add, can_delete, can_edit

    from .lifecycle import LIFECYCLE_MODULES, serialize_lifecycle_row
    from .models import (
        ConsultantMaster,
        ConsultantType,
        EventType,
        FactType,
        IssueCategory,
        UnitMaster,
    )
    from .software_settings import (serialize_tender_agency_option,
                                    tender_agency_queryset)

    modules = {}
    for kind, spec in LIFECYCLE_MODULES.items():
        rows = spec["model"].objects.filter(project=project)
        if kind == "tender-details":
            rows = rows.select_related("agency")
        if kind == "project-agreements":
            rows = rows.select_related("agency")
        if kind == "financial-projections":
            rows = rows.order_by("as_on_date", "id")
        if kind == "project-consultants":
            rows = rows.select_related("consultant", "consultant_type")
        if kind == "project-events":
            rows = rows.select_related("event_type").prefetch_related("images")
        if kind == "project-key-facts":
            rows = rows.select_related("fact_type")
        if kind == "project-issues":
            rows = rows.select_related("issue_type")
        if kind == "physical-progress":
            rows = rows.prefetch_related("photos")
        modules[kind] = {
            "key": kind,
            "label": spec["label"],
            "items": [serialize_lifecycle_row(request, kind, row) for row in rows],
        }
    return {
        "project_id": project.id,
        "modules": modules,
        "agencies": [
            serialize_tender_agency_option(agency)
            for agency in tender_agency_queryset()
        ],
        "consultant_types": [
            {"id": item.id, "name": item.name}
            for item in ConsultantType.objects.filter(
                Q(is_active=True) | Q(project_consultants__project=project)
            )
            .distinct()
            .order_by("name")
        ],
        "consultants": [
            {
                "id": item.id,
                "name": item.name,
                "consultant_type_id": item.consultant_type_id,
            }
            for item in ConsultantMaster.objects.filter(
                Q(is_active=True) | Q(project_assignments__project=project)
            )
            .distinct()
            .select_related("consultant_type")
            .order_by("name")
        ],
        "event_types": [
            {"id": item.id, "name": item.name}
            for item in EventType.objects.filter(
                Q(is_active=True) | Q(project_events__project=project)
            )
            .distinct()
            .order_by("name")
        ],
        "fact_types": [
            {"id": item.id, "name": item.name}
            for item in FactType.objects.filter(
                Q(is_active=True) | Q(project_facts__project=project)
            )
            .distinct()
            .order_by("name")
        ],
        "units": [
            {"id": item.id, "name": item.name}
            for item in UnitMaster.objects.filter(
                Q(is_active=True) | Q(project_facts__project=project)
            )
            .distinct()
            .order_by("name")
        ],
        "issue_categories": [
            {"id": item.id, "name": item.name}
            for item in IssueCategory.objects.filter(
                Q(is_active=True) | Q(project_issues__project=project)
            )
            .distinct()
            .order_by("name")
        ],
        "can_add": can_add(request.user),
        "can_edit": can_edit(request.user),
        "can_delete": can_delete(request.user),
    }


@login_required
@csrf_exempt
def project_lifecycle_bundle(request, project_id):
    if request.method != "GET":
        return method_not_allowed()
    project, error = _lifecycle_project(request, project_id)
    if error:
        return error
    return JsonResponse(_serialize_lifecycle_bundle(request, project))


@login_required
@csrf_exempt
def project_lifecycle_collection(request, project_id, kind):
    from authentication.access import can_add

    from .activity import record_activity
    from .lifecycle import (DuplicateConsultantAssignment,
                            apply_lifecycle_payload, lifecycle_spec,
                            reuse_queryset, serialize_lifecycle_row,
                            sync_project_from_lifecycle)

    spec = lifecycle_spec(kind)
    if not spec:
        return JsonResponse({"error": "Unknown record type"}, status=404)
    project, error = _lifecycle_project(request, project_id)
    if error:
        return error
    if request.method == "GET":
        rows = spec["model"].objects.filter(project=project)
        if kind == "tender-details":
            rows = rows.select_related("agency")
        if kind == "project-consultants":
            rows = rows.select_related("consultant", "consultant_type")
        if kind == "physical-progress":
            rows = rows.prefetch_related("photos")
        return JsonResponse(
            {
                "items": [serialize_lifecycle_row(request, kind, row) for row in rows],
                "can_add": can_add(request.user),
            }
        )
    if spec.get("readonly"):
        return JsonResponse({"error": "This module is generated automatically"}, status=403)
    if request.method != "POST":
        return method_not_allowed()
    if not can_add(request.user):
        return JsonResponse({"error": "Add access required"}, status=403)
    body = parse_request_body(request) or {}
    row = spec["model"](project=project, created_by=request.user)
    try:
        apply_lifecycle_payload(
            row, kind, body, request.FILES, reuse_scope=reuse_queryset(kind, request)
        )
        with transaction.atomic():
            row.save()
            sync_project_from_lifecycle(project, kind, row)
    except DuplicateConsultantAssignment as exc:
        return JsonResponse({"error": str(exc)}, status=409)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except IntegrityError:
        message = (
            "That event type already exists for this project"
            if kind == "project-events"
            else (
                "That fact type already exists for this project"
                if kind == "project-key-facts"
                else (
                    "A projection for that date already exists"
                    if kind == "financial-projections"
                    else "That consultant is already assigned to this project"
                )
            )
        )
        return JsonResponse(
            {"error": message},
            status=409,
        )
    record_activity(
        actor=request.user,
        source=ActivitySource.CELL,
        entity_type=kind,
        entity_id=row.id,
        entity_label=project.project_name,
        field="record",
        new_value="created",
        meta={"action": "create", "project_id": project.id},
    )
    return JsonResponse(
        {"item": serialize_lifecycle_row(request, kind, row)}, status=201
    )


@login_required
@csrf_exempt
def project_lifecycle_item(request, project_id, kind, row_id):
    from authentication.access import record_mutation_error

    from .activity import record_activity
    from .lifecycle import (DuplicateConsultantAssignment,
                            apply_lifecycle_payload, lifecycle_spec,
                            reuse_queryset, serialize_lifecycle_row,
                            sync_project_from_lifecycle)

    spec = lifecycle_spec(kind)
    if not spec:
        return JsonResponse({"error": "Unknown record type"}, status=404)
    project, error = _lifecycle_project(request, project_id)
    if error:
        return error
    row = spec["model"].objects.filter(pk=row_id, project=project).first()
    if not row:
        return JsonResponse({"error": "Record not found"}, status=404)
    if request.method == "GET":
        return JsonResponse({"item": serialize_lifecycle_row(request, kind, row)})
    if spec.get("readonly"):
        return JsonResponse({"error": "This module is generated automatically"}, status=403)
    if request.method != "POST":
        return method_not_allowed()
    denied = record_mutation_error(
        request.user, "edit", getattr(row, "created_on", None), row.created_by_id
    )
    if denied:
        return JsonResponse({"error": denied}, status=403)
    body = parse_request_body(request) or {}
    try:
        apply_lifecycle_payload(
            row, kind, body, request.FILES, reuse_scope=reuse_queryset(kind, request)
        )
        with transaction.atomic():
            row.save()
            sync_project_from_lifecycle(project, kind, row)
    except DuplicateConsultantAssignment as exc:
        return JsonResponse({"error": str(exc)}, status=409)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except IntegrityError:
        message = (
            "That event type already exists for this project"
            if kind == "project-events"
            else (
                "That fact type already exists for this project"
                if kind == "project-key-facts"
                else (
                    "A projection for that date already exists"
                    if kind == "financial-projections"
                    else "That consultant is already assigned to this project"
                )
            )
        )
        return JsonResponse(
            {"error": message},
            status=409,
        )
    record_activity(
        actor=request.user,
        source=ActivitySource.CELL,
        entity_type=kind,
        entity_id=row.id,
        entity_label=project.project_name,
        field="record",
        old_value="saved",
        new_value="updated",
        meta={"action": "update", "project_id": project.id},
    )
    return JsonResponse({"item": serialize_lifecycle_row(request, kind, row)})


@login_required
@csrf_exempt
@require_POST
def project_lifecycle_delete(request, project_id, kind, row_id):
    from authentication.access import record_mutation_error

    from .activity import record_activity
    from .lifecycle import delete_lifecycle_files, lifecycle_spec

    spec = lifecycle_spec(kind)
    if not spec:
        return JsonResponse({"error": "Unknown record type"}, status=404)
    project, error = _lifecycle_project(request, project_id)
    if error:
        return error
    row = spec["model"].objects.filter(pk=row_id, project=project).first()
    if not row:
        return JsonResponse({"error": "Record not found"}, status=404)
    if spec.get("readonly"):
        return JsonResponse({"error": "This module is generated automatically"}, status=403)
    denied = record_mutation_error(
        request.user, "delete", getattr(row, "created_on", None), row.created_by_id
    )
    if denied:
        return JsonResponse({"error": denied}, status=403)
    delete_lifecycle_files(row, kind)
    row.delete()
    record_activity(
        actor=request.user,
        source=ActivitySource.CELL,
        entity_type=kind,
        entity_id=row_id,
        entity_label=project.project_name,
        field="record",
        old_value="saved",
        new_value="deleted",
        meta={"action": "delete", "project_id": project.id},
    )
    return JsonResponse({"ok": True})


PHYSICAL_PROGRESS_PHOTO_LIMIT = 20


def _physical_progress_row(request, project_id, row_id):
    from .lifecycle import lifecycle_spec

    spec = lifecycle_spec("physical-progress")
    project, error = _lifecycle_project(request, project_id)
    if error:
        return None, None, error
    row = spec["model"].objects.filter(pk=row_id, project=project).first()
    if not row:
        return None, None, JsonResponse({"error": "Record not found"}, status=404)
    return project, row, None


@login_required
@csrf_exempt
def physical_progress_photos(request, project_id, row_id):
    from authentication.access import record_mutation_error

    from .lifecycle import (serialize_lifecycle_row,
                            serialize_physical_progress_photo)

    if request.method != "POST":
        return method_not_allowed()
    project, row, error = _physical_progress_row(request, project_id, row_id)
    if error:
        return error
    denied = record_mutation_error(
        request.user, "edit", getattr(row, "created_on", None), row.created_by_id
    )
    if denied:
        return JsonResponse({"error": denied}, status=403)
    upload = request.FILES.get("file") or request.FILES.get("image")
    if not upload:
        return JsonResponse({"error": "Choose a photo to upload"}, status=400)
    too_large = _reject_large_upload(upload, kind="image", noun="Photo")
    if too_large:
        return too_large
    if row.photos.count() >= PHYSICAL_PROGRESS_PHOTO_LIMIT:
        return JsonResponse(
            {"error": f"At most {PHYSICAL_PROGRESS_PHOTO_LIMIT} photos per report"},
            status=400,
        )
    try:
        latitude = parse_decimal(request.POST.get("latitude"))
        longitude = parse_decimal(request.POST.get("longitude"))
    except (InvalidOperation, ValueError, TypeError):
        latitude = None
        longitude = None
    photo = PhysicalProgressPhoto.objects.create(
        progress=row,
        image=upload,
        original_name=(upload.name or "")[:255],
        latitude=latitude,
        longitude=longitude,
        address=str(request.POST.get("address") or "")[:500],
        sort_order=row.photos.count(),
    )
    return JsonResponse(
        {
            "item": serialize_lifecycle_row(request, "physical-progress", row),
            "photo": serialize_physical_progress_photo(request, photo),
        },
        status=201,
    )


@login_required
@csrf_exempt
@require_POST
def physical_progress_photo_delete(request, project_id, row_id, photo_id):
    from authentication.access import record_mutation_error

    from .lifecycle import serialize_lifecycle_row

    project, row, error = _physical_progress_row(request, project_id, row_id)
    if error:
        return error
    denied = record_mutation_error(
        request.user, "edit", getattr(row, "created_on", None), row.created_by_id
    )
    if denied:
        return JsonResponse({"error": denied}, status=403)
    photo = row.photos.filter(pk=photo_id).first()
    if not photo:
        return JsonResponse({"error": "Photo not found"}, status=404)
    try:
        photo.image.delete(save=False)
    except OSError:
        pass
    photo.delete()
    return JsonResponse(
        {"item": serialize_lifecycle_row(request, "physical-progress", row)}
    )


def _project_event_row(request, project_id, row_id):
    from .lifecycle import lifecycle_spec

    project, error = _lifecycle_project(request, project_id)
    if error:
        return None, None, error
    row = (
        lifecycle_spec("project-events")["model"]
        .objects.filter(pk=row_id, project=project)
        .first()
    )
    if not row:
        return None, None, JsonResponse({"error": "Event not found"}, status=404)
    return project, row, None


@login_required
@csrf_exempt
@require_POST
def project_event_images(request, project_id, row_id):
    from authentication.access import record_mutation_error

    from .lifecycle import serialize_event_image, serialize_lifecycle_row
    from .models import EventImage

    project, row, error = _project_event_row(request, project_id, row_id)
    if error:
        return error
    denied = record_mutation_error(
        request.user, "edit", row.created_on, row.created_by_id
    )
    if denied:
        return JsonResponse({"error": denied}, status=403)
    upload = request.FILES.get("file") or request.FILES.get("image")
    if not upload:
        return JsonResponse({"error": "Choose an image to upload"}, status=400)
    too_large = _reject_large_upload(upload, kind="image", noun="Image")
    if too_large:
        return too_large
    if row.images.count() >= 20:
        return JsonResponse({"error": "At most 20 images per event"}, status=400)
    image = EventImage.objects.create(
        event=row,
        image=upload,
        original_name=(upload.name or "")[:255],
    )
    return JsonResponse(
        {
            "item": serialize_lifecycle_row(request, "project-events", row),
            "image": serialize_event_image(request, image),
        },
        status=201,
    )


@login_required
@csrf_exempt
@require_POST
def project_event_image_delete(request, project_id, row_id, image_id):
    from authentication.access import record_mutation_error

    from .lifecycle import serialize_lifecycle_row

    project, row, error = _project_event_row(request, project_id, row_id)
    if error:
        return error
    denied = record_mutation_error(
        request.user, "edit", row.created_on, row.created_by_id
    )
    if denied:
        return JsonResponse({"error": denied}, status=403)
    image = row.images.filter(pk=image_id).first()
    if not image:
        return JsonResponse({"error": "Image not found"}, status=404)
    try:
        image.image.delete(save=False)
    except OSError:
        pass
    image.delete()
    return JsonResponse(
        {"item": serialize_lifecycle_row(request, "project-events", row)}
    )
