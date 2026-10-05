"""Project-master register: one row per rg_projects row, latest lifecycle child."""

from datetime import date
from decimal import Decimal
import json
from pathlib import Path

from django.db.models import Count, F, OuterRef, Q, Subquery, Value
from django.db.models.fields import DecimalField
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET

from authentication.access import apply_project_scope
from core_app.view_helpers import parse_date_value, parse_int

from .models import (AdministrativeApproval, AdministrativeRevision,
                     FinancialProgress, FinancialProjection,
                     PhysicalProgress, Project, ProjectAgreement, ProjectBill,
                     ProjectDpr, ProjectIssue, ProjectMilestone, ProjectStatus,
                     SupplementaryDetail, TechnicalRevision, TenderDetail)

CR_TO_RUPEES = Decimal("10000000")

# Fund-requirement columns for the current reporting window (Sep'26–Dec'26).
# Heading-driven for now; later this can become a shared scalable month map.
FUND_REQUIREMENT_MONTHS = {
    "fund_requirement_2026_09": date(2026, 9, 1),
    "fund_requirement_2026_10": date(2026, 10, 1),
    "fund_requirement_2026_11": date(2026, 11, 1),
    "fund_requirement_2026_12": date(2026, 12, 1),
}
FUND_REQUIREMENT_WINDOW_START = date(2026, 9, 1)
FUND_REQUIREMENT_WINDOW_END = date(2026, 12, 31)


def _order(*order):
    resolved = []
    for item in order:
        if isinstance(item, str) and item.startswith("-") and item != "-id":
            resolved.append(F(item[1:]).desc(nulls_last=True))
        else:
            resolved.append(item)
    return resolved


def _latest(model, field, *order, as_on_date=None, date_field=None, **filters):
    qs = model.objects.filter(project_id=OuterRef("pk"), **filters)
    if as_on_date and date_field:
        qs = qs.filter(**{f"{date_field}__lte": as_on_date})
    return Subquery(qs.order_by(*_order(*order)).values(field)[:1])


def _nth_latest(model, field, index, *order, as_on_date=None, date_field=None):
    """index=0 latest, index=1 previous, etc."""
    qs = model.objects.filter(project_id=OuterRef("pk"))
    if as_on_date and date_field:
        qs = qs.filter(**{f"{date_field}__lte": as_on_date})
    return Subquery(
        qs.order_by(*_order(*order)).values(field)[index : index + 1]
    )


def _projection_fund(month: date):
    """Match Financial Projection rows by column heading month (any day in that month)."""
    return Subquery(
        FinancialProjection.objects.filter(
            project_id=OuterRef("pk"),
            as_on_date__year=month.year,
            as_on_date__month=month.month,
            as_on_date__gte=FUND_REQUIREMENT_WINDOW_START,
            as_on_date__lte=FUND_REQUIREMENT_WINDOW_END,
        )
        .order_by("-as_on_date", "-id")
        .values("assumed_expenditure_amount")[:1]
    )


def _forecast_fund(month: date):
    """Heading-driven: financial projection for that month; blank when none."""
    return _projection_fund(month)


