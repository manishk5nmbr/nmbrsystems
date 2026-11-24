"""Report download tracking and the Configuration -> Report Downloads statistics.

Writing: wrap an export view with ``@track_download(resolver)``. After the view
returns a successful Excel / PPT attachment, one ``ReportDownload`` row is saved.
Logging can never break a download: every failure is swallowed and logged.

Reading: ``report_download_stats`` (JSON for the page) and
``report_download_export`` (Excel copy of the same numbers). Super Users only.
"""

import logging
from datetime import date, datetime, timedelta
from functools import wraps
from io import BytesIO

from authentication.models import User as AuthUser
from core_app.view_helpers import parse_date_value, parse_int, parse_request_body
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Max, Q
from django.db.models.functions import TruncMonth, TruncWeek
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET
from openpyxl import Workbook

from .models import InteractivePreset, PresentationPreset, ReportDownload, ReportRun

logger = logging.getLogger(__name__)

XLSX_TYPE = "spreadsheetml"
PPTX_TYPE = "presentationml"
SCOPE_GLOBAL = "global"
SCOPE_PERSONAL = "personal"
SCOPE_ALL = "all"
DEFAULT_RANGE_DAYS = 90
RECENT_PAGE_SIZE = 25
RECENT_MAX_PAGE_SIZE = 100
FILTERS_TEXT_LIMIT = 500
EXPORT_LOG_LIMIT = 20000


# --------------------------------------------------------------------------
# Writing: decorator + resolvers
# --------------------------------------------------------------------------


def _report_label(code):
    """Same label everywhere: 'R1 – Major projects'."""
    from .views import REPORTS

    code = (code or "").upper()
    item = next((r for r in REPORTS if r["code"] == code), None)
    if item and item.get("name"):
        return f"{code} – {item['name']}"
    return code or "Report"


def _humanize(key):
    text = str(key or "").replace("_", " ").strip()
    return text[:1].upper() + text[1:]


def _rule_text(rule):
    if not isinstance(rule, dict):
        return ""
    conditions = (
        rule.get("conditions") if isinstance(rule.get("conditions"), list) else [rule]
    )
    pieces = []
    for item in conditions:
        if not isinstance(item, dict):
            continue
        op = str(item.get("op") or "").replace("_", " ")
        value = str(item.get("value") or "")
        if item.get("value_to"):
            value = f"{value} to {item['value_to']}"
        pieces.append(f"{op} {value}".strip())
    return f" {str(rule.get('join') or 'and')} ".join(
        piece for piece in pieces if piece
    )


def describe_filters(payload, query=None):
    """Short readable summary of the filters a download was made with."""
    parts = []
    data = payload if isinstance(payload, dict) else {}
    sheet = str(data.get("sheet") or "").strip()
    if sheet:
        parts.append(f"Sheet: {sheet}")
    setup = data.get("setup_filters")
    if isinstance(setup, dict):
        for field, values in (setup.get("text") or {}).items():
            if isinstance(values, list) and values:
                parts.append(
                    f"{_humanize(field)}: {', '.join(str(v) for v in values[:5])}"
                )
        for group in ("number", "date", "text_match"):
            for field, rule in (setup.get(group) or {}).items():
                text = _rule_text(rule)
                if text:
                    parts.append(f"{_humanize(field)} {text}")
        keyword = setup.get("keyword")
        if isinstance(keyword, dict) and str(keyword.get("value") or "").strip():
            parts.append(f'Keyword: "{str(keyword["value"]).strip()}"')
    column_filters = data.get("filters")
    if isinstance(column_filters, dict):
        for field, value in column_filters.items():
            if str(value or "").strip():
                parts.append(f"{_humanize(field)}: {value}")
    if query is not None:
        for field in ("district", "scheme"):
            value = (query.get(field) or "").strip()
            if value:
                parts.append(f"{_humanize(field)}: {value}")
    return (" · ".join(parts) or "No filters")[:FILTERS_TEXT_LIMIT]


