import re
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import CharField, Count, Exists, OuterRef, Q, Value
from django.db.models.deletion import ProtectedError
from django.db.models.functions import Concat, Lower, Trim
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
from .cleanup import (cleanup_columns, column_profile, merge_column,
                      merge_message)
from .downloads import (resolve_ingest_export, resolve_interactive,
                        resolve_presentation, resolve_preview_report,
                        resolve_project_blocks, resolve_run, track_download)
from .generators import (SCHEME_EXTRACTS, _data_style, _header_style,
                         build_report_preview, excel_filename, generate_report)
from .interactive import (build_interactive_preview, build_interactive_setup,
                          interactive_export_response, interactive_meta,
                          interactive_pdf_response,
                          preset_config_from_payload, serialize_preset)
from .master_grid import STAGE_COLUMNS
from .presentations import (blocks_pptx_response,
                            _filtered_rows as presentation_filtered_rows,
                            build_presentation_photos, build_presentation_preview,
                            build_presentation_setup, presentation_meta,
                            presentation_pptx_response,
                            preset_config_from_payload as presentation_preset_config,
                            serialize_preset as serialize_presentation_preset)
from .preset_sharing import (can_manage_preset, copy_preset, global_duplicate,
                             my_signatures, owned_duplicate, preset_signature,
                             sharing_fields, visible_presets)
from .models import (DEFAULT_AGENCY_TYPES, DEFAULT_CONSULTANT_TYPES,
                     DEFAULT_COUNTRY_CODE, DEFAULT_EVENT_TYPES,
                     DEFAULT_FACT_TYPES, DEFAULT_ISSUE_CATEGORIES,
                     DEFAULT_UNITS, ActivityEvent, ActivitySource, Agency,
                     AgencyStatus, AgencyType, Block, Constituency,
                     ConsultantMaster, ConsultantType, Country, District,
                     EventType, FacilityType, FactType, ImportBatch,
                     ImportBatchStatus, ImportIssue, InteractivePreset,
                     IssueCategory, IssueSeverity, Panchayat,
                     PhysicalProgressImage,
                     PhysicalProgressPhoto, PhysicalWorkType,
                     PresentationPreset, Project, ProjectStatus,
                     RETIRED_STATUSES, ReportRun, Scheme, Subdivision,
                     UnitMaster)

from .official_geo import (official_geo_payload, suggest_block,
                           suggest_constituency)
from .parser import (build_import_template_bytes, inspect_workbook_mapping,
                     parse_date, parse_district_wise, parse_number, slug)
from .services import (APPLY_REQUEST_BUDGET_SECONDS, OFFICIAL_DISTRICT_KEYS,
                       AgencyProfileError, ConsultantProfileError,
                       apply_agency_profile, apply_consultant_profile,
                       apply_import_batch, create_import_batch,
                       get_or_create_block, get_or_create_constituency,
                       get_or_create_district, get_or_create_panchayat,
                       get_or_create_scheme, get_or_create_subdivision,
                       parse_agency_status, remap_import_batch,
                       retain_geo_names, seed_reference_data)
from .software_settings import upload_error
from .project_audit_service import project_child_audits_store
from django.db import DatabaseError
from io import BytesIO

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, HttpResponse
from django.views.decorators.http import require_GET

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment

from .aa_variance_agreement.aa_variance_agreement_services import (
    AAVarianceAgreementService
)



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


def _issue_will_import(issue: ImportIssue) -> bool:
    # Only blockers (bad / duplicate Project Code) stop a row; warnings import.
    return issue.severity != IssueSeverity.BLOCKER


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
        if not _issue_will_import(issue) and item["will_import"]:
            item["will_import"] = False
            skip_rows += 1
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


_STATUS_LABELS = dict(ProjectStatus.choices)

#: Earlier labels of the current statuses, still accepted on import and edit.
_EARLIER_STATUS_LABELS = {
    "not started": ProjectStatus.NOT_STARTED,
    "loa issued": ProjectStatus.LOA_ISSUED,
}


def _status_label(code):
    if not code:
        return ""
    if code in RETIRED_STATUSES:
        return RETIRED_STATUSES[code][0]
    return _STATUS_LABELS.get(code, code.replace("_", " ").title())


def _status_key(text):
    """Case, spaces, '-', '/' and '_' do not matter: 'In-Progress' == 'in progress'."""
    return " ".join(re.sub(r"[-/_]", " ", str(text or "")).lower().split())


def _status_codes_matching_label(text):
    key = _status_key(text)
    if not key:
        return []
    if key in _EARLIER_STATUS_LABELS:
        return [_EARLIER_STATUS_LABELS[key]]
    return [
        code
        for code in ProjectStatus.values
        if _status_key(_STATUS_LABELS[code]) == key or _status_key(code) == key
    ]


def retired_status(text):
    """Retired status label or code -> (its old label, the code it counts as now)."""
    key = _status_key(text)
    if not key:
        return None
    for code, (label, current) in RETIRED_STATUSES.items():
        if key in (_status_key(code), _status_key(label)):
            return label, current
    return None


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


def _fund_label(project: Project) -> str:
    if not project.scheme:
        return ""
    return FUND_LABELS.get(
        project.scheme.code, project.scheme.name_en or project.scheme.code
    )


def _apply_district_filter(qs, district):
    combined = Q()
    for name in [part.strip() for part in str(district).split("||") if part.strip()]:
        if name.lower() == "unassigned":
            combined |= Q(district__isnull=True)
        else:
            combined |= Q(district__name_en__iexact=name)
    return qs.filter(combined) if combined else qs


#: Dashboard count key per status. Blank (or any other value) counts as "others".
DASHBOARD_STATUS_KEYS = {
    ProjectStatus.COMPLETED: "completed",
    ProjectStatus.DROPPED: "dropped",
    ProjectStatus.IN_PROGRESS: "in_progress",
    ProjectStatus.IN_TENDER: "tender",
    ProjectStatus.LOA_ISSUED: "loa",
    ProjectStatus.OTHERS: "others",
    ProjectStatus.NOT_STARTED: "not_started",
    ProjectStatus.LAND_ISSUE: "land_issue",
}
STATUS_STAT_KEYS = tuple(DASHBOARD_STATUS_KEYS.values())


def _others_status_q(prefix=""):
    field = f"{prefix}status"
    known = [code for code in DASHBOARD_STATUS_KEYS if code != ProjectStatus.OTHERS]
    return Q(**{f"{field}__isnull": True}) | ~Q(**{f"{field}__in": known})