def _annotate_latest_subset(qs, as_on_date=None, only=None):
    aa = ("-approval_date", "-id")
    rev = ("-letter_date", "-id")
    tender = ("-nit_publish_date", "-id")
    agreement = ("-agreement_date", "-id")
    tech_rev = ("-letter_date", "-id")
    dpr = ("-report_date", "-id")
    supp = ("-letter_date", "-id")
    phys = ("-report_date", "-id")
    fin = ("-report_date", "-id")
    milestone = ("-as_on_date", "-id")
    bill = ("-submitted_date", "-ra_bill_date", "-id")
    issue = ("-reported_on", "-id")
    annotations = {
        "aa_amount": _latest(AdministrativeApproval, "amount", *aa),
        "lc_aa_amount_comments": _latest(AdministrativeApproval, "remarks", *aa),
        "revised_aa_amount": _latest(AdministrativeRevision, "revised_amount", *rev),
        "lc_aa_amount_revision_date": _latest(AdministrativeRevision, "letter_date", *rev),
        "lc_revised_aa_comments": _latest(AdministrativeRevision, "remarks", *rev),
        "dpr_amount": _latest(ProjectDpr, "amount", *dpr),
        "nit_publish_date": _latest(TenderDetail, "nit_publish_date", *tender),
        "lc_nit_publish_comment": _latest(TenderDetail, "nit_remarks", *tender),
        "tec_completed": _latest(TenderDetail, "technical_evaluation_completed", *tender),
        "lc_tec_completed_comment": _latest(
            TenderDetail, "tender_evaluation_remarks", *tender
        ),
        "financial_complete": _latest(TenderDetail, "financial_bid_completed", *tender),
        "lc_financial_complete_comment": _latest(
            TenderDetail, "financial_bid_remarks", *tender
        ),
        "loa_issued": _latest(TenderDetail, "loa_issue_date", *tender),
        "lc_loa_issued_file": _latest(TenderDetail, "loa_attachment", *tender),
        "lc_loa_issued_file_name": _latest(TenderDetail, "loa_attachment_name", *tender),
        "loa_tender_id": _latest(TenderDetail, "id", *tender),
        "lc_loa_issued_note": _latest(TenderDetail, "loa_issued", *tender),
        "agency_name": _latest(ProjectAgreement, "agency__name", *agreement),
        "agency_notes": _latest(ProjectAgreement, "agency_notes", *agreement),
        "agreement_amount": _latest(ProjectAgreement, "agreement_amount", *agreement),
        "agreement_amount_comments": _latest(
            ProjectAgreement, "agreement_amount_comments", *agreement
        ),
        "agreement_date": _latest(ProjectAgreement, "agreement_date", *agreement),
        "work_order_date": _latest(ProjectAgreement, "work_order_date", *agreement),
        "start_date": _latest(ProjectAgreement, "start_date", *agreement),
        "duration_months": _latest(ProjectAgreement, "duration_months", *agreement),
        "completion_date": _latest(ProjectAgreement, "completion_date", *agreement),
        "actual_completion_date": _latest(
            ProjectAgreement, "actual_completion_date", *agreement
        ),
        "revised_amount": _latest(TechnicalRevision, "revised_amount", *tech_rev),
        "expected_completion": _latest(SupplementaryDetail, "expected_completion", *supp),
        "latest_physical": _latest(
            PhysicalProgress,
            "physical_pct",
            *phys,
            as_on_date=as_on_date,
            date_field="report_date",
        ),
        "previous_physical": _nth_latest(
            PhysicalProgress,
            "physical_pct",
            1,
            *phys,
            as_on_date=as_on_date,
            date_field="report_date",
        ),
        "latest_physical_remarks": _latest(
            PhysicalProgress,
            "remarks",
            *phys,
            as_on_date=as_on_date,
            date_field="report_date",
        ),
        "latest_physical_update": _latest(
            PhysicalProgress,
            "update_remarks",
            *phys,
            as_on_date=as_on_date,
            date_field="report_date",
        ),
        "latest_physical_on": _latest(
            PhysicalProgress,
            "report_date",
            *phys,
            as_on_date=as_on_date,
            date_field="report_date",
        ),
        "latest_financial": _latest(
            FinancialProgress,
            "financial_pct",
            *fin,
            as_on_date=as_on_date,
            date_field="report_date",
        ),
        "previous_financial": _nth_latest(
            FinancialProgress,
            "financial_pct",
            1,
            *fin,
            as_on_date=as_on_date,
            date_field="report_date",
        ),
        "latest_work": _latest(
            ProjectMilestone,
            "work_details",
            *milestone,
            as_on_date=as_on_date,
            date_field="as_on_date",
        ),
        "latest_expenditure": _latest(
            ProjectMilestone,
            "expenditure_amount",
            *milestone,
            as_on_date=as_on_date,
            date_field="as_on_date",
        ),
        "bill_amount_hq": _latest(ProjectBill, "amount_submitted_hq", *bill),
        "bill_submitted_date": _latest(ProjectBill, "submitted_date", *bill),
        "land_issue_details": _latest(
            ProjectIssue,
            "issue_details",
            *issue,
            issue_type__name__iexact="Land Issue",
        ),
    }
    today = timezone.localdate()
    current_month = date(today.year, today.month, 1)
    if FUND_REQUIREMENT_WINDOW_START <= current_month <= FUND_REQUIREMENT_WINDOW_END:
        annotations["fund_requirement"] = _projection_fund(current_month)
    else:
        annotations["fund_requirement"] = Value(
            None, output_field=DecimalField(max_digits=18, decimal_places=2)
        )
    for key, month in FUND_REQUIREMENT_MONTHS.items():
        annotations[key] = _forecast_fund(month)
    if only is not None:
        # Only the lifecycle subqueries the caller needs (filters/sort/facets).
        annotations = {
            name: expr for name, expr in annotations.items() if name in only
        }
    return qs.annotate(**annotations)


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
    "project_letter_date": "project_letter_date",
    "facility_type": "facility_type__name_en",
    "major_project_class": "major_project_class",
    "region": "district__region",
    "aa_amount": "aa_amount",
    "aa_amount_comments": "lc_aa_amount_comments",
    "revised_aa_amount": "revised_aa_amount",
    "aa_amount_revision_date": "lc_aa_amount_revision_date",
    "revised_aa_comments": "lc_revised_aa_comments",
    "nit_publish_date": "nit_publish_date",
    "nit_publish_comment": "lc_nit_publish_comment",
    "tec_completed": "tec_completed",
    "tec_completed_comment": "lc_tec_completed_comment",
    "financial_complete": "financial_complete",
    "financial_complete_comment": "lc_financial_complete_comment",
    "loa_issued": "loa_issued",
    "loa_issued_note": "lc_loa_issued_note",
    "agency": "agency_name",
    "agency_notes": "agency_notes",
    "agreement_amount": "agreement_amount",
    "agreement_amount_comments": "agreement_amount_comments",
    "revised_amount": "revised_amount",
    "agreement_date": "agreement_date",
    "work_order_date": "work_order_date",
    "start_date": "start_date",
    "duration_tentative": "duration_months",
    "completion_date": "completion_date",
    "actual_completion_date": "actual_completion_date",
    "physical_pct": "latest_physical",
    "financial_pct": "latest_financial",
    "previous_physical_pct": "previous_physical",
    "previous_financial_pct": "previous_financial",
    "status_label": "status",
    "current_status": "latest_physical_remarks",
    "remarks": "latest_physical_update",
    "expected_completion": "expected_completion",
    "land_issue_details": "land_issue_details",
    "bill_amount_hq": "bill_amount_hq",
    "bill_submitted_date": "bill_submitted_date",
    "expenditure": "latest_expenditure",
    "fund_requirement": "fund_requirement",
    "created_date": "created_date",
    "updated_date": "updated_date",
}
SORT_FIELDS.update({key: key for key in FUND_REQUIREMENT_MONTHS})