def _stored_filters(payload, query=None):
    """The raw filters worth keeping. Never the presentation settings (logo bytes)."""
    data = payload if isinstance(payload, dict) else {}
    kept = {
        key: data.get(key)
        for key in ("sheet", "as_on_date", "setup_filters", "filters", "sheet_by")
        if data.get(key) not in (None, "", {}, [])
    }
    if query is not None:
        for field in ("district", "scheme", "layout", "file"):
            if (query.get(field) or "").strip():
                kept[field] = query.get(field).strip()
    return kept


def resolve_interactive(request, payload, kwargs):
    from .interactive import _sheet_by_label

    preset = None
    preset_id = parse_int_safe(payload.get("preset_id"))
    if preset_id:
        preset = InteractivePreset.objects.filter(pk=preset_id).first()
    if preset:
        return {
            "key": f"ipreset:{preset.id}",
            "name": preset.title,
            "is_global": bool(preset.is_global),
        }
    sheet_by = str(payload.get("sheet_by") or "")
    # An unsaved view is a personal working copy.
    return {
        "key": f"interactive:{sheet_by or 'none'}",
        "name": f"Interactive Excel – {_sheet_by_label(sheet_by)}",
        "is_global": False,
    }


def resolve_presentation(request, payload, kwargs):
    from .presentations import DESIGN_TEMPLATES, TEMPLATES

    template = str(payload.get("template") or "")
    preset = None
    preset_id = parse_int_safe(payload.get("preset_id"))
    if preset_id:
        preset = PresentationPreset.objects.filter(pk=preset_id).first()
    is_global = bool(preset.is_global) if preset else False
    if payload.get("export_mode") == "blocks":
        return {
            "key": "ppt:blocks",
            "name": "Block-wise presentation",
            "is_global": is_global,
        }
    if preset:
        return {
            "key": f"ppreset:{preset.id}",
            "name": preset.title,
            "is_global": is_global,
        }
    named = next(
        (
            item
            for item in [*TEMPLATES, *DESIGN_TEMPLATES]
            if item.get("key") == template
        ),
        None,
    )
    name = (
        (named or {}).get("name") or str(payload.get("title") or "").strip() or template
    )
    # No saved report behind it: an unsaved PPT view is a personal working copy.
    return {
        "key": f"ppt:{template or 'custom'}",
        "name": name or "Presentation",
        "is_global": False,
    }


def resolve_preview_report(request, payload, kwargs):
    code = str(kwargs.get("code") or "").upper()
    if code in {"ABSTRACT", "R14"}:
        code = "ABS"
    return {"key": f"report:{code}", "name": _report_label(code), "is_global": True}


def resolve_run(request, payload, kwargs):
    run = ReportRun.objects.filter(pk=kwargs.get("run_id")).first()
    code = (run.code if run else "").upper()
    if not code:
        return None
    return {"key": f"report:{code}", "name": _report_label(code), "is_global": True}


def resolve_register(request, payload, kwargs):
    return {
        "key": "register:project-master",
        "name": "Scheme Wise Project Report",
        "is_global": True,
    }


def resolve_ingest_export(request, payload, kwargs):
    if request.GET.get("layout") == "district":
        return {
            "key": "ingest:district",
            "name": "Full data – district-wise",
            "is_global": True,
        }
    return {"key": "ingest:total", "name": "Full data for update", "is_global": True}


def resolve_project_blocks(request, payload, kwargs):
    return {
        "key": "ppt:project-blocks",
        "name": "Physical progress blocks",
        "is_global": True,
    }


def parse_int_safe(value):
    try:
        return parse_int(value)
    except (TypeError, ValueError):
        return None


def _kind_of(response):
    content_type = (response.get("Content-Type") or "").lower()
    if PPTX_TYPE in content_type:
        return ReportDownload.KIND_PPT
    if XLSX_TYPE in content_type or "zip" in content_type:
        return ReportDownload.KIND_EXCEL
    return None


def _file_name(response):
    disposition = response.get("Content-Disposition") or ""
    marker = 'filename="'
    if marker in disposition:
        return disposition.split(marker, 1)[1].split('"', 1)[0][:255]
    return ""


