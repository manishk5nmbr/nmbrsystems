"""Scheme Wise Dashboard: status, progress and monthly trend for one scheme.

Every number is read from the master grid queryset (``master_base_qs``) with the
user's district scope applied, so it matches the Projects register and the Dashboard.
"""

import logging
from datetime import date
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Count, Sum
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET

from authentication.access import apply_district_scope, apply_project_scope

from .master_grid import (
    CR_TO_RUPEES,
    _annotate_latest_subset,
    _latest,
    master_base_qs,
)
from .models import District, ProjectStatus, Scheme, SchemeStatusSnapshot
from .schema_models import FinancialProgress, PhysicalProgress

logger = logging.getLogger(__name__)

#: (key, label, statuses). Same eight statuses as the Dashboard; blank counts as Others.
STATUS_BUCKETS = (
    ("completed", "Completed", (ProjectStatus.COMPLETED,)),
    ("dropped", "Dropped", (ProjectStatus.DROPPED,)),
    ("in_progress", "In-Progress", (ProjectStatus.IN_PROGRESS,)),
    ("tender", "In-Tender", (ProjectStatus.IN_TENDER,)),
    ("loa", "LoA/Agreement", (ProjectStatus.LOA_ISSUED,)),
    ("others", "Others", (ProjectStatus.OTHERS,)),
    ("not_started", "Work Not Started", (ProjectStatus.NOT_STARTED,)),
    ("land_issue", "Land Issue", (ProjectStatus.LAND_ISSUE,)),
)
BUCKET_KEYS = tuple(key for key, _label, _statuses in STATUS_BUCKETS)
_BUCKET_BY_STATUS = {
    status: key for key, _label, statuses in STATUS_BUCKETS for status in statuses
}
_STATUSES_BY_BUCKET = {key: statuses for key, _label, statuses in STATUS_BUCKETS}
_BUCKET_LABELS = {key: label for key, label, _statuses in STATUS_BUCKETS}
_NAMED_STATUSES = tuple(
    status for status, key in _BUCKET_BY_STATUS.items() if key != "others"
)

#: (key, label, test). Physical % is 0-100 (DB check constraint).
PROGRESS_BUCKETS = (
    ("p0", "0%", lambda pct: pct == 0),
    ("p1_25", "1–25%", lambda pct: 0 < pct <= 25),
    ("p26_50", "26–50%", lambda pct: 25 < pct <= 50),
    ("p51_75", "51–75%", lambda pct: 50 < pct <= 75),
    ("p76_99", "76–99%", lambda pct: 75 < pct < 100),
    ("p100", "100%", lambda pct: pct >= 100),
)

#: The same bands as database lookups, for opening a bar in the Projects register.
PHYSICAL_BAND_LOOKUPS = {
    "p0": {"dash_physical": 0},
    "p1_25": {"dash_physical__gt": 0, "dash_physical__lte": 25},
    "p26_50": {"dash_physical__gt": 25, "dash_physical__lte": 50},
    "p51_75": {"dash_physical__gt": 50, "dash_physical__lte": 75},
    "p76_99": {"dash_physical__gt": 75, "dash_physical__lt": 100},
    "p100": {"dash_physical__gte": 100},
}

_BAND_LABELS = {key: label for key, label, _test in PROGRESS_BUCKETS}
_REPORTED_LABELS = {
    "physical": "Physical progress reported",
    "financial": "Financial progress reported",
    "no_physical": "No physical progress report",
}

TREND_MONTHS = 12


def status_bucket(status) -> str:
    return _BUCKET_BY_STATUS.get(status or "", "others")


def _month_start(day: date) -> date:
    return day.replace(day=1)