# Grid columns built from more than one lifecycle annotation.
_COLUMN_ANNOTATIONS = {
    "loa_issued": ("loa_issued", "lc_loa_issued_note"),
    "current_status": ("latest_physical_remarks", "latest_work"),
    "difference_physical_pct": ("latest_physical", "previous_physical"),
    "difference_financial_pct": ("latest_financial", "previous_financial"),
}
FILTER_KEYS = set(SORT_FIELDS) | set(_COLUMN_ANNOTATIONS)


def _needed_annotations(keys):
    """Annotation names required to serialize the given grid columns."""
    names = set()
    for key in keys:
        if key:
            names.update(_COLUMN_ANNOTATIONS.get(key, (SORT_FIELDS.get(key, key),)))
    return names


def _parse_filters(request):
    try:
        filters = json.loads(request.GET.get("filters") or "{}")
    except (TypeError, ValueError):
        return {}
    if not isinstance(filters, dict):
        return {}
    return {
        key: {str(value) for value in values}
        for key, values in filters.items()
        if key in FILTER_KEYS and isinstance(values, list) and values
    }


def _matches(row, filters):
    return all(str(row.get(key, "")) in values for key, values in filters.items())


def _amount(value):
    """Display lifecycle rupee amounts as crore for report/grid columns."""
    if value is None:
        return ""
    number = Decimal(value) / CR_TO_RUPEES
    if number == number.to_integral_value():
        return str(int(number))
    return format(number.normalize(), "f")