def record_download(request, response, resolver, kwargs):
    """Save one ReportDownload row for a successful Excel / PPT attachment."""
    try:
        if response.status_code != 200:
            return None
        if "attachment" not in (response.get("Content-Disposition") or ""):
            return None
        kind = _kind_of(response)
        user = getattr(request, "user", None)
        if kind is None or not getattr(user, "is_authenticated", False):
            return None
        if request.method == "POST":
            payload = parse_request_body(request)
        else:
            payload = request.GET
        payload = payload if isinstance(payload, dict) else {}
        query = request.GET
        found = resolver(request, payload, kwargs)
        if not found:
            return None
        with transaction.atomic():
            return ReportDownload.objects.create(
                user=user,
                user_name=(user.get_full_name() or user.get_username())[:200],
                kind=kind,
                report_key=found["key"][:80],
                report_name=found["name"][:200],
                file_name=_file_name(response),
                is_global=bool(found.get("is_global")),
                filters_text=describe_filters(payload, query),
                filters=_stored_filters(payload, query),
            )
    except Exception:  # noqa: BLE001 - a log failure must never block a download
        logger.exception("Could not record report download")
        return None


def track_download(resolver):
    """Decorator for an export view: log the download after it succeeds."""

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            response = view(request, *args, **kwargs)
            record_download(request, response, resolver, kwargs)
            return response

        return wrapper

    return decorator


# --------------------------------------------------------------------------
# Reading: statistics
# --------------------------------------------------------------------------


def report_catalog():
    """Every report / preset a user can download: {key: {name, kind, is_global}}."""
    from .views import REPORTS

    catalog = {}
    for item in REPORTS:
        catalog[f"report:{item['code']}"] = {
            "name": _report_label(item["code"]),
            "kind": ReportDownload.KIND_EXCEL,
            "is_global": True,
        }
    for preset in InteractivePreset.objects.only("id", "title", "is_global"):
        catalog[f"ipreset:{preset.id}"] = {
            "name": preset.title,
            "kind": ReportDownload.KIND_EXCEL,
            "is_global": bool(preset.is_global),
        }
    for preset in PresentationPreset.objects.only("id", "title", "is_global"):
        catalog[f"ppreset:{preset.id}"] = {
            "name": preset.title,
            "kind": ReportDownload.KIND_PPT,
            "is_global": bool(preset.is_global),
        }
    return catalog


def _date_param(request, name):
    raw = (request.GET.get(name) or "").strip()
    if not raw:
        return None
    try:
        return parse_date_value(raw)
    except (TypeError, ValueError):
        return None


def _range(request):
    today = timezone.localdate()
    date_to = _date_param(request, "to") or today
    date_from = _date_param(request, "from") or (
        date_to - timedelta(days=DEFAULT_RANGE_DAYS)
    )
    if date_from > date_to:
        date_from, date_to = date_to, date_from
    return date_from, date_to


def _scope(request):
    """'global' (default), 'personal', or 'all' (Global plus Personal)."""
    raw = (request.GET.get("scope") or SCOPE_GLOBAL).strip().lower()
    return raw if raw in (SCOPE_PERSONAL, SCOPE_ALL) else SCOPE_GLOBAL


def _in_range(date_from, date_to, scope=SCOPE_GLOBAL):
    qs = ReportDownload.objects.filter(
        created_date__date__gte=date_from, created_date__date__lte=date_to
    )
    if scope == SCOPE_ALL:
        return qs
    return qs.filter(is_global=scope != SCOPE_PERSONAL)


def _count_by_kind(qs):
    counts = {
        row["kind"]: row["n"] for row in qs.values("kind").annotate(n=Count("id"))
    }
    excel = counts.get(ReportDownload.KIND_EXCEL, 0)
    ppt = counts.get(ReportDownload.KIND_PPT, 0)
    return excel, ppt


def _monday(day):
    return day - timedelta(days=day.weekday())