def _months_back(month: date, count: int) -> date:
    index = month.year * 12 + month.month - 1 - count
    return date(index // 12, index % 12 + 1, 1)


def _scheme_label(scheme) -> str:
    from .views import FUND_LABELS

    return FUND_LABELS.get(scheme.code, scheme.name_en or scheme.code)


def _pct(value) -> float | None:
    if value is None:
        return None
    return float(round(Decimal(value), 1))


def capture_status_snapshot(month: date | None = None) -> int:
    """Save status counts per scheme and district for ``month`` (default: this month).

    Re-running replaces that month's rows. Returns the number of rows written.
    """
    month = _month_start(month or timezone.localdate())
    totals = {}
    rows = (
        master_base_qs()
        .values("scheme_id", "district_id", "status")
        .annotate(n=Count("pk"))
        .order_by()
    )
    for row in rows:
        counts = totals.setdefault(
            (row["scheme_id"], row["district_id"]), dict.fromkeys(BUCKET_KEYS, 0)
        )
        counts[status_bucket(row["status"])] += row["n"]
    snapshots = [
        SchemeStatusSnapshot(
            month=month, scheme_id=scheme_id, district_id=district_id, **counts
        )
        for (scheme_id, district_id), counts in totals.items()
    ]
    try:
        with transaction.atomic():
            SchemeStatusSnapshot.objects.filter(month=month).delete()
            SchemeStatusSnapshot.objects.bulk_create(snapshots)
    except IntegrityError:
        # Another request saved this month at the same moment; its rows are just as current.
        return 0
    return len(snapshots)


def refresh_status_snapshot() -> None:
    """Capture this month's snapshot after an import. Never raises."""
    try:
        capture_status_snapshot()
    except Exception:
        logger.exception("Could not save the scheme status snapshot")


def _status_counts(projects) -> dict:
    counts = dict.fromkeys(BUCKET_KEYS, 0)
    for row in projects.values("status").annotate(n=Count("pk")).order_by():
        counts[status_bucket(row["status"])] += row["n"]
    return counts


def _progress(projects) -> dict:
    rows = projects.annotate(
        latest_physical=_latest(
            PhysicalProgress, "physical_pct", "-report_date", "-id"
        ),
        latest_financial=_latest(
            FinancialProgress, "financial_pct", "-report_date", "-id"
        ),
    ).values_list("latest_physical", "latest_financial")
    physical = []
    financial = []
    for phys, fin in rows:
        if phys is not None:
            physical.append(Decimal(phys))
        if fin is not None:
            financial.append(Decimal(fin))
    distribution = [
        {"key": key, "label": label, "count": sum(1 for pct in physical if test(pct))}
        for key, label, test in PROGRESS_BUCKETS
    ]
    return {
        "physical_avg": _pct(sum(physical) / len(physical)) if physical else None,
        "financial_avg": _pct(sum(financial) / len(financial)) if financial else None,
        "physical_reported": len(physical),
        "financial_reported": len(financial),
        "distribution": distribution,
    }


def dashboard_summary(projects) -> dict:
    """Totals of a list opened from the dashboard, for the cards on the Projects register."""
    amounts = _annotate_latest_subset(projects, only={"aa_amount"}).values_list(
        "aa_amount", flat=True
    )
    total = sum(
        (Decimal(amount) for amount in amounts if amount is not None), Decimal(0)
    )
    progress = _progress(projects)
    return {
        "aa_amount_cr": float(round(total / CR_TO_RUPEES, 2)),
        "physical_avg": progress["physical_avg"],
        "financial_avg": progress["financial_avg"],
    }


def _trend(request, scheme_id, district_id, live_counts) -> list[dict]:
    """``scheme_id=None`` sums every scheme, including projects without one."""
    this_month = _month_start(timezone.localdate())
    snapshots = apply_project_scope(
        SchemeStatusSnapshot.objects.filter(
            month__gte=_months_back(this_month, TREND_MONTHS - 1),
            month__lt=this_month,
        ),
        request,
    )
    if scheme_id:
        snapshots = snapshots.filter(scheme_id=scheme_id)
    if district_id:
        snapshots = snapshots.filter(district_id=district_id)
    points = [
        {"month": row.pop("month").isoformat(), "counts": row}
        for row in snapshots.values("month")
        .annotate(**{key: Sum(key) for key in BUCKET_KEYS})
        .order_by("month")
    ]
    # The running month is always live, so it matches the cards above.
    points.append({"month": this_month.isoformat(), "counts": live_counts})
    return points


def _parse_id(value) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def apply_dashboard_filters(projects, request):
    """Narrow ``projects`` to what a dashboard click counted. Unknown values are ignored."""
    scheme_id = _parse_id(request.GET.get("scheme_id"))
    if scheme_id:
        projects = projects.filter(scheme_id=scheme_id)

    status_key = request.GET.get("status_key")
    if status_key == "others":
        # Others also holds blank, retired and unknown statuses, as in status_bucket().
        projects = projects.exclude(status__in=_NAMED_STATUSES)
    elif status_key in _STATUSES_BY_BUCKET:
        projects = projects.filter(status__in=_STATUSES_BY_BUCKET[status_key])

    band = PHYSICAL_BAND_LOOKUPS.get(request.GET.get("physical_band"))
    reported = request.GET.get("reported")
    if band or reported in ("physical", "no_physical"):
        # Own alias: the register annotates latest_physical on this queryset later.
        projects = projects.alias(
            dash_physical=_latest(
                PhysicalProgress, "physical_pct", "-report_date", "-id"
            )
        )
    if band:
        projects = projects.filter(**band)
    if reported == "physical":
        projects = projects.filter(dash_physical__isnull=False)
    elif reported == "no_physical":
        projects = projects.filter(dash_physical__isnull=True)
    elif reported == "financial":
        projects = projects.alias(
            dash_financial=_latest(
                FinancialProgress, "financial_pct", "-report_date", "-id"
            )
        ).filter(dash_financial__isnull=False)

    # Amount Bracket Dashboard clicks (imported here: that module imports this one).
    from .amount_brackets import apply_amount_filters

    return apply_amount_filters(projects, request)


def dashboard_filter_labels(request) -> list[dict]:
    """The dashboard filters in use, by name, for the Projects register to show."""
    labels = []
    scheme = Scheme.objects.filter(pk=_parse_id(request.GET.get("scheme_id"))).first()
    if scheme:
        labels.append({"param": "scheme_id", "label": _scheme_label(scheme)})
    status = _BUCKET_LABELS.get(request.GET.get("status_key"))
    if status:
        labels.append({"param": "status_key", "label": status})
    band = _BAND_LABELS.get(request.GET.get("physical_band"))
    if band:
        labels.append({"param": "physical_band", "label": f"Physical progress {band}"})
    reported = _REPORTED_LABELS.get(request.GET.get("reported"))
    if reported:
        labels.append({"param": "reported", "label": reported})

    from .amount_brackets import amount_filter_labels

    return [*labels, *amount_filter_labels(request)]


@csrf_exempt
@require_GET
def scheme_dashboard(request):
    # Read-only: the running month comes live from the register, past months from snapshots.
    scoped = apply_project_scope(master_base_qs(), request)
    scheme_rows = (
        scoped.filter(scheme__isnull=False)
        .values("scheme_id")
        .annotate(count=Count("pk"))
        .order_by()
    )
    scheme_counts = {row["scheme_id"]: row["count"] for row in scheme_rows}
    schemes = [
        {
            "id": scheme.id,
            "code": scheme.code,
            "label": _scheme_label(scheme),
            "count": scheme_counts.get(scheme.id, 0),
        }
        for scheme in Scheme.objects.filter(pk__in=scheme_counts)
    ]
    schemes.sort(key=lambda item: (-item["count"], item["label"].casefold()))
    districts = [
        {"id": district.id, "name": district.name_en}
        for district in apply_district_scope(District.objects.all(), request).order_by(
            "name_en"
        )
    ]

    # No scheme (or "all") means every project in scope, including those without a scheme,
    # so the total matches the Dashboard's Projects count.
    scheme_id = _parse_id(request.GET.get("scheme"))
    if scheme_id not in scheme_counts:
        scheme_id = None
    district_id = _parse_id(request.GET.get("district"))

    projects = scoped
    scheme = None
    if scheme_id:
        scheme = Scheme.objects.get(pk=scheme_id)
        projects = projects.filter(scheme_id=scheme_id)
    if district_id:
        projects = projects.filter(district_id=district_id)
    counts = _status_counts(projects)
    return JsonResponse(
        {
            "schemes": schemes,
            "districts": districts,
            "scheme": (
                {"id": scheme.id, "code": scheme.code, "label": _scheme_label(scheme)}
                if scheme
                else None
            ),
            "district": district_id,
            "total": sum(counts.values()),
            "status": [
                {"key": key, "label": label, "count": counts[key]}
                for key, label, _statuses in STATUS_BUCKETS
            ],
            "progress": _progress(projects),
            "trend": _trend(request, scheme_id, district_id, counts),
        }
    )