def _pct_diff(current, previous):
    if current is None or previous is None:
        return ""
    try:
        diff = Decimal(current) - Decimal(previous)
    except Exception:
        return ""
    from .views import _fmt_pct

    return _fmt_pct(diff)


def _file_url(request, instance, field_name):
    from .stored_files import stored_file_url_for

    if not instance or not field_name:
        return ""
    return stored_file_url_for(request, instance, field_name)


def _serialize_master(row, sl_no=None, request=None):
    from .views import FUND_LABELS, _fmt_dt, _fmt_pct, _iso_date, _status_label

    district = row.district
    scheme = row.scheme
    loa_name = (
        getattr(row, "lc_loa_issued_file_name", None)
        or Path(getattr(row, "lc_loa_issued_file", None) or "").name
    )
    loa_url = ""
    if loa_name and row.pk:
        from django.urls import reverse

        loa_url = reverse("report_gen:project_loa_file", args=[row.pk])
    loa_note = getattr(row, "lc_loa_issued_note", None) or ""
    loa_date = _iso_date(getattr(row, "loa_issued", None))
    expenditure = getattr(row, "latest_expenditure", None)
    payload = {
        "id": row.pk,
        "sl_no": sl_no,
        "district": district.name_en if district else "",
        "constituency": row.constituency.name_en if row.constituency else "",
        "subdivision": row.subdivision.name_en if row.subdivision else "",
        "block": row.block.name_en if row.block else "",
        "panchayat": row.panchayat.name_en if row.panchayat else "",
        "ward_no": row.ward_no or "",
        "location": row.location_text or "",
        "gps_location": row.gps_location or "",
        "latitude": row.latitude or "",
        "longitude": row.longitude or "",
        "fund": (
            FUND_LABELS.get(scheme.code, scheme.name_en or scheme.code)
            if scheme
            else ""
        ),
        "project_group_name": row.project_group_name or "",
        "project_name": row.project_name,
        "description": row.description or "",
        "project_letter_num": row.project_letter_num or "",
        "project_letter_date": _iso_date(row.project_letter_date),
        "facility_type": row.facility_type.name_en if row.facility_type else "",
        "major_project_class": row.major_project_class or "",
        "aa_amount": _amount(getattr(row, "aa_amount", None)),
        "aa_amount_comments": getattr(row, "lc_aa_amount_comments", None) or "",
        "revised_aa_amount": _amount(getattr(row, "revised_aa_amount", None)),
        "aa_amount_revision_date": _iso_date(
            getattr(row, "lc_aa_amount_revision_date", None)
        ),
        "revised_aa_comments": getattr(row, "lc_revised_aa_comments", None) or "",
        "nit_publish_date": _iso_date(getattr(row, "nit_publish_date", None)),
        "nit_publish_comment": getattr(row, "lc_nit_publish_comment", None) or "",
        "tec_completed": _iso_date(getattr(row, "tec_completed", None)),
        "tec_completed_comment": getattr(row, "lc_tec_completed_comment", None) or "",
        "financial_complete": _iso_date(getattr(row, "financial_complete", None)),
        "financial_complete_comment": getattr(row, "lc_financial_complete_comment", None)
        or "",
        "loa_issued": loa_note or loa_date,
        "loa_issued_file": loa_name,
        "loa_issued_file_url": loa_url,
        "loa_issued_note": loa_note,
        "agency": getattr(row, "agency_name", None) or "",
        "agency_notes": getattr(row, "agency_notes", None) or "",
        "agreement_amount": _amount(getattr(row, "agreement_amount", None)),
        "agreement_amount_comments": getattr(row, "agreement_amount_comments", None)
        or "",
        "revised_amount": _amount(getattr(row, "revised_amount", None)),
        "agreement_date": _iso_date(getattr(row, "agreement_date", None)),
        "work_order_date": _iso_date(getattr(row, "work_order_date", None)),
        "start_date": _iso_date(getattr(row, "start_date", None)),
        "duration_tentative": (
            ""
            if getattr(row, "duration_months", None) is None
            else str(row.duration_months)
        ),
        "duration_actual": "",
        "completion_date": _iso_date(getattr(row, "completion_date", None)),
        "actual_completion_date": _iso_date(
            getattr(row, "actual_completion_date", None)
        ),
        "physical_pct": _fmt_pct(getattr(row, "latest_physical", None)),
        "financial_pct": _fmt_pct(getattr(row, "latest_financial", None)),
        "previous_physical_pct": _fmt_pct(getattr(row, "previous_physical", None)),
        "previous_financial_pct": _fmt_pct(getattr(row, "previous_financial", None)),
        "difference_physical_pct": _pct_diff(
            getattr(row, "latest_physical", None),
            getattr(row, "previous_physical", None),
        ),
        "difference_financial_pct": _pct_diff(
            getattr(row, "latest_financial", None),
            getattr(row, "previous_financial", None),
        ),
        "current_status": getattr(row, "latest_physical_remarks", None)
        or getattr(row, "latest_work", None)
        or "",
        "remarks": getattr(row, "latest_physical_update", None) or "",
        "expected_completion": _iso_date(getattr(row, "expected_completion", None)),
        "land_issue_details": getattr(row, "land_issue_details", None) or "",
        "bill_amount_hq": _amount(getattr(row, "bill_amount_hq", None)),
        "bill_submitted_date": _iso_date(getattr(row, "bill_submitted_date", None)),
        "expenditure": _amount(expenditure),
        "fund_requirement": _amount(getattr(row, "fund_requirement", None)),
        "region": district.region if district else "",
        "scheme": scheme.code if scheme else "",
        "status": row.status,
        "status_label": _status_label(row.status),
        "as_on_date": _iso_date(getattr(row, "latest_physical_on", None)),
        "created_date": _fmt_dt(row.created_date),
        "updated_date": _fmt_dt(row.updated_date),
    }
    for key in FUND_REQUIREMENT_MONTHS:
        payload[key] = _amount(getattr(row, key, None))
    return payload