def _weekly(qs, date_from, date_to):
    rows = {}
    for item in (
        qs.annotate(week=TruncWeek("created_date"))
        .values("week", "kind")
        .annotate(n=Count("id"))
    ):
        week = item["week"]
        week = week.date() if isinstance(week, datetime) else week
        rows.setdefault(week, {})[item["kind"]] = item["n"]
    series = []
    week = _monday(date_from)
    while week <= date_to:
        counts = rows.get(week, {})
        series.append(
            {
                "start": week.isoformat(),
                "label": f"W{week.isocalendar()[1]}",
                "week_start": week.isoformat(),
                "week": week.isocalendar()[1],
                "excel": counts.get(ReportDownload.KIND_EXCEL, 0),
                "ppt": counts.get(ReportDownload.KIND_PPT, 0),
            }
        )
        week += timedelta(days=7)
    return series


MONTH_NAMES = [
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
]


def _period(start, label, counts):
    return {
        "start": start.isoformat(),
        "label": label,
        "excel": counts.get(ReportDownload.KIND_EXCEL, 0),
        "ppt": counts.get(ReportDownload.KIND_PPT, 0),
    }


def _month_counts(qs):
    """{(year, month): {kind: count}} for the downloads in qs."""
    rows = {}
    for item in (
        qs.annotate(month=TruncMonth("created_date"))
        .values("month", "kind")
        .annotate(n=Count("id"))
    ):
        month = item["month"]
        month = month.date() if isinstance(month, datetime) else month
        rows.setdefault((month.year, month.month), {})[item["kind"]] = item["n"]
    return rows


def _month_keys(date_from, date_to):
    year, month = date_from.year, date_from.month
    while (year, month) <= (date_to.year, date_to.month):
        yield year, month
        month += 1
        if month > 12:
            year, month = year + 1, 1


def _monthly(month_rows, date_from, date_to):
    return [
        _period(
            date(year, month, 1),
            f"{MONTH_NAMES[month - 1]} {year}",
            month_rows.get((year, month), {}),
        )
        for year, month in _month_keys(date_from, date_to)
    ]


def _fy_quarter(year, month):
    """(financial year start, quarter 1-4). The financial year runs April to March."""
    fy_start = year if month >= 4 else year - 1
    return fy_start, ((month - 4) % 12) // 3 + 1


def _quarterly(month_rows, date_from, date_to):
    order = []
    totals = {}
    for year, month in _month_keys(date_from, date_to):
        key = _fy_quarter(year, month)
        if key not in totals:
            fy_start, quarter = key
            first = 4 + (quarter - 1) * 3
            start = (
                date(fy_start, first, 1)
                if first <= 12
                else date(fy_start + 1, first - 12, 1)
            )
            totals[key] = {
                "start": start,
                "label": (
                    f"Q{quarter} FY{fy_start % 100:02d}–{(fy_start + 1) % 100:02d}"
                ),
                ReportDownload.KIND_EXCEL: 0,
                ReportDownload.KIND_PPT: 0,
            }
            order.append(key)
        counts = month_rows.get((year, month), {})
        for kind in (ReportDownload.KIND_EXCEL, ReportDownload.KIND_PPT):
            totals[key][kind] += counts.get(kind, 0)
    return [
        _period(
            totals[key]["start"],
            totals[key]["label"],
            {
                ReportDownload.KIND_EXCEL: totals[key][ReportDownload.KIND_EXCEL],
                ReportDownload.KIND_PPT: totals[key][ReportDownload.KIND_PPT],
            },
        )
        for key in order
    ]


def _by_report(qs, catalog):
    rows = []
    seen = set()
    stats = (
        qs.values("report_key", "kind")
        .annotate(
            downloads=Count("id"),
            users=Count("user_id", distinct=True),
            last=Max("created_date"),
            stored_name=Max("report_name"),
        )
        .order_by("-downloads", "report_key")
    )
    for row in stats:
        key = row["report_key"]
        seen.add(key)
        rows.append(
            {
                "key": key,
                "name": (catalog.get(key) or {}).get("name") or row["stored_name"],
                "kind": row["kind"],
                "downloads": row["downloads"],
                "users": row["users"],
                "last": (
                    timezone.localtime(row["last"]).isoformat() if row["last"] else None
                ),
            }
        )
    for key, item in catalog.items():
        if key not in seen:
            rows.append(
                {
                    "key": key,
                    "name": item["name"],
                    "kind": item["kind"],
                    "downloads": 0,
                    "users": 0,
                    "last": None,
                }
            )
    return rows


