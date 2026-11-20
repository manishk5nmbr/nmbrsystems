"""Project extension analytics, built from the Extension of Time stage rows.

Read-only. Projects come from the master grid queryset with the user's district
scope applied, so the numbers match the Projects register. The original period
comes from the project's latest agreement (start date to completion date).
"""

# TODO(extension-analytics): This feature is still under development. The API in this
# module is deployed, but the Angular page that uses it is hidden (its menu item and
# route are commented out in navigation.config.ts and reports.routes.ts). Enable the
# UI after the planned enhancements are done.

import re
from datetime import date

from authentication.access import apply_district_scope, apply_project_scope, has_module
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET

from .master_grid import master_base_qs
from .models import District, ProjectStatus
from .schema_models import ExtensionOfTime, ProjectAgreement

#: (key, label, min days, max days). The last band has no upper limit.
LENGTH_BANDS = (
    ("d1_30", "1–30 days", 1, 30),
    ("d31_90", "31–90 days", 31, 90),
    ("d91_180", "91–180 days", 91, 180),
    ("d181_plus", "Over 180 days", 181, None),
)
NO_DAYS_KEY = "no_days"
NO_DAYS_LABEL = "Days not recorded"

#: (key, label, keywords). First match wins, so order from specific to general.
#: Keywords match at the start of a word, case-insensitive.
REASON_RULES = (
    ("covid", "COVID-19 / lockdown", ("covid", "corona", "lockdown", "pandemic")),
    (
        "legal",
        "Court case / dispute",
        ("court", "litigation", "stay order", "dispute", "arbitration", "legal"),
    ),
    (
        "land",
        "Land / site not available",
        (
            "land",
            "site",
            "possession",
            "encroach",
            "hand over",
            "handover",
            "handing over",
            "tree",
            "shifting",
            "obstruction",
        ),
    ),
    (
        "weather",
        "Weather / monsoon",
        ("rain", "monsoon", "flood", "weather", "winter", "snow", "cold"),
    ),
    (
        "design",
        "Design / scope change",
        (
            "drawing",
            "design",
            "estimate",
            "revis",
            "boq",
            "scope",
            "additional",
            "extra",
            "variation",
            "change",
            "modification",
        ),
    ),
    (
        "payment",
        "Payment / funds",
        ("payment", "fund", "bill", "budget", "release", "money", "finance"),
    ),
    (
        "approvals",
        "Approvals / utilities",
        (
            "approval",
            "permission",
            "noc",
            "clearance",
            "sanction",
            "electric",
            "power",
            "water connection",
            "utility",
        ),
    ),
    (
        "contractor",
        "Contractor / agency delay",
        (
            "contractor",
            "agency",
            "labour",
            "labor",
            "manpower",
            "material",
            "shortage",
            "slow",
            "mobili",
            "delay",
            "slippage",
        ),
    ),
)
OTHER_KEY, OTHER_LABEL = "other", "Other reasons"
NOT_STATED_KEY, NOT_STATED_LABEL = "not_stated", "Reason not stated"
_COMPILED_RULES = tuple(
    (
        key,
        label,
        re.compile(r"\b(?:" + "|".join(re.escape(w) for w in words) + ")", re.I),
    )
    for key, label, words in REASON_RULES
)
_REASON_LABELS = {
    **{key: label for key, label, _words in REASON_RULES},
    OTHER_KEY: OTHER_LABEL,
    NOT_STATED_KEY: NOT_STATED_LABEL,
}

REPEAT_BANDS = (("r2", "2 extensions", 2, 2), ("r3", "3 extensions", 3, 3))
REPEAT_LAST = ("r4_plus", "4 or more extensions", 4)

TIMELINE_LIMIT = 10
PROJECT_LIMIT = 200
DAYS_PER_MONTH = 30.4375
CLOSED_STATUSES = (ProjectStatus.COMPLETED, ProjectStatus.DROPPED)


def categorize_reason(text) -> str:
    """Group a free-text reason into one category key."""
    text = (text or "").strip()
    if not text:
        return NOT_STATED_KEY
    for key, _label, pattern in _COMPILED_RULES:
        if pattern.search(text):
            return key
    return OTHER_KEY


def length_band(days: int) -> str:
    if days <= 0:
        return NO_DAYS_KEY
    for key, _label, low, high in LENGTH_BANDS:
        if days >= low and (high is None or days <= high):
            return key
    return NO_DAYS_KEY