def _search_master(qs, request):
    from .views import _status_label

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
        | Q(district__name_en__icontains=q)
        | Q(constituency__name_en__icontains=q)
        | Q(subdivision__name_en__icontains=q)
        | Q(block__name_en__icontains=q)
        | Q(panchayat__name_en__icontains=q)
        | Q(ward_no__icontains=q)
        | Q(scheme__name_en__icontains=q)
        | Q(scheme__code__icontains=q)
        | Q(status__icontains=q)
    )
    try:
        parsed = parse_date_value(q)
        if parsed:
            combined |= Q(project_letter_date=parsed)
    except (TypeError, ValueError):
        pass
    if q.isdigit() and len(q) == 4:
        combined |= Q(project_letter_date__year=int(q))
    status_codes = [
        code
        for code in ProjectStatus.values
        if q.lower() in _status_label(code).lower()
    ]
    if status_codes:
        combined |= Q(status__in=status_codes)
    return qs.filter(combined)


def master_base_qs():
    return Project.objects.select_related(
        "district",
        "subdivision",
        "block",
        "panchayat",
        "scheme",
        "facility_type",
        "constituency",
    )


def master_report_qs(
    request=None, as_on_date=None, rollups_only=False, extra_filter=None
):
    from .abstract import status_rank_annotation

    qs = master_base_qs()
    if request is not None:
        qs = apply_project_scope(qs, request)
    if rollups_only:
        qs = qs.filter(count_in_rollups=True)
    if extra_filter is not None:
        qs = qs.filter(extra_filter)
    return (
        _annotate_latest_subset(qs, as_on_date=as_on_date)
        .annotate(_status_display_rank=status_rank_annotation("status"))
        .order_by("_status_display_rank", "district__name_en", "pk")
    )