def _serialize_district_row(name, region, division, stats, aa_in_crore=False):
    # Lifecycle AA amounts are stored in rupees; always format as crore for display.
    aa_cr = _fmt_cr(stats.get("aa_rupees"))
    return {
        "name": name,
        "region": region or "",
        "division": division or "",
        "projects": stats.get("project_count") or 0,
        **{key: stats.get(key) or 0 for key in STATUS_STAT_KEYS},
        "aa_cr": aa_cr,
    }


def _empty_master_district_stats():
    return {
        "project_count": 0,
        **dict.fromkeys(STATUS_STAT_KEYS, 0),
        "aa_rupees": None,
    }


def _add_master_status(stats, status):
    stats["project_count"] += 1
    stats[DASHBOARD_STATUS_KEYS.get(status, "others")] += 1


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
    from .models import District

    projects = apply_project_scope(master_base_qs(), request)
    status = projects.aggregate(
        **{
            key: Count("pk", filter=Q(status=code))
            for code, key in DASHBOARD_STATUS_KEYS.items()
            if key != "others"
        },
        others=Count("pk", filter=_others_status_q()),
        blank=Count("pk", filter=Q(status="") | Q(status__isnull=True)),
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
    scheme_count = sum(1 for f in funds if f["code"] != "UNASSIGNED")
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
            "schemes": scheme_count,
            "batches": ImportBatch.objects.count(),
            "runs": ReportRun.objects.count(),
            "status": status,
            "funds": funds,
            "district_rows": districts,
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
        "serial_number": consultant.serial_number,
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
                blacklist_count=Count(
                    "status_events",
                    filter=Q(status_events__to_status=AgencyStatus.BLACKLISTED),
                ),
            )
            .order_by("name")
        )
        project_ids = _agency_project_ids()
        items = []
        for item in qs:
            item.project_count = len(project_ids.get(item.pk, ()))
            items.append(_serialize_name_agency(item))
        return items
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


def _agency_project_ids() -> dict[int, set[int]]:
    """agency id -> projects it works on (project agreements or tender details)."""
    from .models import ProjectAgreement, TenderDetail

    found: dict[int, set[int]] = {}
    for model in (ProjectAgreement, TenderDetail):
        for agency_id, project_id in model.objects.exclude(agency_id=None).values_list(
            "agency_id", "project_id"
        ):
            found.setdefault(agency_id, set()).add(project_id)
    return found