def _parse_id(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _granted(row) -> bool:
    """An explicit "No" is not an extension; blank counts when days or a date exist."""
    answer = (row.extension_granted or "").strip().lower()
    if answer == "no":
        return False
    if answer:
        return True
    return bool(row.extension_days or row.expected_completion_date)


def _original_period(agreements):
    """(start, end, days) from the latest agreement that has an end date, else Nones."""
    for agreement in agreements:
        start, end = agreement.start_date, agreement.completion_date
        if start and end and end >= start:
            return start, end, (end - start).days
        if end and agreement.duration_months:
            return start, end, round(agreement.duration_months * DAYS_PER_MONTH)
        if start and agreement.duration_months:
            days = round(agreement.duration_months * DAYS_PER_MONTH)
            return start, None, days
    return None, None, None


def _iso(value):
    return value.isoformat() if value else None


def build_analytics(projects, today=None) -> dict:
    """Numbers for the page. ``projects`` is an already-scoped Project queryset."""
    today = today or timezone.localdate()
    by_project = {}
    for row in (
        ExtensionOfTime.objects.filter(project__in=projects)
        .order_by("expected_completion_date", "id")
        .iterator()
    ):
        if not _granted(row):
            continue
        by_project.setdefault(row.project_id, []).append(row)

    project_rows = {
        project.pk: project
        for project in projects.filter(pk__in=by_project).select_related(
            "district", "scheme"
        )
    }
    agreements = {}
    for agreement in ProjectAgreement.objects.filter(
        project_id__in=by_project
    ).order_by("-agreement_date", "-id"):
        agreements.setdefault(agreement.project_id, []).append(agreement)

    band_counts = {key: 0 for key, *_rest in LENGTH_BANDS}
    band_counts[NO_DAYS_KEY] = 0
    reason_counts = {key: 0 for key, *_rest in REASON_RULES}
    reason_counts[OTHER_KEY] = 0
    reason_counts[NOT_STATED_KEY] = 0
    repeat_counts = {key: 0 for key, *_rest in REPEAT_BANDS}
    repeat_counts[REPEAT_LAST[0]] = 0
    items = []
    total_days = 0
    total_rows = 0

    for project_id, rows in by_project.items():
        project = project_rows.get(project_id)
        if project is None:
            continue
        days = sum(r.extension_days or 0 for r in rows)
        dates = [r.expected_completion_date for r in rows if r.expected_completion_date]
        latest = max(dates) if dates else None
        count = len(rows)
        total_days += days
        total_rows += count
        band_counts[length_band(days)] += 1
        reasons = []
        for row in rows:
            key = categorize_reason(row.reason)
            reason_counts[key] += 1
            if key not in reasons:
                reasons.append(key)
        if count >= REPEAT_LAST[2]:
            repeat_counts[REPEAT_LAST[0]] += 1
        else:
            for key, _label, low, high in REPEAT_BANDS:
                if low <= count <= high:
                    repeat_counts[key] += 1
        start, original_end, original_days = _original_period(
            agreements.get(project_id, [])
        )
        past_due = bool(
            latest and latest < today and project.status not in CLOSED_STATUSES
        )
        items.append(
            {
                "project_id": project_id,
                "project_code": project.project_code or "",
                "project_name": project.project_name,
                "district": project.district.name_en if project.district else "",
                "scheme": project.scheme.name_en if project.scheme else "",
                "status": project.status,
                "extensions": count,
                "extension_days": days,
                "band": length_band(days),
                "reasons": [_REASON_LABELS[key] for key in reasons],
                "original_start": _iso(start),
                "original_end": _iso(original_end),
                "original_days": original_days,
                "latest_expected_completion": _iso(latest),
                "past_due": past_due,
                "days_overdue": (today - latest).days if past_due else 0,
                "repeat": count >= 2,
            }
        )

    items.sort(key=lambda r: (-r["extension_days"], -r["extensions"], r["project_name"]))
    timeline = [
        {
            "project_id": r["project_id"],
            "project_name": r["project_name"],
            "district": r["district"],
            "original_days": r["original_days"],
            "extension_days": r["extension_days"],
            "extensions": r["extensions"],
        }
        for r in items
        if r["extension_days"] > 0
    ][:TIMELINE_LIMIT]
    past_due = sorted(
        (r for r in items if r["past_due"]), key=lambda r: -r["days_overdue"]
    )
    repeats = sorted(
        (r for r in items if r["repeat"]),
        key=lambda r: (-r["extensions"], -r["extension_days"]),
    )
    return {
        "as_on": today.isoformat(),
        "cards": {
            "projects_extended": len(items),
            "extensions": total_rows,
            "total_days": total_days,
            "average_days": round(total_days / len(items)) if items else 0,
            "repeat_projects": len(repeats),
            "past_due_projects": len(past_due),
        },
        "lengths": [
            {"key": key, "label": label, "count": band_counts[key]}
            for key, label, _low, _high in LENGTH_BANDS
        ]
        + [{"key": NO_DAYS_KEY, "label": NO_DAYS_LABEL, "count": band_counts[NO_DAYS_KEY]}],
        "reasons": sorted(
            (
                {"key": key, "label": _REASON_LABELS[key], "count": count}
                for key, count in reason_counts.items()
                if count
            ),
            key=lambda r: (r["key"] in (OTHER_KEY, NOT_STATED_KEY), -r["count"]),
        ),
        "repeat": [
            {"key": key, "label": label, "count": repeat_counts[key]}
            for key, label, _low, _high in REPEAT_BANDS
        ]
        + [
            {
                "key": REPEAT_LAST[0],
                "label": REPEAT_LAST[1],
                "count": repeat_counts[REPEAT_LAST[0]],
            }
        ],
        "repeat_projects": repeats[:PROJECT_LIMIT],
        "past_due": past_due[:PROJECT_LIMIT],
        "timeline": timeline,
        "projects": items[:PROJECT_LIMIT],
    }


@csrf_exempt
@require_GET
def extension_analytics(request):
    if not has_module(request.user, "dashboard"):
        return JsonResponse({"error": "Access denied"}, status=403)
    scoped = apply_project_scope(master_base_qs(), request)
    district_id = _parse_id(request.GET.get("district"))
    if district_id:
        scoped = scoped.filter(district_id=district_id)
    districts = [
        {"id": d.id, "name": d.name_en}
        for d in apply_district_scope(District.objects.all(), request).order_by(
            "name_en"
        )
    ]
    data = build_analytics(scoped)
    data["districts"] = districts
    data["district"] = district_id
    return JsonResponse(data)