def _by_user(qs):
    rows = (
        qs.values("user_id")
        .annotate(
            name=Max("user_name"),
            downloads=Count("id"),
            excel=Count("id", filter=Q(kind=ReportDownload.KIND_EXCEL)),
            ppt=Count("id", filter=Q(kind=ReportDownload.KIND_PPT)),
            reports=Count("report_key", distinct=True),
            last=Max("created_date"),
        )
        .order_by("-downloads", "name")
    )
    return [
        {
            "user_id": row["user_id"],
            "name": row["name"] or "Unknown user",
            "downloads": row["downloads"],
            "excel": row["excel"],
            "ppt": row["ppt"],
            "reports": row["reports"],
            "last": (
                timezone.localtime(row["last"]).isoformat() if row["last"] else None
            ),
        }
        for row in rows
    ]


def serialize_download(row):
    return {
        "id": row.id,
        "created_date": timezone.localtime(row.created_date).isoformat(),
        "user_id": row.user_id,
        "user_name": row.user_name,
        "kind": row.kind,
        "report_key": row.report_key,
        "report_name": row.report_name,
        "file_name": row.file_name,
        "filters_text": row.filters_text,
        "is_global": row.is_global,
    }


def build_stats(
    date_from,
    date_to,
    report_key="",
    limit=RECENT_PAGE_SIZE,
    offset=0,
    scope=SCOPE_GLOBAL,
    user_id=None,
):
    qs = _in_range(date_from, date_to, scope)
    excel, ppt = _count_by_kind(qs)
    total = excel + ppt
    span = (date_to - date_from).days + 1
    prev_to = date_from - timedelta(days=1)
    prev_from = prev_to - timedelta(days=span - 1)
    prev_excel, prev_ppt = _count_by_kind(_in_range(prev_from, prev_to, scope))
    prev_total = prev_excel + prev_ppt
    catalog = report_catalog()
    if scope != SCOPE_ALL:
        wanted_global = scope != SCOPE_PERSONAL
        catalog = {
            key: item
            for key, item in catalog.items()
            if item["is_global"] == wanted_global
        }
    reports = _by_report(qs, catalog)
    month_rows = _month_counts(qs)
    downloaded = sum(1 for row in reports if row["downloads"] > 0)
    recent_qs = qs.select_related("user")
    if report_key:
        recent_qs = recent_qs.filter(report_key=report_key)
    if user_id:
        recent_qs = recent_qs.filter(user_id=user_id)
    return {
        "scope": scope,
        "range": {"from": date_from.isoformat(), "to": date_to.isoformat()},
        "cards": {
            "total": total,
            "excel": excel,
            "ppt": ppt,
            "previous_total": prev_total,
            "change_pct": (
                round((total - prev_total) * 100 / prev_total, 1)
                if prev_total
                else None
            ),
            "reports_downloaded": downloaded,
            "reports_total": len(reports),
        },
        "weekly": _weekly(qs, date_from, date_to),
        "monthly": _monthly(month_rows, date_from, date_to),
        "quarterly": _quarterly(month_rows, date_from, date_to),
        "reports": reports,
        "users": _by_user(qs),
        "recent": {
            "count": recent_qs.count(),
            "limit": limit,
            "offset": offset,
            "items": [
                serialize_download(row) for row in recent_qs[offset : offset + limit]
            ],
        },
    }


def _is_su(user):
    return bool(
        user
        and user.is_authenticated
        and getattr(user, "role", None) == getattr(AuthUser.Role, "SU", "SU")
    )


def _forbidden():
    return JsonResponse({"error": "Super User access required"}, status=403)