def _master_project_count(kind, obj):
    if kind == "agencies":
        from .models import ProjectAgreement, TenderDetail

        return len(
            set(
                ProjectAgreement.objects.filter(agency=obj).values_list(
                    "project_id", flat=True
                )
            )
            | set(
                TenderDetail.objects.filter(agency=obj).values_list(
                    "project_id", flat=True
                )
            )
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
        from .models import ProjectAgreement, TenderDetail

        return Agency.objects.exclude(
            Exists(ProjectAgreement.objects.filter(agency_id=OuterRef("pk")))
        ).exclude(Exists(TenderDetail.objects.filter(agency_id=OuterRef("pk"))))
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


def _local_engineer_can_manage_consultants(request):
    host = request.get_host().partition(":")[0].lower()
    return bool(
        settings.DEBUG
        and host in {"localhost", "127.0.0.1"}
        and request.user.is_authenticated
        and request.user.role == AuthUser.Role.EDITOR
    )


def _consultant_master_guard(request, kind):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Authentication required"}, status=401)
    if _is_reports_admin(request.user):
        return None
    if kind == "consultants" and _local_engineer_can_manage_consultants(request):
        return None
    return JsonResponse({"error": "Admin access required"}, status=403)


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
        payload = {"items": items}
        if kind == "consultants":
            payload["can_manage"] = bool(
                _is_reports_admin(request.user)
                or _local_engineer_can_manage_consultants(request)
            )
        return JsonResponse(payload)
    if request.method == "POST":
        denied = _consultant_master_guard(request, kind)
        if denied:
            return denied
        return _create_master_item(request, kind, parse_request_body(request) or {})
    return method_not_allowed()


@csrf_exempt
@require_POST
def names_item(request, kind, pk):
    denied = _consultant_master_guard(request, kind)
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


# Project identity fields a cell edit (Project Master) or an undo may change.
EDITABLE_PROJECT_FIELDS = (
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
    "project_group_name",
    "project_name",
    "description",
    "project_letter_num",
    "fund",
)


def _field_display(project: Project, field: str) -> str:
    loaded = (
        Project.objects.select_related(
            "district", "constituency", "subdivision", "block", "panchayat", "scheme"
        )
        .filter(pk=project.pk)
        .first()
        or project
    )
    if field in {"district", "constituency", "subdivision", "block", "panchayat"}:
        item = getattr(loaded, field)
        return item.name_en if item else ""
    if field == "fund":
        return _fund_label(loaded)
    value = getattr(loaded, {"location": "location_text"}.get(field, field), "")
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


def _has_reports_access(user) -> bool:
    """Admin/Super User always; everyone else needs the Reports access flag."""
    return bool(
        user
        and user.is_authenticated
        and (_is_reports_admin(user) or getattr(user, "can_access_reports", True))
    )


def _can_edit_layout(user, code) -> bool:
    """Personal layouts: any login with Reports access. Shared ones: Super User only."""
    from .column_layouts import is_personal_code

    if is_personal_code(code):
        return _has_reports_access(user)
    return _is_reports_su(user)


def _deny_district_access(user, district_id):
    from authentication.access import can_access_district

    if can_access_district(user, district_id):
        return None
    return JsonResponse({"error": "This district is outside your access"}, status=403)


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
@require_GET
def project_loa_file(request, project_id):
    from authentication.access import can_access_district, can_view

    from .models import TenderDetail
    from .stored_files import error_response, file_response, stored_file_present

    if not can_view(request.user):
        return error_response("View access required", 403)
    project = Project.objects.filter(pk=project_id).first()
    if not project:
        return error_response("Project not found", 404)
    if not can_access_district(request.user, project.district_id):
        return error_response("View access required", 403)
    tender = (
        TenderDetail.objects.filter(project_id=project_id)
        .exclude(loa_attachment="")
        .order_by("-id")
        .first()
    )
    if tender is None or not stored_file_present(tender.loa_attachment):
        return error_response("File not found", 404)
    try:
        return file_response(tender, "loa_attachment", tender.loa_attachment)
    except ValueError as exc:
        return error_response(str(exc), 404)


@login_required
@csrf_exempt
@require_GET
def activity_list(request):
    qs = ActivityEvent.objects.select_related("actor")
    source = (request.GET.get("source") or "").strip()
    if source:
        qs = qs.filter(source=source)
    else:
        # Template events have their own page (Template Version Tracking).
        qs = qs.exclude(source=ActivitySource.TEMPLATE)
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
            and event.field in EDITABLE_PROJECT_FIELDS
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
@require_GET
def template_activity(request):
    """Template Version Tracking: yearly counts of Excel / PPT template changes."""
    from .template_activity import build_report

    denied = _admin_guard(request)
    if denied:
        return denied
    try:
        start_year = parse_int(request.GET.get("fy"))
    except (TypeError, ValueError):
        start_year = None
    if start_year is not None and not 2000 <= start_year <= 2100:
        # Not a real financial year; fall back to the current one instead of
        # failing inside date maths (year 10000, negative or huge values).
        start_year = None
    scope = (request.GET.get("scope") or "global").strip().lower()
    kind = (request.GET.get("kind") or "").strip().lower()
    return JsonResponse(
        build_report(
            start_year=start_year or None,
            global_only=scope != "all",
            kind=kind if kind in ("excel", "ppt") else "",
        )
    )


@login_required
@csrf_exempt
@require_GET
def template_activity_history(request, entity_type, entity_id):
    """Change history of one template, newest first."""
    from .template_activity import ENTITY_MODEL, template_history

    denied = _admin_guard(request)
    if denied:
        return denied
    if entity_type not in ENTITY_MODEL:
        return JsonResponse({"error": "Unknown template type."}, status=404)
    scope = (request.GET.get("scope") or "global").strip().lower()
    return JsonResponse(
        {"items": template_history(entity_type, entity_id, global_only=scope != "all")}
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
            or event.field not in EDITABLE_PROJECT_FIELDS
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
@track_download(resolve_ingest_export)
def ingest_export(request):
    """Download full data: every visible project with its Project Code, in the
    import layout, so it can be edited and uploaded back to update them.
    ?layout=district puts each district on its own sheet."""
    from .project_export import build_project_export_bytes, export_rows

    by_district = request.GET.get("layout") == "district"
    filename = excel_filename(
        "Full data district-wise" if by_district else "Full data for update"
    )
    response = HttpResponse(
        build_project_export_bytes(export_rows(request), by_district=by_district),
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
        from .master_crud import delete_project_files

        counts = {
            "projects": Project.objects.count(),
            "batches": ImportBatch.objects.count(),
            "runs": ReportRun.objects.count(),
            "events": ActivityEvent.objects.count(),
        }
        for run in ReportRun.objects.exclude(output_file=""):
            try:
                run.output_file.delete(save=False)
            except OSError:
                pass
        delete_project_files()
        Project.objects.all().delete()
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


MASTER_EXPORT_COLUMNS = [
    ("district", "District Name"),
    ("constituency", "Vidhan Sabha"),
    ("subdivision", "Subdivision"),
    ("block", "Block"),
    ("panchayat", "Panchayat"),
    ("ward_no", "Ward"),
    ("location", "Location"),
    ("facility_type", "Facility Type"),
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
    ("status_label", "Status"),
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
    # Project-form stage columns (read-only, latest record per stage).
    *[(col.key, col.label) for col in STAGE_COLUMNS],
]

# Visual categories (project-form sidebar sections) for the interactive checklist,
# Excel band row and PPT table band. Keep ids in sync with the frontend COLUMN_GROUPS.
COLUMN_CATEGORIES = [
    ("details", "Project Details"),
    ("planning", "Planning"),
    ("approvals", "Approvals & Revisions"),
    ("tender", "Tender & Agreement"),
    ("progress", "Progress"),
    ("bills", "Bills & Payments"),
    ("issues", "Project Issues"),
]
_EXISTING_COLUMN_CATEGORY = {
    **dict.fromkeys(
        (
            "district",
            "constituency",
            "subdivision",
            "block",
            "panchayat",
            "ward_no",
            "location",
            "facility_type",
            "project_name",
            "fund",
        ),
        "details",
    ),
    **dict.fromkeys(
        ("aa_amount", "aa_amount_comments", "revised_aa_amount", "revised_amount"),
        "approvals",
    ),
    **dict.fromkeys(
        (
            "nit_publish_date",
            "tec_completed",
            "financial_complete",
            "loa_issued",
            "agency",
            "agency_notes",
            "agreement_amount",
            "agreement_amount_comments",
            "agreement_date",
            "work_order_date",
            "start_date",
            "duration_tentative",
            "completion_date",
        ),
        "tender",
    ),
    **dict.fromkeys(
        (
            "physical_pct",
            "financial_pct",
            "previous_physical_pct",
            "previous_financial_pct",
            "difference_physical_pct",
            "difference_financial_pct",
            "status_label",
            "current_status",
            "remarks",
            "expected_completion",
            "actual_completion_date",
        ),
        "progress",
    ),
    "land_issue_details": "issues",
    **dict.fromkeys(
        (
            "bill_amount_hq",
            "bill_submitted_date",
            "expenditure",
            "fund_requirement",
            "fund_requirement_2026_09",
            "fund_requirement_2026_10",
            "fund_requirement_2026_11",
            "fund_requirement_2026_12",
        ),
        "bills",
    ),
}
MASTER_COLUMN_CATEGORY = {
    **_EXISTING_COLUMN_CATEGORY,
    **{col.key: col.category for col in STAGE_COLUMNS},
}
_CATEGORY_LABELS = dict(COLUMN_CATEGORIES)
# Coloured category row above the header in Interactive Excel / PPT downloads.
# True = show, False = hide (restart the backend after changing).
SHOW_CATEGORY_BAND = False
# Light band fills (hex, no '#') shared by the Excel and PPT category rows.
CATEGORY_COLORS = {
    "details": "D9E1F2",
    "planning": "E2EFDA",
    "approvals": "FFF2CC",
    "tender": "FCE4D6",
    "progress": "E4DFEC",
    "bills": "DDEBF7",
    "issues": "F8D7DA",
}


def column_category(key):
    """(id, label) of a register column's category, or ("", "") when it has none."""
    category = MASTER_COLUMN_CATEGORY.get(key, "")
    return category, _CATEGORY_LABELS.get(category, "")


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
    from .abstract import STATUS_PRIORITY_SORT_KEY, status_priority_row_key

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
        rows = sorted(rows, key=status_priority_row_key)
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
@require_POST
@track_download(resolve_preview_report)
def preview_export(request, code):
    code = (code or "").upper()
    payload = parse_request_body(request) or {}
    as_on = _parse_date(payload.get("as_on_date"))
    sheet = (payload.get("sheet") or "").strip()
    if code in {"ABS", "ABSTRACT", "R14"}:
        from .abstract import export_abstract_preview

        try:
            include_leaf = payload.get("include_leaf")
            if include_leaf is None:
                include_leaf = True
            else:
                include_leaf = parse_bool(include_leaf, True)
            return export_abstract_preview(
                as_on,
                sheet,
                request,
                payload.get("filters"),
                include_leaf=include_leaf,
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
        payload.get("register_view"),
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
                payload.get("register_view"),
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
@track_download(resolve_interactive)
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
    # Heading of every sheet / PDF page: the saved report's name, else the page's.
    preview["report_title"] = str(payload.get("title") or "").strip()[:200]
    if payload.get("file") == "xlsx_single":
        # Every row on one sheet ("All projects"), in one file: no groups, no ZIP.
        preview = {
            **preview,
            "sheet_by": "",
            "sheets": [],
            "split_by_district": False,
            # With summary: one "Summary" sheet, then the "All projects" sheet.
            "single_sheet": True,
        }
        rows = [{**row, "sheet_code": "all"} for row in rows]
        sheet = ""
    include_summary = payload.get("include_district_summary")
    if include_summary is None:
        include_summary = False
    else:
        include_summary = parse_bool(include_summary, False)
    if payload.get("file") == "pdf" and include_summary:
        return JsonResponse(
            {
                "error": "PDF download does not include the district summary. "
                "Turn off 'With summary' or download Excel."
            },
            status=400,
        )
    try:
        if payload.get("file") == "pdf":
            return interactive_pdf_response(preview, rows, as_on, current_sheet=sheet)
        return interactive_export_response(
            preview,
            rows,
            as_on,
            current_sheet=sheet,
            include_district_summary=bool(include_summary),
            request=request,
        )
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except Exception:
        return JsonResponse(
            {"error": "Could not build the Interactive Report download."},
            status=500,
        )


def _serialize_preset_row(row, user, mine=None):
    item = serialize_preset(row)
    item.update(sharing_fields(row, user, mine))
    item["created_date"] = _fmt_dt(row.created_date)
    item["updated_date"] = _fmt_dt(row.updated_date)
    return item


def _preset_list_response(rows, serialize, user):
    from authentication.access import is_state_level

    rows = list(rows)
    mine = my_signatures(rows, user)
    return JsonResponse(
        {
            "items": [serialize(row, user, mine) for row in rows],
            "is_admin": is_state_level(user),
        }
    )


PRESET_ALREADY_GLOBAL = "This report is already in Global Reports."
PRESET_ALREADY_MINE = "This report is already in your My Reports."
PRESET_COPY_GLOBAL_ONLY = "Only Global reports can be copied to My Reports."


def _preset_share(request, row, serialize):
    payload = parse_request_body(request) or {}
    row.is_global = parse_bool(payload.get("is_global"), False)
    if row.is_global and global_duplicate(row) is not None:
        return JsonResponse({"error": PRESET_ALREADY_GLOBAL}, status=409)
    row.save(update_fields=["is_global", "updated_date"])
    return JsonResponse({"item": serialize(row, request.user)})


def _preset_update(request, row, fields, serialize):
    """Save edits; a Global report may not be changed into a copy of another."""
    before = preset_signature(row)
    for key, value in fields.items():
        setattr(row, key, value)
    if (
        row.is_global
        and preset_signature(row) != before
        and global_duplicate(row) is not None
    ):
        return JsonResponse({"error": PRESET_ALREADY_GLOBAL}, status=409)
    row.save()
    return JsonResponse({"item": serialize(row, request.user)})


def _preset_copy(request, row, serialize):
    """Copy a Global report into the user's My Reports as a private report."""
    if row.created_by_id == request.user.id:
        return JsonResponse({"error": PRESET_ALREADY_MINE}, status=409)
    if not row.is_global:
        return JsonResponse({"error": PRESET_COPY_GLOBAL_ONLY}, status=400)
    if owned_duplicate(request.user, row) is not None:
        return JsonResponse({"error": PRESET_ALREADY_MINE}, status=409)
    copy = copy_preset(row, request.user)
    return JsonResponse({"item": serialize(copy, request.user)}, status=201)


PRESET_OWNER_ONLY = "Only the owner can change this saved report. Save it as a copy instead."


@login_required
@csrf_exempt
def interactive_presets(request):
    if request.method == "GET":
        rows = visible_presets(
            InteractivePreset.objects.select_related("created_by"), request.user
        )
        return _preset_list_response(rows, _serialize_preset_row, request.user)
    if request.method != "POST":
        return method_not_allowed()
    payload = parse_request_body(request) or {}
    try:
        fields = preset_config_from_payload(payload)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    row = InteractivePreset.objects.create(created_by=request.user, **fields)
    return JsonResponse(
        {"item": _serialize_preset_row(row, request.user)},
        status=201,
    )


def _preset_or_404(preset_id, user):
    qs = visible_presets(InteractivePreset.objects.select_related("created_by"), user)
    return qs.filter(pk=preset_id).first()


@login_required
@csrf_exempt
@require_POST
def interactive_preset_item(request, preset_id):
    from .column_layouts import sync_preset_layout

    row = _preset_or_404(preset_id, request.user)
    if row is None:
        return JsonResponse({"error": "Saved report not found."}, status=404)
    if not can_manage_preset(request.user, row):
        return JsonResponse({"error": PRESET_OWNER_ONLY}, status=403)
    payload = parse_request_body(request) or {}
    try:
        fields = preset_config_from_payload(payload)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    response = _preset_update(request, row, fields, _serialize_preset_row)
    if response.status_code == 200:
        sync_preset_layout(row, request.user)
    return response


@login_required
@csrf_exempt
@require_POST
def interactive_preset_share(request, preset_id):
    row = _preset_or_404(preset_id, request.user)
    if row is None:
        return JsonResponse({"error": "Saved report not found."}, status=404)
    if not can_manage_preset(request.user, row):
        return JsonResponse({"error": PRESET_OWNER_ONLY}, status=403)
    return _preset_share(request, row, _serialize_preset_row)


@login_required
@csrf_exempt
@require_POST
def interactive_preset_copy(request, preset_id):
    row = _preset_or_404(preset_id, request.user)
    if row is None:
        return JsonResponse({"error": "Saved report not found."}, status=404)
    return _preset_copy(request, row, _serialize_preset_row)


@login_required
@csrf_exempt
@require_POST
def interactive_preset_delete(request, preset_id):
    row = _preset_or_404(preset_id, request.user)
    if row is None:
        return JsonResponse({"error": "Saved report not found."}, status=404)
    if not can_manage_preset(request.user, row):
        return JsonResponse({"error": PRESET_OWNER_ONLY}, status=403)
    row.delete()
    return JsonResponse({"message": "Saved report removed.", "id": preset_id})


def _serialize_presentation_preset_row(row, user, mine=None):
    item = serialize_presentation_preset(row)
    item.update(sharing_fields(row, user, mine))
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
    if not str((settings.get("title") if isinstance(settings, dict) else "") or "").strip():
        raise ValueError("Enter a cover title.")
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
@track_download(resolve_presentation)
def presentations_export(request):
    body = parse_request_body(request) or {}
    if body.get("export_mode") == "blocks":
        try:
            as_on = _parse_date(body.get("as_on_date"))
            rows, _filters = presentation_filtered_rows(
                as_on, body.get("setup_filters"), request
            )
            settings = body.get("settings") or {}
            return blocks_pptx_response(
                rows,
                as_on,
                settings=settings,
                title=body.get("title") or settings.get("title") or "",
            )
        except ValueError as exc:
            return JsonResponse({"error": str(exc)}, status=400)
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
        rows = visible_presets(
            PresentationPreset.objects.select_related("created_by"), request.user
        )
        return _preset_list_response(
            rows, _serialize_presentation_preset_row, request.user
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
        {"item": _serialize_presentation_preset_row(row, request.user)},
        status=201,
    )


def _presentation_preset_or_404(preset_id, user):
    qs = visible_presets(PresentationPreset.objects.select_related("created_by"), user)
    return qs.filter(pk=preset_id).first()


@login_required
@csrf_exempt
@require_POST
def presentations_preset_item(request, preset_id):
    row = _presentation_preset_or_404(preset_id, request.user)
    if row is None:
        return JsonResponse({"error": "Saved presentation not found."}, status=404)
    if not can_manage_preset(request.user, row):
        return JsonResponse({"error": PRESET_OWNER_ONLY}, status=403)
    payload = parse_request_body(request) or {}
    try:
        fields = presentation_preset_config(payload)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    return _preset_update(request, row, fields, _serialize_presentation_preset_row)


@login_required
@csrf_exempt
@require_POST
def presentations_preset_share(request, preset_id):
    row = _presentation_preset_or_404(preset_id, request.user)
    if row is None:
        return JsonResponse({"error": "Saved presentation not found."}, status=404)
    if not can_manage_preset(request.user, row):
        return JsonResponse({"error": PRESET_OWNER_ONLY}, status=403)
    return _preset_share(request, row, _serialize_presentation_preset_row)


@login_required
@csrf_exempt
@require_POST
def presentations_preset_copy(request, preset_id):
    row = _presentation_preset_or_404(preset_id, request.user)
    if row is None:
        return JsonResponse({"error": "Saved presentation not found."}, status=404)
    return _preset_copy(request, row, _serialize_presentation_preset_row)


@login_required
@csrf_exempt
@require_POST
def presentations_preset_delete(request, preset_id):
    row = _presentation_preset_or_404(preset_id, request.user)
    if row is None:
        return JsonResponse({"error": "Saved presentation not found."}, status=404)
    if not can_manage_preset(request.user, row):
        return JsonResponse({"error": PRESET_OWNER_ONLY}, status=403)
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
@track_download(resolve_run)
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


def _upload_error(upload, *, kind=None, noun=None):
    return upload_error(upload, kind=kind, noun=noun)


def _reject_large_upload(upload, *, kind=None, noun=None):
    error = _upload_error(upload, kind=kind, noun=noun)
    if error:
        return JsonResponse({"error": error}, status=400)
    return None


@login_required
@csrf_exempt
def column_layouts(request):
    from .column_layouts import report_specs, resolve_layout_rows, serialize_layout

    if request.method != "GET":
        return method_not_allowed()
    # Personal layout → global default → built-in, the same rule export/preview use.
    saved = {
        code: {
            "column_keys": row.column_keys,
            "hidden_keys": row.hidden_keys if isinstance(row.hidden_keys, list) else [],
        }
        for code, row in resolve_layout_rows(request.user).items()
    }
    items = []
    for spec in report_specs(request.user):
        row = saved.get(spec["code"]) or {}
        payload = serialize_layout(
            spec["code"],
            row.get("column_keys"),
            row.get("hidden_keys"),
            user=request.user,
        )
        if payload:
            items.append(payload)
    return JsonResponse({"items": items, "can_edit": _is_reports_su(request.user)})


def _layout_source(row) -> str:
    if row is None:
        return "built-in"
    return "global" if row.user_id is None else "personal"


def _preset_layout_visible(code, user) -> bool:
    """A saved report's layout can only be saved by a login that can see that report."""
    from .column_layouts import parse_interactive_preset_id

    preset_id = parse_interactive_preset_id(code)
    if preset_id is None:
        return True
    return visible_presets(InteractivePreset.objects.filter(pk=preset_id), user).exists()


def _inspect_target(request):
    """(user, error) for ``?user_id=``: only Admin/Super User may look at another login."""
    raw = request.GET.get("user_id")
    if raw in (None, ""):
        return None, None
    try:
        user_id = int(raw)
    except (TypeError, ValueError):
        return None, JsonResponse({"error": "Invalid user_id"}, status=400)
    if user_id == request.user.id:
        return None, None
    if not _is_reports_admin(request.user):
        return None, JsonResponse(
            {"error": "Admin or Super User access required"}, status=403
        )
    target = AuthUser.objects.filter(pk=user_id).first()
    if target is None:
        return None, JsonResponse({"error": "User not found"}, status=404)
    return target, None


@login_required
@csrf_exempt
def column_layout_item(request, code):
    from .audit import reset_current_user, set_current_user
    from .column_layouts import (
        _layout_row,
        is_personal_code,
        serialize_layout,
        sync_interactive_preset_columns,
        validate_column_keys,
        validate_hidden_keys,
    )
    from .models import ReportColumnLayout

    code = (code or "").strip()
    if request.method == "GET":
        target, error = _inspect_target(request)
        if error:
            return error
        if target is not None:
            # Read-only: show what that login sees (own row → global → built-in).
            token = set_current_user(target)
            try:
                payload = serialize_layout(code, user=target)
                row = _layout_row(code, user=target)
            finally:
                reset_current_user(token)
            if not payload:
                return JsonResponse({"error": "Unknown report"}, status=404)
            payload.update(
                can_edit=False,
                read_only=True,
                user_id=target.id,
                source=_layout_source(row),
            )
            return JsonResponse(payload)
        payload = serialize_layout(code, user=request.user)
        if not payload:
            return JsonResponse({"error": "Unknown report"}, status=404)
        payload["can_edit"] = _can_edit_layout(request.user, code)
        payload["source"] = _layout_source(_layout_row(code))
        return JsonResponse(payload)
    if request.method != "POST":
        return method_not_allowed()
    personal = is_personal_code(code)
    if not _can_edit_layout(request.user, code):
        message = "Reports access required" if personal else "Super User access required"
        return JsonResponse({"error": message}, status=403)
    if not _preset_layout_visible(code, request.user):
        return JsonResponse({"error": "Unknown report"}, status=404)
    body = parse_request_body(request) or {}
    try:
        keys = validate_column_keys(code, body.get("column_keys"))
        hidden = validate_hidden_keys(code, body.get("hidden_keys"), keys)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    # Project View / Interactive: always the caller's own row (any user_id in the body is
    # ignored). ABS, R1 and scheme layouts are shared: the global row, Super User only.
    row, _created = ReportColumnLayout.objects.update_or_create(
        user=request.user if personal else None,
        code=code,
        defaults={
            "column_keys": keys,
            "hidden_keys": hidden,
            "updated_by": request.user,
        },
    )
    sync_interactive_preset_columns(code, keys, hidden, user=request.user)
    # Reports that are not listed on the Column order page (R1, schemes) have no spec.
    payload = serialize_layout(
        code, row.column_keys, row.hidden_keys, user=request.user
    ) or {
        "code": code,
        "column_keys": row.column_keys,
        "hidden_keys": row.hidden_keys,
    }
    payload["can_edit"] = True
    payload["source"] = _layout_source(row)
    return JsonResponse(payload)


def _clear_project_view(user):
    """Remove the login's saved view; its personal column layout (if any) is kept."""
    from .column_layouts import PROJECT_VIEW_CODE, _has_columns
    from .models import ReportColumnLayout

    row = ReportColumnLayout.objects.filter(user=user, code=PROJECT_VIEW_CODE).first()
    if row is None:
        return
    if _has_columns(row):
        row.filters = {}
        row.save()
    else:
        row.delete()  # the row only held the view


@login_required
@csrf_exempt
def project_view(request):
    """Save My View: the login's own Project View filters, sort and district."""
    from .column_layouts import (
        PROJECT_VIEW_CODE,
        clean_project_view,
        project_view_is_empty,
        project_view_payload,
    )
    from .models import ReportColumnLayout

    if not _has_reports_access(request.user):
        return JsonResponse({"error": "Reports access required"}, status=403)
    if request.method == "GET":
        row = ReportColumnLayout.objects.filter(
            user=request.user, code=PROJECT_VIEW_CODE
        ).first()
        return JsonResponse({"view": project_view_payload(row)})
    if request.method != "POST":
        return method_not_allowed()
    try:
        view = clean_project_view(parse_request_body(request) or {})
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    if project_view_is_empty(view):
        _clear_project_view(request.user)
        return JsonResponse({"view": None})
    # Only the filters field is written: the login's saved columns stay as they are.
    ReportColumnLayout.objects.update_or_create(
        user=request.user,
        code=PROJECT_VIEW_CODE,
        defaults={"filters": view, "updated_by": request.user},
    )
    return JsonResponse({"view": view})


@login_required
@csrf_exempt
def project_view_reset(request):
    if request.method != "POST":
        return method_not_allowed()
    if not _has_reports_access(request.user):
        return JsonResponse({"error": "Reports access required"}, status=403)
    _clear_project_view(request.user)
    return JsonResponse({"view": None})


@login_required
@csrf_exempt
def column_layout_users(request):
    """Admin/Super User: every login and the personal layouts it has saved."""
    from .models import ReportColumnLayout

    if request.method != "GET":
        return method_not_allowed()
    if not _is_reports_admin(request.user):
        return JsonResponse({"error": "Admin or Super User access required"}, status=403)
    saved = {}
    for row in ReportColumnLayout.objects.filter(user__isnull=False).order_by("code"):
        saved.setdefault(row.user_id, []).append(
            {"code": row.code, "updated_date": _fmt_dt(row.updated_date)}
        )
    items = [
        {
            "user_id": user.id,
            "username": user.username,
            "email": user.email,
            "full_name": user.get_full_name(),
            "role": user.role,
            "layouts": saved.get(user.id, []),
        }
        for user in AuthUser.objects.order_by("username")
    ]
    return JsonResponse({"items": items})


@login_required
@csrf_exempt
def column_layout_reset(request, code):
    """Admin/Super User: delete one login's personal layout so it falls back to the default."""
    from .column_layouts import is_personal_code
    from .models import ReportColumnLayout

    if request.method != "POST":
        return method_not_allowed()
    if not _is_reports_admin(request.user):
        return JsonResponse({"error": "Admin or Super User access required"}, status=403)
    code = (code or "").strip()
    if not is_personal_code(code):
        return JsonResponse({"error": "Only personal layouts can be reset"}, status=400)
    body = parse_request_body(request) or {}
    raw = body.get("user_id")
    if isinstance(raw, bool) or raw in (None, ""):
        return JsonResponse({"error": "user_id is required"}, status=400)
    try:
        user_id = int(raw)
    except (TypeError, ValueError):
        return JsonResponse({"error": "Invalid user_id"}, status=400)
    if not AuthUser.objects.filter(pk=user_id).exists():
        return JsonResponse({"error": "User not found"}, status=404)
    # user_id is a concrete id, so this can never match the global (NULL) row.
    deleted, _detail = ReportColumnLayout.objects.filter(user_id=user_id, code=code).delete()
    return JsonResponse({"code": code, "user_id": user_id, "deleted": deleted})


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
    from .software_settings import (save_amount_bracket_edges,
                                    save_file_upload_limits,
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
    if "amount_bracket_edges" in body:
        try:
            save_amount_bracket_edges(body.get("amount_bracket_edges"), user=request.user)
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


def _serialize_work_type(item):
    rows = getattr(item, "progress_count", None)
    if rows is None:
        rows = item.progress_details.count()
    return {
        "id": item.id,
        "name": item.name,
        "is_active": item.is_active,
        "progress_rows": rows,
    }


def _work_type_qs():
    return PhysicalWorkType.objects.annotate(
        progress_count=Count("progress_details")
    ).order_by("name")


@login_required
@csrf_exempt
def work_types(request):
    if request.method == "GET":
        return JsonResponse(
            {
                "items": [_serialize_work_type(item) for item in _work_type_qs()],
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
        return JsonResponse({"error": "Work type name is required"}, status=400)
    if PhysicalWorkType.objects.filter(name__iexact=name).exists():
        return JsonResponse({"error": "That work type already exists"}, status=409)
    obj = PhysicalWorkType.objects.create(
        name=name, is_active=parse_bool(body.get("is_active"), True)
    )
    record_activity(
        actor=request.user,
        source=ActivitySource.CELL,
        entity_type="work_type",
        entity_id=obj.id,
        entity_label=obj.name,
        field="name",
        old_value="",
        new_value=obj.name,
        meta={"action": "create"},
    )
    return JsonResponse({"item": _serialize_work_type(obj)}, status=201)


@login_required
@csrf_exempt
@require_POST
def work_type_item(request, pk):
    if not _is_reports_su(request.user):
        return JsonResponse({"error": "Super User access required"}, status=403)
    obj = PhysicalWorkType.objects.filter(pk=pk).first()
    if not obj:
        return JsonResponse({"error": "Work type not found"}, status=404)
    body = parse_request_body(request) or {}
    name = _clean_name(body.get("name", obj.name))
    if not name:
        return JsonResponse({"error": "Work type name is required"}, status=400)
    if PhysicalWorkType.objects.exclude(pk=pk).filter(name__iexact=name).exists():
        return JsonResponse({"error": "That work type already exists"}, status=409)
    old_name, old_active = obj.name, obj.is_active
    obj.name = name
    if "is_active" in body:
        obj.is_active = parse_bool(body.get("is_active"), obj.is_active)
    obj.save()
    _log_master_change(request, "work_type", obj, obj.name, "name", old_name, obj.name)
    _log_master_change(
        request,
        "work_type",
        obj,
        obj.name,
        "is_active",
        "Yes" if old_active else "No",
        "Yes" if obj.is_active else "No",
    )
    return JsonResponse({"item": _serialize_work_type(obj)})


@login_required
@csrf_exempt
@require_POST
def work_type_delete(request, pk):
    if not _is_reports_su(request.user):
        return JsonResponse({"error": "Super User access required"}, status=403)
    obj = PhysicalWorkType.objects.filter(pk=pk).first()
    if not obj:
        return JsonResponse({"error": "Work type not found"}, status=404)
    if obj.progress_details.exists():
        return JsonResponse(
            {
                "error": (
                    "This work type is used by physical progress records "
                    "and cannot be removed."
                )
            },
            status=409,
        )
    label, obj_id = obj.name, obj.id
    obj.delete()
    record_activity(
        actor=request.user,
        source=ActivitySource.CELL,
        entity_type="work_type",
        entity_id=obj_id,
        entity_label=label,
        field="",
        old_value=label,
        new_value="",
        meta={"action": "delete"},
    )
    return JsonResponse({"message": "Removed work type", "id": obj_id})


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
def projects_audit_lists(request):
    from authentication.access import is_state_level
    from django.core.paginator import Paginator, EmptyPage
    from .project_audit import ProjectAudit, serialize_project_audit
    
    terms = []
    if not is_state_level(request.user):
        return JsonResponse(
            {"error": "Admin access required"},
            status=403
        )
    qs = ProjectAudit.objects.select_related("updated_by")

    # Columns filter
    columns = (request.GET.get("columns") or "").strip()
    if columns:
        terms = [term.strip() for term in columns.split(",") if term.strip()]

    query = Q()
    for term in terms:
        query |= Q(columns__icontains=term)
    qs = qs.filter(query)

    # Filters
    action = (request.GET.get("action") or "").strip()
    if action:
        qs = qs.filter(action=action)

    # Sorting
    allowed_sort_fields = {
        "id": "id",
        "action": "action",
        "columns": "columns",
        "updated_by": "updated_by__username",
        "updated_on": "updated_on",
    }

    sort_by = request.GET.get("sort_by", "updated_on").strip()
    sort_order = request.GET.get("sort_order", "desc").strip().lower()
    sort_field = allowed_sort_fields.get(sort_by, "updated_on")
    sort_prefix = "" if sort_order == "asc" else "-"
    ordering = [f"{sort_prefix}{sort_field}"]
    if sort_field != "id":
        ordering.append(f"{sort_prefix}id")
    qs = qs.order_by(*ordering)

    # Pagination
    try:
        page = max(int(request.GET.get("page", 1)), 1)
    except (ValueError, TypeError):
            page = 1

    try:
        limit = int(request.GET.get("limit", 50))
        limit = min(max(limit, 1), 200)
    except (ValueError, TypeError):
        limit = 50

    paginator = Paginator(qs, limit)
    try:
        page_obj = paginator.get_page(page)
    except EmptyPage:
        return JsonResponse({
            "items": [],
            "count": paginator.count,
            "page": page,
            "limit": limit,
            "total_pages": paginator.num_pages,
        })
    
    items = [
            serialize_project_audit(row)
            for row in page_obj.object_list
        ]
    
    result = JsonResponse({
            "items": items,
            "count": paginator.count,
            "page": page_obj.number if page_obj else 0,
            "limit": limit,
            "total_pages": paginator.num_pages,
            "has_next": page_obj.has_next(),
            "has_previous": page_obj.has_previous(),
        })
    return result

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
    try:
        restored = restore_audit(audit, request.user)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=409)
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
        if kind == "physical-progress-work":
            rows = rows.select_related("work_type", "created_by").prefetch_related(
                "photos"
            )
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
        "work_types": [
            {"id": item.id, "name": item.name}
            for item in PhysicalWorkType.objects.filter(
                Q(is_active=True) | Q(progress_details__project=project)
            )
            .distinct()
            .order_by("name")
        ],
        "block_name": project.block.name_en if project.block_id else "",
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
                            reuse_queryset, serialize_lifecycle_row)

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
        if kind == "physical-progress-work":
            rows = rows.select_related("work_type", "created_by").prefetch_related(
                "photos"
            )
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
            project_child_audits_store(
                request=request,
                project=project,
                row=row,
                kind=kind,
                action="create",
            )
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
                            reuse_queryset, serialize_lifecycle_row)
    from .project_audit_service import (
        lifecycle_audit_snapshot,
        project_child_audits_store,
    )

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
        # 1. Capture original database values
        old_data = lifecycle_audit_snapshot(row)
        apply_lifecycle_payload(
            row, kind, body, request.FILES, reuse_scope=reuse_queryset(kind, request)
        )
        with transaction.atomic():
            row.save()
            project_child_audits_store(
                request=request,
                project=project,
                row=row,
                kind=kind,
                action="update",
                old_data=old_data,
            )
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
    from .project_audit_service import (
    lifecycle_audit_snapshot,
    project_child_audits_store,
)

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
    old_data = lifecycle_audit_snapshot(row)
    with transaction.atomic():
        project_child_audits_store(
            request=request,
            project=project,
            row=row,
            kind=kind,
            action="delete",
            old_data=old_data,
        )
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


def _physical_progress_work_row(request, project_id, row_id):
    from .lifecycle import lifecycle_spec

    project, error = _lifecycle_project(request, project_id)
    if error:
        return None, None, error
    row = (
        lifecycle_spec("physical-progress-work")["model"]
        .objects.filter(pk=row_id, project=project)
        .first()
    )
    if not row:
        return None, None, JsonResponse({"error": "Record not found"}, status=404)
    return project, row, None


@login_required
@track_download(resolve_project_blocks)
def physical_progress_work_export_blocks(request, project_id):
    """Download a PPT with one slide per block of this project's physical progress."""
    if request.method != "GET":
        return method_not_allowed()
    project, error = _lifecycle_project(request, project_id)
    if error:
        return error
    as_on = _parse_date(request.GET.get("as_on_date"))
    rows = [{"id": project.id, "project_name": project.project_name or ""}]
    try:
        return blocks_pptx_response(
            rows, as_on, title=project.project_name or "Project"
        )
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)


@login_required
@csrf_exempt
def physical_progress_work_photos(request, project_id, row_id):
    from authentication.access import record_mutation_error

    from .lifecycle import serialize_event_image, serialize_lifecycle_row

    if request.method != "POST":
        return method_not_allowed()
    project, row, error = _physical_progress_work_row(request, project_id, row_id)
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
    photo = PhysicalProgressImage.objects.create(
        progress=row,
        image=upload,
        original_name=(upload.name or "")[:255],
    )
    return JsonResponse(
        {
            "item": serialize_lifecycle_row(request, "physical-progress-work", row),
            "photo": serialize_event_image(request, photo),
        },
        status=201,
    )


@login_required
@csrf_exempt
@require_POST
def physical_progress_work_photo_delete(request, project_id, row_id, photo_id):
    from authentication.access import record_mutation_error

    from .lifecycle import serialize_lifecycle_row

    project, row, error = _physical_progress_work_row(request, project_id, row_id)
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
        {"item": serialize_lifecycle_row(request, "physical-progress-work", row)}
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

def _get_filters(request):
    return {
        "scheme": request.GET.get("scheme") or None,
        "district": request.GET.get("district") or None,
        "financial_year": request.GET.get("financial_year") or None,
    }


@login_required
@require_GET
def aa_variance_agreement_dashboard(request):
    
    try:
        filters = _get_filters(request)
        dashboard = AAVarianceAgreementService.dashboard(
            filters=filters,
            user=request.user,
        )
        
        return JsonResponse(dashboard, safe=True)

    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    except Exception:
        import logging
        logging.getLogger(__name__).exception(
            "Administrative approval dashboard failed"
        )
        return JsonResponse(
            {"error": "Unable to load dashboard data"},
            status=500,
        )

@login_required
@require_GET
def aa_variance_agreement_dashboard_export(request):
    try:
        filters = _get_filters(request)

        queryset = AAVarianceAgreementService.base_queryset(
            user=request.user,
            scheme_id=filters.get("scheme"),
            district_id=filters.get("district"),
            financial_year=filters.get("financial_year"),
        )

        rows = AAVarianceAgreementService.project_rows(queryset)

        wb = Workbook()
        ws = wb.active
        ws.title = "AA vs Agreement"

        headers = [
            "Project Code",
            "Project Name",
            "Scheme",
            "District",
            "AA Amount (₹ Cr)",
            "Revised AA (₹ Cr)",
            "Agreement Amount (₹ Cr)",
            "Variance (₹ Cr)",
            "Variance (%)",
            "Agreement Above AA",
            "Has Agreement",
        ]

        ws.append(headers)

        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="214F78")
            cell.alignment = Alignment(horizontal="center")

        for row in rows:
            ws.append([
                row["project_code"],
                row["project_name"],
                row["scheme"],
                row["district"],
                to_crore(row["aa_amount"]),
                (
                    to_crore(row["revised_aa_amount"])
                    if row["revised_aa_amount"] is not None else None
                ),
                (
                    to_crore(row["agreement_amount"])
                    if row["agreement_amount"] is not None else None
                ),
                to_crore(row["variance_amount"]),
                row["variance_percent"],
                "Yes" if row["agreement_above_aa"] else "No",
                "Yes" if row["has_agreement"] else "No",
            ])

        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

        for column in ws.columns:
            letter = column[0].column_letter
            ws.column_dimensions[letter].width = min(
                max(
                    len(str(cell.value or ""))
                    for cell in column
                ) + 3,
                45,
            )

        output = BytesIO()
        wb.save(output)
        output.seek(0)

        response = HttpResponse(
            output.getvalue(),
            content_type=(
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet"
            ),
        )

        response["Content-Disposition"] = (
            'attachment; filename="AA_Agreement_Dashboard.xlsx"'
        )

        return response

    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    except Exception:
        import logging
        logging.getLogger(__name__).exception(
            "Administrative approval dashboard export failed"
        )
        return JsonResponse(
            {"error": "Unable to export dashboard data"},
            status=500,
        )

def to_crore(value):
    return round(float(value) / 10000000, 4) if value is not None else None