def serialize_master_row(project_id, request=None):
    row = _annotate_latest_subset(master_base_qs().filter(pk=project_id)).first()
    if not row:
        return None
    return _serialize_master(row, sl_no=1, request=request)


def _sort_master(qs, request):
    from .abstract import STATUS_PRIORITY_SORT_KEY, status_rank_annotation

    field = SORT_FIELDS.get(request.GET.get("sort") or "")
    direction = (request.GET.get("dir") or "asc").lower()
    sort_key = (request.GET.get("sort") or "").strip()
    if not field or sort_key == STATUS_PRIORITY_SORT_KEY:
        return qs.annotate(_status_display_rank=status_rank_annotation("status")).order_by(
            "_status_display_rank", "district__name_en", "pk"
        )
    prefix = "-" if direction == "desc" else ""
    return qs.order_by(f"{prefix}{field}", "pk")


@csrf_exempt
@require_GET
def project_master_list(request):
    from .views import _apply_district_filter

    qs = apply_project_scope(master_base_qs(), request)
    project_id = (request.GET.get("id") or "").strip()
    if project_id:
        try:
            qs = qs.filter(pk=int(project_id))
        except (TypeError, ValueError):
            qs = qs.none()
    chip_qs = qs
    district = (request.GET.get("district") or "").strip()
    if district:
        qs = _apply_district_filter(qs, district)
    qs = _search_master(qs, request)
    filters = _parse_filters(request)

    facet = (request.GET.get("facet") or "").strip()
    if facet:
        if facet not in FILTER_KEYS:
            return JsonResponse({"error": "Unknown filter column."}, status=400)
        # Excel-style: options respect every other column filter, not this one.
        others = {key: values for key, values in filters.items() if key != facet}
        scan = _annotate_latest_subset(
            qs, only=_needed_annotations([*others, facet])
        )
        values = set()
        for row in scan:
            data = _serialize_master(row, request=request)
            if _matches(data, others):
                values.add(str(data.get(facet, "")))
        return JsonResponse({"facet": facet, "values": sorted(values, key=str.lower)})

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
    if filters:
        # Match on serialized values (same as before), but only annotate the
        # columns the filters/sort need; full rows are built for one page only.
        needed = _needed_annotations([*filters, request.GET.get("sort") or ""])
        scan = _sort_master(_annotate_latest_subset(qs, only=needed), request)
        matched = []
        for index, row in enumerate(scan):
            if _matches(_serialize_master(row, request=request), filters):
                matched.append((index + 1, row.pk))
        total = len(matched)
        page_ids = matched[offset : offset + limit]
        by_id = {
            row.pk: row
            for row in _annotate_latest_subset(
                qs.filter(pk__in=[pk for _, pk in page_ids])
            )
        }
        page = [
            _serialize_master(by_id[pk], sl_no=sl_no, request=request)
            for sl_no, pk in page_ids
            if pk in by_id
        ]
    else:
        total = qs.count()
        page_rows = _sort_master(_annotate_latest_subset(qs), request)[
            offset : offset + limit
        ]
        page = [
            _serialize_master(row, sl_no=offset + index + 1, request=request)
            for index, row in enumerate(page_rows)
        ]
    districts = [
        {"name": row["district__name_en"] or "Unassigned", "count": row["count"]}
        for row in chip_qs.values("district__name_en")
        .annotate(count=Count("pk"))
        .order_by("district__name_en")
    ]
    return JsonResponse(
        {
            "count": total,
            "limit": limit,
            "offset": offset,
            "districts": districts,
            "projects": page,
        }
    )