@login_required
@csrf_exempt
@require_GET
def report_download_stats(request):
    if not _is_su(request.user):
        return _forbidden()
    date_from, date_to = _range(request)
    limit = parse_int_safe(request.GET.get("limit")) or RECENT_PAGE_SIZE
    limit = max(1, min(limit, RECENT_MAX_PAGE_SIZE))
    offset = max(0, parse_int_safe(request.GET.get("offset")) or 0)
    report_key = (request.GET.get("report_key") or "").strip()
    user_id = parse_int_safe(request.GET.get("user_id"))
    return JsonResponse(
        build_stats(
            date_from,
            date_to,
            report_key,
            limit,
            offset,
            scope=_scope(request),
            user_id=user_id,
        )
    )


@login_required
@csrf_exempt
@require_GET
def report_download_export(request):
    if not _is_su(request.user):
        return _forbidden()
    date_from, date_to = _range(request)
    scope = _scope(request)
    stats = build_stats(date_from, date_to, limit=1, scope=scope)
    cards = stats["cards"]
    workbook = Workbook()
    summary = workbook.active
    summary.title = "Summary"
    summary.append(["From", date_from.strftime("%d/%m/%Y")])
    summary.append(["To", date_to.strftime("%d/%m/%Y")])
    scope_label = {
        SCOPE_GLOBAL: "Global only",
        SCOPE_PERSONAL: "Personal only",
        SCOPE_ALL: "All (incl. personal)",
    }
    summary.append(["Scope", scope_label[scope]])
    summary.append(["Total downloads", cards["total"]])
    summary.append(["Excel downloads", cards["excel"]])
    summary.append(["PPT downloads", cards["ppt"]])
    summary.append(["Previous period downloads", cards["previous_total"]])
    summary.append(["Reports downloaded", cards["reports_downloaded"]])
    summary.append(["Reports and presets in total", cards["reports_total"]])
    summary.append([])
    summary.append(["Week starting", "Week no.", "Excel", "PPT"])
    for item in stats["weekly"]:
        summary.append([item["week_start"], item["week"], item["excel"], item["ppt"]])

    periods = workbook.create_sheet("Months and quarters")
    periods.append(["Period type", "Period", "Starts", "Excel", "PPT", "Total"])
    for label, key in (("Month", "monthly"), ("Quarter (FY)", "quarterly")):
        for item in stats[key]:
            periods.append(
                [
                    label,
                    item["label"],
                    item["start"],
                    item["excel"],
                    item["ppt"],
                    item["excel"] + item["ppt"],
                ]
            )

    by_report = workbook.create_sheet("By report")
    by_report.append(
        ["Report / preset", "Type", "Downloads", "Users", "Last downloaded"]
    )
    for row in stats["reports"]:
        by_report.append(
            [
                row["name"],
                row["kind"].upper() if row["kind"] == "ppt" else "Excel",
                row["downloads"],
                row["users"],
                row["last"][:16].replace("T", " ") if row["last"] else "",
            ]
        )

    by_user = workbook.create_sheet("By user")
    by_user.append(
        [
            "User",
            "Total downloads",
            "Excel downloads",
            "PPT downloads",
            "Distinct reports",
            "Last download",
        ]
    )
    for row in stats["users"]:
        by_user.append(
            [
                row["name"],
                row["downloads"],
                row["excel"],
                row["ppt"],
                row["reports"],
                row["last"][:16].replace("T", " ") if row["last"] else "",
            ]
        )

    log = workbook.create_sheet("Downloads")
    log.append(
        [
            "Date / time",
            "User",
            "Report / preset",
            "Type",
            "Scope",
            "Filters used",
            "File",
        ]
    )
    rows = _in_range(date_from, date_to, scope).order_by("-id")[:EXPORT_LOG_LIMIT]
    for row in rows:
        log.append(
            [
                timezone.localtime(row.created_date).strftime("%d/%m/%Y %H:%M"),
                row.user_name,
                row.report_name,
                "PPT" if row.kind == "ppt" else "Excel",
                "Global" if row.is_global else "Personal",
                row.filters_text,
                row.file_name,
            ]
        )
    buffer = BytesIO()
    workbook.save(buffer)
    response = HttpResponse(
        buffer.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    name = f"Report-Download-Statistics-{date_from:%d-%m-%Y}-to-{date_to:%d-%m-%Y}.xlsx"
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    return response
