"""Dynamic PowerPoint decks — slide composer with themes and multi-report slides."""

from __future__ import annotations

import base64
import re
import uuid
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from io import BytesIO

from django.db.models import F
from django.http import HttpResponse
from django.utils import timezone
from PIL import Image, ImageOps
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

from .abstract import BUCKET_KEYS, bucket_key
from .interactive import (FILTER_OPS, TEXT_MATCH_OPS, _apply_setup_filters,
                          _preset_filter_items,
                          _column_catalog, _filter_count, category_runs,
                          _normalize_setup_filters, _project_rows,
                          build_interactive_preview, build_interactive_setup)
from .master_grid import FUND_REQUIREMENT_MONTHS, STAGE_COLUMNS
from .parser import parse_date, parse_number
from .pptx_design import (HALF_PROFILE, MONEY_KEYS, PERCENT_KEYS,
                          REVIEW_TEMPLATE, TIMES_PROFILE, amount_display,
                          fit_kpi, is_review, kpi_overflow_message,
                          render_deck, review_date, review_kpi, review_table,
                          stretch_rows, table_links)
from .pptx_table_layout import (CALIBRI_PROFILE, CELL_MARGIN_X, CELL_MARGIN_Y,
                                TABLE_LEFT, TABLE_TOP, TABLE_WIDTH, plan_table)

MAX_FLAGSHIP_PROJECTS = 80
# ``source`` of a photo from PhysicalProgressImage; other photos are PhysicalProgressPhoto rows.
WORK_PHOTO_SOURCE = "progress_work"
MAX_TABLE_ROWS = 15
# Tables too wide for one slide continue on the next; Sl. No. / Name of Project repeat on each part.
PINNED_TABLE_KEYS = ("sl_no", "project_name")
# Continuation identifiers (repeated project name, "3 (contd.)") are set apart from cell content.
IDENTIFIER_COLOR = "#5A6578"
MIN_TABLE_ROWS = 7
MAX_SLIDES = 60
MAX_LOGO_BYTES = 800_000
MAX_PHOTOS_PER_SLIDE = 6
MAX_SELECTED_PHOTOS = 60
MIN_LOGO_HEIGHT_IN = 0.4
MAX_LOGO_HEIGHT_IN = 3.5
DEFAULT_LOGO_HEIGHT_IN = 1.1
BLANK = "—"
DATA_URL_RE = re.compile(
    r"^data:(image/(?:png|jpeg|jpg|gif|webp));base64,(.+)$", re.IGNORECASE
)
HEX_RE = re.compile(r"^#?[0-9a-fA-F]{6}$")
# Image formats python-pptx can embed (pptx/parts/image.py::Image.ext); others are converted to PNG.
PPTX_IMAGE_FORMATS = {"BMP", "GIF", "JPEG", "PNG", "TIFF", "WMF"}

# Starter deck recipes (step 1). Settings step then customizes slides.
TEMPLATES = [
    {
        "key": "scheme_abstract",
        "name": "Scheme abstract",
        "description": "Cover + scheme status roll-up + thank you.",
    },
    {
        "key": "flagship_review",
        "name": "Flagship review",
        "description": "Cover + glance table + per-project photo slides + thank you.",
    },
    {
        "key": "custom_deck",
        "name": "Custom deck",
        "description": "Starts as the review deck — add slides and bind any report source.",
    },
]
TEMPLATE_KEYS = {item["key"] for item in TEMPLATES}
GLANCE_TITLE = "Project – At a glance"

DESIGN_TEMPLATES = [
    {
        "key": "classic_navy",
        "name": "Classic navy",
        "description": "Government briefing look — navy headers on white.",
        "theme": {
            "title_color": "#1A365D",
            "text_color": "#1A202C",
            "accent_color": "#2B6CB0",
            "table_header_color": "#1A365D",
            "table_header_text_color": "#FFFFFF",
            "title_font_size": 28,
            "body_font_size": 11,
            "cover_title_size": 32,
            "as_on_font_size": 16,
        },
    },
    {
        "key": "clean_slate",
        "name": "Clean slate",
        "description": "Light charcoal text with soft blue accents.",
        "theme": {
            "title_color": "#2D3748",
            "text_color": "#4A5568",
            "accent_color": "#3182CE",
            "table_header_color": "#4A5568",
            "table_header_text_color": "#FFFFFF",
            "title_font_size": 26,
            "body_font_size": 10,
            "cover_title_size": 30,
            "as_on_font_size": 15,
        },
    },
    {
        "key": "forest_brief",
        "name": "Forest brief",
        "description": "Deep green headers for departmental reviews.",
        "theme": {
            "title_color": "#22543D",
            "text_color": "#1A202C",
            "accent_color": "#38A169",
            "table_header_color": "#276749",
            "table_header_text_color": "#FFFFFF",
            "title_font_size": 28,
            "body_font_size": 11,
            "cover_title_size": 32,
            "as_on_font_size": 16,
        },
    },
    REVIEW_TEMPLATE,
]

COVER_LAYOUTS = [
    {
        "key": "centered",
        "name": "Centered",
        "description": "Logo on top, title and subtitle centered.",
    },
    {
        "key": "logo_left",
        "name": "Logo left",
        "description": "Logo on the left, title block on the right.",
    },
    {
        "key": "banner",
        "name": "Top banner",
        "description": "Accent bar with title; logo bottom-right.",
    },
]

SLIDE_LAYOUTS = [
    {
        "key": "full_table",
        "name": "Full-width table",
        "slots": 1,
        "description": "One report table across the slide (paginated if needed).",
    },
    {
        "key": "two_column",
        "name": "Two reports side by side",
        "slots": 2,
        "description": "Two different reports on the same slide.",
    },
    {
        "key": "kpi_stack",
        "name": "Project KPI cards",
        "slots": 1,
        "description": "Expands to one KPI card slide per project.",
    },
    {
        "key": "kpi_photo",
        "name": "Project KPI card with photo",
        "slots": 1,
        "description": (
            "KPI fields on the left. The right side shows KPI fields "
            "with the project's latest progress photo below."
        ),
    },
    {
        "key": "progress_images",
        "name": "Progress photos",
        "slots": 0,
        "description": "Embed selected progress photos (or latest photos from filtered projects).",
    },
    {
        "key": "section",
        "name": "Section divider",
        "slots": 0,
        "description": "Title-only divider between sections.",
    },
]

CONTENT_SOURCES = [
    {
        "key": "live_filters",
        "name": "Current PPT filters",
        "description": "Projects matching the filters from step 2.",
    },
    {
        "key": "interactive_preset",
        "name": "Saved Interactive report",
        "description": "Reuse columns and filters from a saved Interactive Report.",
    },
    {
        "key": "scheme_abstract",
        "name": "Scheme abstract roll-up",
        "description": "Source-of-fund × status bucket summary.",
    },
]

GLANCE_COLUMNS = [
    ("sl_no", "Sl. No."),
    ("district", "District"),
    ("constituency", "Vidhan Sabha"),
    ("subdivision", "Sub Division"),
    ("block", "Block"),
    ("panchayat", "Panchayat"),
    ("ward_no", "Ward"),
    ("location", "Location"),
    ("project_name", "Name of Project"),
    ("agency", "Agency"),
    ("work_order_date", "Work Order"),
    ("duration_tentative", "Duration In Month"),
    ("completion_date", "WO Completion"),
    ("expected_completion", "Expected Completion"),
    ("actual_completion_date", "Actual Completion"),
    ("aa_amount", "A.A. Amount"),
    ("agreement_amount", "Agreement Amount"),
    ("physical_pct", "Physical %"),
    ("financial_pct", "Financial %"),
    ("expenditure", "Expenditure"),
    ("fund", "Source of Fund"),
    ("facility_type", "Facility type"),
    ("project_group_name", "Project Group"),
    ("major_project_class", "Major project class"),
    ("revised_aa_amount", "Revised A.A."),
    ("nit_publish_date", "NIT Date"),
    ("tec_completed", "TEC Date"),
    ("financial_complete", "Financial Date"),
    ("loa_issued", "LoA Issued"),
    ("loa_issued_note", "LoA Note"),
    ("revised_amount", "Revised Amount"),
    ("start_date", "Start Date"),
    ("bill_submitted_date", "Bill Date"),
    ("status_label", "Status"),
    ("remarks", "Remarks"),
    ("land_issue_details", "Land Issues"),
    ("previous_physical_pct", "Previous Physical %"),
    ("previous_financial_pct", "Previous Financial %"),
    *[(col.key, col.label) for col in STAGE_COLUMNS],
]
# Column-picker section of each glance column (same ids as the Interactive report);
# stage columns carry their own category, anything unlisted falls under "details".
GLANCE_GROUPS = {
    "aa_amount": "approvals",
    "revised_aa_amount": "approvals",
    "revised_amount": "approvals",
    "agency": "tender",
    "nit_publish_date": "tender",
    "tec_completed": "tender",
    "financial_complete": "tender",
    "loa_issued": "tender",
    "loa_issued_note": "tender",
    "agreement_amount": "tender",
    "work_order_date": "tender",
    "duration_tentative": "tender",
    "completion_date": "tender",
    "start_date": "progress",
    "expected_completion": "progress",
    "actual_completion_date": "progress",
    "physical_pct": "progress",
    "financial_pct": "progress",
    "previous_physical_pct": "progress",
    "previous_financial_pct": "progress",
    "expenditure": "bills",
    "bill_submitted_date": "bills",
    "land_issue_details": "issues",
    **{col.key: col.category for col in STAGE_COLUMNS},
}
DEFAULT_GLANCE_KEYS = [
    "sl_no",
    "district",
    "project_name",
    "agency",
    "work_order_date",
    "expected_completion",
    "aa_amount",
    "physical_pct",
    "expenditure",
]
KPI_FIELDS = [
    ("district","District","text"),
    ("constituency", "Vidhan Sabha","text"),
    ("subdivision", "Sub Division","text"),
    ("block", "Block","text"),
    ("panchayat", "Panchayat","text"),
    ("ward_no", "Ward", "text"),
    ("location", "Location","text"),
    ("facility_type", "Facility type", "text"),
    ("project_group_name", "Project Group","text"),
    ("major_project_class", "Major project class","text"),
    ("fund", "Source of Fund", "text"),
    ("aa_amount", "Administrative Approval (Cr)", "amount"),
    ("revised_aa_amount", "Revised A.A. (Cr)", "amount"),
    ("nit_publish_date", "NIT Publish Date", "date"),
    ("tec_completed", "TEC Completed", "date"),
    ("financial_complete", "Financial Complete", "date"),
    ("agency", "Name of Agency", "text"),
    ("loa_issued", "LoA Issued", "text"),
    ("loa_issued_note", "LoA Issued","text"),
    ("agreement_amount", "Agreement Amount (Cr)", "amount"),
    ("revised_amount", "Revised Amount (In Cr.)", "amount"),
    ("work_order_date", "Work Order Date", "date"),
    ("duration_tentative", "Duration In Month", "amount"),
    ("completion_date", "Date of Completion (WO)", "date"),
    ("start_date", "Date of Start", "date"),
    ("expected_completion", "Expected date of Completion", "date"),
    ("actual_completion_date", "Actual Date of Completion", "date"),
    ("physical_pct", "Physical Progress (%)", "pct"),
    ("financial_pct", "Financial Progress (%)", "pct"),
    ("bill_submitted_date", "Date of Bill Submitted", "date"),
    ("expenditure", "Financial Payment (Cr)", "amount"),
    ("status_label", "Status", "text"),
    ("remarks", "Remarks", "text"),
    ("land_issue_details", "Land Issue Details", "text"),
    ("previous_physical_pct", "Previous Physical (%)", "amount"),
    ("previous_financial_pct", "Previous Financial (%)", "amount"),
    # Appended last: the page picks its default KPI fields by position.
    ("aa_with_date", "Administrative Approval (Cr) and date", "text"),
    ("estimate_nit", "Estimate Amount/NIT date", "text"),
    ("eot_granted", "EOT Granted", "text"),
    ("design_consultant", "Design Consultant", "text"),
    ("supervision_consultant", "Supervision Consultant", "text"),
    ("fund_requirement", "Fund Requirement (Cr)", "text"),
]
KPI_CONSULTANTS = {
    "design_consultant": "Design Consultant",
    "supervision_consultant": "Supervision Consultant",
}
# KPI fields joined from other fields or tables, built only for slides that show them.
KPI_DERIVED = {"aa_with_date", "estimate_nit", "eot_granted", *KPI_CONSULTANTS}
GLANCE_DATE_KEYS = {
    "work_order_date",
    "completion_date",
    "expected_completion",
    "start_date",
    *(col.key for col in STAGE_COLUMNS if col.kind == "date"),
}
# Every report column that holds a date, including those other designs show as stored.
REVIEW_DATE_KEYS = GLANCE_DATE_KEYS | {key for key, _label, kind in KPI_FIELDS if kind == "date"}
REVIEW_MONEY_KEYS = {
    *MONEY_KEYS,
    *FUND_REQUIREMENT_MONTHS,
    *(col.key for col in STAGE_COLUMNS if col.kind == "amount"),
}
REVIEW_PERCENT_KEYS = PERCENT_KEYS | {col.key for col in STAGE_COLUMNS if col.kind == "pct"}
DEFAULT_KPI_LEFT = [
    "physical_pct",
    "financial_pct",
    "expenditure",
    "expected_completion",
    "status_label",
]
DEFAULT_KPI_RIGHT = [
    "facility_type",
    "agency",
    "aa_amount",
    "agreement_amount",
    "work_order_date",
    "fund",
]
BUCKET_LABELS = {
    "complete": "Completed",
    "progress": "In-Progress",
    "tender": "In-Tender",
    "land_issue": "Land Issue",
    "not_started": "Work Not Started",
    "dropped": "Dropped",
    "loa": "LoA/Agreement",
    "other": "Others",
}
ABSTRACT_HEADERS = [
    "S.No",
    "Name of Scheme",
    "Nos Approved",
    "Total Cost (Cr)",
    "Unit Cost (Cr)",
    *[BUCKET_LABELS[key] for key in BUCKET_KEYS],
]


def _new_id():
    return uuid.uuid4().hex[:10]


def _hex_to_rgb(value, fallback):
    text = str(value or "").strip()
    if not HEX_RE.match(text):
        text = fallback
    if text.startswith("#"):
        text = text[1:]
    return RGBColor(int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))


def _clamp_int(raw, default, minimum, maximum):
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, value))


def _clamp_float(raw, default, minimum, maximum):
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return default
    if value != value:  # NaN
        return default
    return max(minimum, min(maximum, value))


def _as_on_label(as_on_date):
    if not as_on_date:
        return ""
    return as_on_date.strftime("%d/%m/%Y")


def _display_date(value):
    text = str(value or "").strip()
    if not text:
        return ""
    parsed = parse_date(text)
    if parsed is None:
        return text
    return parsed.strftime("%d/%m/%Y")


def _cell(row, key):
    value = row.get(key) if isinstance(row, dict) else None
    if value is None:
        return ""
    return str(value).strip()


def _money_value(raw):
    text = str(raw or "").strip()
    if not text:
        return None
    amount, _ = parse_number(text)
    if amount is None:
        try:
            amount = Decimal(text)
        except (InvalidOperation, ValueError):
            return None
    return amount


def _fmt_money(value: Decimal | None):
    if value is None:
        return BLANK
    quantized = value.quantize(Decimal("0.01"))
    as_float = float(quantized)
    if as_float == int(as_float):
        return str(int(as_float))
    return format(quantized.normalize(), "f")


def _filtered_rows(as_on_date=None, setup_filters=None, request=None):
    filters = _normalize_setup_filters(setup_filters)
    return _apply_setup_filters(_project_rows(as_on_date, request), filters), filters


def build_presentation_setup(as_on_date=None, setup_filters=None, request=None):
    setup = build_interactive_setup("", as_on_date, setup_filters, request)
    for key in ("sheet_by", "sheet_count", "too_many", "message", "split_by_district"):
        setup.pop(key, None)
    return setup


def _serialize_presentation_photo(photo, request=None):
    from .stored_files import stored_file_url

    project = photo.progress.project
    report_date = photo.progress.report_date
    physical_pct = getattr(photo.progress, "physical_pct", None)
    district = ""
    if getattr(project, "district", None) is not None:
        district = (
            getattr(project.district, "name_en", None)
            or getattr(project.district, "name", None)
            or str(project.district)
        )
    return {
        "id": photo.id,
        "url": stored_file_url(request, photo.image) if request is not None else "",
        "caption": getattr(photo, "caption", "") or "",
        "original_name": photo.original_name or "",
        "project_id": project.id,
        "project_name": project.project_name or "",
        "district": district or "",
        "report_date": report_date.strftime("%d/%m/%Y") if report_date else "",
        "physical_pct": "" if physical_pct is None else str(physical_pct),
    }


def _photo_queryset(project_ids, photo_filters=None):
    from .models import PhysicalProgressPhoto

    filters = photo_filters if isinstance(photo_filters, dict) else {}
    qs = (
        PhysicalProgressPhoto.objects.filter(progress__project_id__in=project_ids)
        .exclude(image="")
        .select_related("progress", "progress__project", "progress__project__district")
        .order_by("-progress__report_date", "sort_order", "-id")
    )
    q = str(filters.get("q") or "").strip()
    if q:
        qs = qs.filter(progress__project__project_name__icontains=q)
    date_from = parse_date(str(filters.get("date_from") or "").strip())
    date_to = parse_date(str(filters.get("date_to") or "").strip())
    if date_from:
        qs = qs.filter(progress__report_date__gte=date_from)
    if date_to:
        qs = qs.filter(progress__report_date__lte=date_to)
    return qs


def build_presentation_photos(
    as_on_date=None,
    setup_filters=None,
    photo_filters=None,
    request=None,
    limit=200,
):
    rows, _filters = _filtered_rows(as_on_date, setup_filters, request)
    project_ids = [row.get("id") for row in rows if row.get("id")]
    if not project_ids:
        return {"items": [], "count": 0, "project_count": 0}
    qs = _photo_queryset(project_ids, photo_filters)
    total = qs.count()
    items = [
        _serialize_presentation_photo(photo, request)
        for photo in qs[: max(1, min(int(limit or 200), 400))]
    ]
    return {
        "items": items,
        "count": total,
        "project_count": len(project_ids),
    }


def _load_photos_by_ids(photo_ids, request=None):
    from .models import PhysicalProgressPhoto

    if not photo_ids:
        return []
    found = {
        photo.id: photo
        for photo in PhysicalProgressPhoto.objects.filter(id__in=photo_ids)
        .exclude(image="")
        .select_related(
            "progress", "progress__project", "progress__project__district"
        )
    }
    ordered = []
    for pid in photo_ids:
        photo = found.get(pid)
        if photo is not None:
            ordered.append(_serialize_presentation_photo(photo, request))
    return ordered


def _latest_project_photos(project_ids, request=None):
    """One progress photo per project: the latest report, then the first photo on that report.

    A project with none uses its latest Physical progress of work photo. Those live in another
    table with its own ids, so the photo carries a ``source`` to be read back from the right one.
    """
    from .models import PhysicalProgressImage, PhysicalProgressPhoto

    ids = [pid for pid in project_ids if pid]
    if not ids:
        return {}
    chosen = {}
    photos = (
        PhysicalProgressPhoto.objects.filter(progress__project_id__in=ids)
        .exclude(image="")
        .select_related("progress", "progress__project", "progress__project__district")
        .order_by("progress__project_id", "-progress__report_date", "sort_order", "id")
    )
    for photo in photos:
        project_id = photo.progress.project_id
        if project_id not in chosen:
            chosen[project_id] = _serialize_presentation_photo(photo, request)
        if len(chosen) >= len(set(ids)):
            break
    missing = set(ids) - set(chosen)
    if not missing:
        return chosen
    images = (
        PhysicalProgressImage.objects.filter(progress__project_id__in=missing)
        .exclude(image="")
        .select_related("progress", "progress__project", "progress__project__district")
        .order_by(
            "progress__project_id", F("progress__report_date").desc(nulls_last=True), "-id"
        )
    )
    for image in images:
        project_id = image.progress.project_id
        if project_id not in chosen:
            chosen[project_id] = {
                **_serialize_presentation_photo(image, request),
                "source": WORK_PHOTO_SOURCE,
            }
    return chosen


def _slide_chrome(spec):
    label = (spec.get("link_label") or "").strip()
    target = (spec.get("link_slide_id") or "").strip()
    if not label or not target or target == spec.get("id"):
        label = ""
        target = ""
    return {
        "source_id": spec.get("id") or "",
        "link_label": label,
        "link_target_id": target,
    }


def _photos_for_slide_spec(spec, matched_rows, request=None):
    if spec.get("photo_mode") == "from_filters":
        project_ids = [row.get("id") for row in matched_rows if row.get("id")]
        if not project_ids:
            return []
        qs = _photo_queryset(project_ids, spec.get("photo_filters"))
        photos = list(qs[: spec.get("max_photos") or 24])
        return [_serialize_presentation_photo(photo, request) for photo in photos]
    return _load_photos_by_ids(spec.get("photo_ids") or [], request)


def _photo_stream(photo_id, source=None):
    from .models import PhysicalProgressImage, PhysicalProgressPhoto

    model = PhysicalProgressImage if source == WORK_PHOTO_SOURCE else PhysicalProgressPhoto
    photo = (
        model.objects.filter(pk=photo_id)
        .exclude(image="")
        .only("id", "image")
        .first()
    )
    if photo is None or not photo.image:
        return None
    try:
        photo.image.open("rb")
        payload = photo.image.read()
        photo.image.close()
    except Exception:
        return None
    upright = _upright_photo(payload)
    return upright[0] if upright else None


def _photo_grid(count):
    """Return list of (left, top, width, height) in inches for n photos."""
    count = max(1, min(count, MAX_PHOTOS_PER_SLIDE))
    if count == 1:
        return [(0.7, 1.15, 11.9, 5.7)]
    if count == 2:
        return [(0.4, 1.15, 6.15, 5.7), (6.75, 1.15, 6.15, 5.7)]
    if count == 3:
        return [
            (0.35, 1.15, 4.1, 5.7),
            (4.6, 1.15, 4.1, 5.7),
            (8.85, 1.15, 4.1, 5.7),
        ]
    if count == 4:
        return [
            (0.4, 1.15, 6.15, 2.75),
            (6.75, 1.15, 6.15, 2.75),
            (0.4, 4.1, 6.15, 2.75),
            (6.75, 4.1, 6.15, 2.75),
        ]
    if count == 5:
        return [
            (0.35, 1.15, 4.1, 2.75),
            (4.6, 1.15, 4.1, 2.75),
            (8.85, 1.15, 4.1, 2.75),
            (2.4, 4.1, 4.1, 2.75),
            (6.7, 4.1, 4.1, 2.75),
        ]
    return [
        (0.35, 1.15, 4.1, 2.75),
        (4.6, 1.15, 4.1, 2.75),
        (8.85, 1.15, 4.1, 2.75),
        (0.35, 4.1, 4.1, 2.75),
        (4.6, 4.1, 4.1, 2.75),
        (8.85, 4.1, 4.1, 2.75),
    ]


def _normalize_logo(raw):
    text = str(raw or "").strip()
    if not text:
        return ""
    match = DATA_URL_RE.match(text)
    if not match:
        raise ValueError("Logo must be a PNG, JPG, GIF, or WebP image.")
    try:
        payload = base64.b64decode(match.group(2), validate=True)
    except Exception as exc:
        raise ValueError("Logo image could not be read.") from exc
    if len(payload) > MAX_LOGO_BYTES:
        raise ValueError("Logo must be 800 KB or smaller.")
    return f"data:{match.group(1).lower()};base64,{match.group(2)}"


def _ordered_keys(selected, catalog, defaults):
    allowed = {key for key, *_rest in catalog}
    picked = []
    seen = set()
    for key in selected or []:
        key = str(key or "").strip()
        if key in allowed and key not in seen:
            seen.add(key)
            picked.append(key)
    return picked or [key for key in defaults if key in allowed]


def _theme_for(design_key, overrides=None):
    design = next(
        (item for item in DESIGN_TEMPLATES if item["key"] == design_key),
        DESIGN_TEMPLATES[0],
    )
    theme = dict(design["theme"])
    data = overrides if isinstance(overrides, dict) else {}
    for key in (
        "title_color",
        "text_color",
        "accent_color",
        "table_header_color",
        "table_header_text_color",
    ):
        if data.get(key):
            theme[key] = str(data[key]).strip()
    theme["title_font_size"] = _clamp_int(
        data.get("title_font_size"), theme["title_font_size"], 14, 48
    )
    theme["body_font_size"] = _clamp_int(
        data.get("body_font_size"), theme["body_font_size"], 8, 24
    )
    theme["cover_title_size"] = _clamp_int(
        data.get("cover_title_size"), theme["cover_title_size"], 18, 54
    )
    theme["as_on_font_size"] = _clamp_int(
        data.get("as_on_font_size"), theme.get("as_on_font_size", 16), 10, 28
    )
    return theme


def _source_spec(raw=None, default_type="live_filters"):
    data = raw if isinstance(raw, dict) else {}
    stype = str(data.get("type") or default_type).strip()
    allowed = {item["key"] for item in CONTENT_SOURCES}
    if stype not in allowed:
        stype = default_type
    preset_id = data.get("preset_id")
    try:
        preset_id = int(preset_id) if preset_id not in (None, "") else None
    except (TypeError, ValueError):
        preset_id = None
    columns = [
        str(key).strip()
        for key in (data.get("columns") or [])
        if str(key or "").strip()
    ]
    return {
        "type": stype,
        "preset_id": preset_id,
        "columns": columns,
        "label": str(data.get("label") or "").strip()[:120],
    }


def _slide_spec(raw=None, **defaults):
    data = raw if isinstance(raw, dict) else {}
    layout = str(data.get("layout") or defaults.get("layout") or "full_table").strip()
    allowed = {item["key"] for item in SLIDE_LAYOUTS} | {"cover", "thank_you"}
    if layout not in allowed:
        layout = "full_table"
    slots = next((item["slots"] for item in SLIDE_LAYOUTS if item["key"] == layout), 0)
    if layout in {"cover", "thank_you", "section", "progress_images"}:
        slots = 0
    sources_raw = data.get("sources")
    if not isinstance(sources_raw, list):
        sources_raw = defaults.get("sources") or []
    sources = [_source_spec(item) for item in sources_raw[: max(slots, 1) or 1]]
    while len(sources) < slots:
        sources.append(_source_spec({"type": "live_filters"}))
    sources = sources[: max(slots, 1) or 1] if slots else []
    photo_mode = str(
        data.get("photo_mode") or defaults.get("photo_mode") or "selected"
    ).strip()
    if photo_mode not in {"selected", "from_filters"}:
        photo_mode = "selected"
    photo_ids = []
    seen = set()
    for item in data.get("photo_ids") or defaults.get("photo_ids") or []:
        try:
            pid = int(item)
        except (TypeError, ValueError):
            continue
        if pid > 0 and pid not in seen:
            seen.add(pid)
            photo_ids.append(pid)
        if len(photo_ids) >= MAX_SELECTED_PHOTOS:
            break
    photo_filters = data.get("photo_filters") or defaults.get("photo_filters") or {}
    if not isinstance(photo_filters, dict):
        photo_filters = {}
    return {
        "id": str(data.get("id") or defaults.get("id") or _new_id()),
        "enabled": bool(data["enabled"]) if "enabled" in data else True,
        "title": str(data.get("title") or defaults.get("title") or "Slide").strip()[:160],
        "layout": layout,
        "rows_limit": _clamp_int(
            data.get("rows_limit"),
            defaults.get("rows_limit", MIN_TABLE_ROWS),
            defaults.get("min_rows", MIN_TABLE_ROWS),
            MAX_TABLE_ROWS,
        ),
        "sources": sources,
        "kpi_left": _ordered_keys(
            data.get("kpi_left") or defaults.get("kpi_left"),
            KPI_FIELDS,
            DEFAULT_KPI_LEFT,
        ),
        "kpi_right": _ordered_keys(
            data.get("kpi_right") or defaults.get("kpi_right"),
            KPI_FIELDS,
            DEFAULT_KPI_RIGHT,
        ),
        "photo_mode": photo_mode,
        "photo_ids": photo_ids,
        "photos_per_slide": _clamp_int(
            data.get("photos_per_slide"),
            defaults.get("photos_per_slide", 4),
            1,
            MAX_PHOTOS_PER_SLIDE,
        ),
        "max_photos": _clamp_int(
            data.get("max_photos"),
            defaults.get("max_photos", 24),
            1,
            MAX_SELECTED_PHOTOS,
        ),
        "photo_filters": {
            "q": str(photo_filters.get("q") or "").strip()[:120],
            "date_from": str(photo_filters.get("date_from") or "").strip()[:10],
            "date_to": str(photo_filters.get("date_to") or "").strip()[:10],
        },
        "link_label": str(data.get("link_label") or "").strip()[:80],
        "link_slide_id": str(data.get("link_slide_id") or "").strip()[:40],
        "logo_data_url": _normalize_logo(data.get("logo_data_url")),
        "logo_name": str(data.get("logo_name") or "").strip()[:120],
    }


def _starter_slides(template_key):
    row_limits = _design_row_limits(REVIEW_TEMPLATE["key"])
    if template_key == "scheme_abstract":
        return [
            _slide_spec(layout="cover", title="Cover", id="cover"),
            _slide_spec(
                layout="full_table",
                title=GLANCE_TITLE,
                sources=[{"type": "scheme_abstract", "label": "Scheme abstract"}],
                id="summary",
                **row_limits,
            ),
            _slide_spec(layout="thank_you", title="Thank You", id="thanks"),
        ]
    return [
        _slide_spec(layout="cover", title="Cover", id="cover"),
        _slide_spec(
            layout="full_table",
            title=GLANCE_TITLE,
            sources=[{"type": "live_filters", "label": "Filtered projects"}],
            id="glance",
            **row_limits,
        ),
        _slide_spec(
            layout="kpi_photo",
            title="Project details",
            sources=[{"type": "live_filters", "label": "Filtered projects"}],
            kpi_left=REVIEW_TEMPLATE["kpi_left"],
            kpi_right=REVIEW_TEMPLATE["kpi_right"],
            id="kpi",
        ),
        _slide_spec(layout="thank_you", title="Thank You", id="thanks"),
    ]


def _default_settings(template_key="custom_deck"):
    design = REVIEW_TEMPLATE
    return {
        "title": "",
        "subtitle": "",
        "design_template": design["key"],
        "cover_layout": "centered",
        "logo_data_url": "",
        "logo_name": "",
        "logo_height_in": design["logo_height_in"],
        "slide_count": 0,
        "max_projects": MAX_FLAGSHIP_PROJECTS,
        "theme": dict(design["theme"]),
        "default_columns": list(design["default_columns"]),
        "slides": _starter_slides(template_key),
        # legacy flags kept for older presets
        "include_cover": True,
        "include_thank_you": True,
        "include_summary": True,
        "include_project_kpi": template_key == "flagship_review",
        "rows_per_table_slide": MIN_TABLE_ROWS,
        "max_slides": 0,
        "glance_columns": list(DEFAULT_GLANCE_KEYS),
        "kpi_left": list(DEFAULT_KPI_LEFT),
        "kpi_right": list(DEFAULT_KPI_RIGHT),
    }


def _migrate_legacy_settings(data, template_key):
    """Convert Phase-1 include_* flags into slide list when slides are missing."""
    if isinstance(data.get("slides"), list) and data["slides"]:
        return data
    slides = []
    if data.get("include_cover", True):
        slides.append(_slide_spec(layout="cover", title="Cover", id="cover"))
    if template_key == "scheme_abstract" or data.get("include_summary", True):
        source = (
            "scheme_abstract"
            if template_key == "scheme_abstract"
            else "live_filters"
        )
        slides.append(
            _slide_spec(
                layout="full_table",
                title="Project — At a glance",
                sources=[{"type": source}],
                rows_limit=data.get("rows_per_table_slide", MIN_TABLE_ROWS),
                id="summary",
            )
        )
    if template_key == "flagship_review" and data.get("include_project_kpi", True):
        slides.append(
            _slide_spec(
                layout="kpi_stack",
                title="Project details",
                sources=[{"type": "live_filters"}],
                kpi_left=data.get("kpi_left"),
                kpi_right=data.get("kpi_right"),
                id="kpi",
            )
        )
    if data.get("include_thank_you", True):
        slides.append(_slide_spec(layout="thank_you", title="Thank You", id="thanks"))
    data = dict(data)
    data["slides"] = slides
    return data


def _resize_slides(slides, slide_count, row_limits=None):
    if not slide_count:
        return slides
    slides = list(slides)
    while len(slides) < slide_count:
        slides.append(
            _slide_spec(
                layout="full_table",
                title=f"Report {len(slides)}",
                sources=[{"type": "live_filters"}],
                **(row_limits or {}),
            )
        )
    return slides[:slide_count]


def _design_row_limits(design_key):
    """``_slide_spec`` row defaults of a design that doesn't use the usual 7-15 rows."""
    design = next((item for item in DESIGN_TEMPLATES if item["key"] == design_key), {})
    if "min_rows" not in design:
        return {}
    return {"rows_limit": design["rows_limit"], "min_rows": design["min_rows"]}


def normalize_settings(raw, template_key):
    template_key = str(template_key or "custom_deck").strip()
    if template_key not in TEMPLATE_KEYS:
        template_key = "custom_deck"
    defaults = _default_settings(template_key)
    data = raw if isinstance(raw, dict) else {}
    sent_slides = bool(data.get("slides"))
    data = _migrate_legacy_settings(data, template_key)
    title = str(data.get("title") or "").strip()
    if len(title) > 200:
        raise ValueError("Deck title must be 200 characters or fewer.")
    subtitle = str(data.get("subtitle") or "").strip()
    if len(subtitle) > 240:
        raise ValueError("Subtitle must be 240 characters or fewer.")
    design_key = str(data.get("design_template") or defaults["design_template"]).strip()
    if design_key not in {item["key"] for item in DESIGN_TEMPLATES}:
        design_key = defaults["design_template"]
    cover_layout = str(data.get("cover_layout") or "centered").strip()
    if cover_layout not in {item["key"] for item in COVER_LAYOUTS}:
        cover_layout = "centered"
    row_limits = _design_row_limits(design_key)
    slides = [_slide_spec(item, **row_limits) for item in (data.get("slides") or [])[:MAX_SLIDES]]
    if not slides:
        slides = _starter_slides(template_key)
    slide_count = _clamp_int(data.get("slide_count"), 0, 0, MAX_SLIDES)
    slides = _resize_slides(slides, slide_count, row_limits)
    if row_limits and not sent_slides:
        # Starter and legacy slides were built with the standard default.
        for slide in slides:
            slide["rows_limit"] = row_limits["rows_limit"]
    enabled = [item for item in slides if item.get("enabled")]
    if not enabled:
        raise ValueError("Enable at least one slide.")
    theme = _theme_for(design_key, data.get("theme"))
    return {
        "title": title,
        "subtitle": subtitle,
        "design_template": design_key,
        "cover_layout": cover_layout,
        "logo_data_url": _normalize_logo(data.get("logo_data_url")),
        "logo_name": str(data.get("logo_name") or "").strip()[:120],
        "logo_height_in": _clamp_float(
            data.get("logo_height_in"),
            DEFAULT_LOGO_HEIGHT_IN,
            MIN_LOGO_HEIGHT_IN,
            MAX_LOGO_HEIGHT_IN,
        ),
        "slide_count": slide_count or len(slides),
        "max_projects": _clamp_int(
            data.get("max_projects"), defaults["max_projects"], 1, MAX_FLAGSHIP_PROJECTS
        ),
        "theme": theme,
        "default_columns": _ordered_keys(
            data.get("default_columns") or data.get("glance_columns"),
            GLANCE_COLUMNS,
            DEFAULT_GLANCE_KEYS,
        ),
        "slides": slides,
    }


def presentation_meta(request=None):
    interactive_presets = []
    if request is not None:
        from .interactive import serialize_preset
        from .models import InteractivePreset
        from .preset_sharing import visible_presets

        rows = visible_presets(
            InteractivePreset.objects.select_related("created_by"), request.user
        )
        for row in rows[:200]:
            item = serialize_preset(row)
            interactive_presets.append(
                {
                    "id": item["id"],
                    "title": item["title"],
                    "sheet_by_label": item.get("sheet_by_label") or "",
                    "column_count": item.get("column_count") or 0,
                    "filter_count": item.get("filter_count") or 0,
                }
            )
    from .software_settings import presentation_default_logo

    default_logo = presentation_default_logo()
    settings = _default_settings("custom_deck")
    if default_logo.get("logo_set"):
        settings["logo_data_url"] = default_logo["logo_data_url"]
        settings["logo_name"] = default_logo["logo_name"]
    return {
        "templates": TEMPLATES,
        # The page starts on the first design, so the review design leads the list.
        "design_templates": [
            REVIEW_TEMPLATE,
            *(item for item in DESIGN_TEMPLATES if item is not REVIEW_TEMPLATE),
        ],
        "cover_layouts": COVER_LAYOUTS,
        "slide_layouts": SLIDE_LAYOUTS,
        "content_sources": CONTENT_SOURCES,
        "interactive_presets": interactive_presets,
        "default_logo": {
            "logo_data_url": default_logo.get("logo_data_url") or "",
            "logo_name": default_logo.get("logo_name") or "",
            "logo_set": bool(default_logo.get("logo_set")),
        },
        "defaults": {
            "template": "custom_deck",
            "title": "",
            "settings": settings,
        },
        "limits": {
            "max_flagship_projects": MAX_FLAGSHIP_PROJECTS,
            "max_table_rows": MAX_TABLE_ROWS,
            "min_table_rows": MIN_TABLE_ROWS,
            "max_slides": MAX_SLIDES,
            "max_logo_bytes": MAX_LOGO_BYTES,
            "max_photos_per_slide": MAX_PHOTOS_PER_SLIDE,
            "max_selected_photos": MAX_SELECTED_PHOTOS,
            "min_logo_height_in": MIN_LOGO_HEIGHT_IN,
            "max_logo_height_in": MAX_LOGO_HEIGHT_IN,
        },
        "glance_columns": [
            {"key": key, "label": label, "group": GLANCE_GROUPS.get(key, "details")}
            for key, label in GLANCE_COLUMNS
        ],
        "kpi_fields": [
            {"key": key, "label": label, "kind": kind} for key, label, kind in KPI_FIELDS
        ],
        "columns": _column_catalog(),
        "filter_ops": {"number": FILTER_OPS, "date": FILTER_OPS, "text": TEXT_MATCH_OPS},
    }


def _scheme_summary_rows(rows):
    by_scheme = defaultdict(list)
    for row in rows:
        by_scheme[_cell(row, "fund") or "Unassigned"].append(row)
    out = []
    totals = {key: 0 for key in BUCKET_KEYS}
    total_approved = 0
    total_cost = Decimal("0")
    for index, name in enumerate(sorted(by_scheme, key=lambda item: item.lower()), 1):
        items = by_scheme[name]
        buckets = {key: 0 for key in BUCKET_KEYS}
        cost = Decimal("0")
        for item in items:
            buckets[bucket_key(_cell(item, "status"))] += 1
            amount = _money_value(item.get("aa_amount"))
            if amount is not None:
                cost += amount
        approved = len(items)
        unit = (cost / approved) if approved else None
        out.append(
            [
                str(index),
                name,
                str(approved),
                _fmt_money(cost),
                _fmt_money(unit),
                *[str(buckets[key]) for key in BUCKET_KEYS],
            ]
        )
        total_approved += approved
        total_cost += cost
        for key in BUCKET_KEYS:
            totals[key] += buckets[key]
    if out:
        unit = (total_cost / total_approved) if total_approved else None
        out.append(
            [
                "",
                "Total",
                str(total_approved),
                _fmt_money(total_cost),
                _fmt_money(unit),
                *[str(totals[key]) for key in BUCKET_KEYS],
            ]
        )
    return out


def _field_value(row, key, kind="text"):
    if kind == "date":
        return _display_date(row.get(key)) or BLANK
    return _cell(row, key) or BLANK


def _glance_table(rows, column_keys):
    lookup = {key: label for key, label in GLANCE_COLUMNS}
    kinds = {key: "date" for key in GLANCE_DATE_KEYS}
    headers = [lookup.get(key, key) for key in column_keys]
    body = []
    for index, row in enumerate(rows, 1):
        cells = []
        for key in column_keys:
            if key == "sl_no":
                cells.append(str(index))
            else:
                cells.append(_field_value(row, key, kinds.get(key, "text")))
        body.append(cells)
    return headers, body


def _interactive_table(preview, column_keys=None):
    columns = preview.get("columns") or []
    if column_keys:
        allowed = {col["key"]: col["label"] for col in columns}
        headers = []
        keys = []
        for key in column_keys:
            if key in allowed:
                keys.append(key)
                headers.append(allowed[key])
        if not keys:
            keys = [col["key"] for col in columns]
            headers = [col["label"] for col in columns]
    else:
        keys = [col["key"] for col in columns]
        headers = [col["label"] for col in columns]
    body = []
    for row in preview.get("rows") or []:
        body.append([_cell(row, key) or BLANK for key in keys])
    return headers, body, preview.get("rows") or [], keys


def _resolve_source_table(
    source, as_on_date, live_filters, request, default_columns, live_rows=None
):
    """``live_rows`` is the already-filtered register; pass it to skip re-querying."""
    stype = source.get("type") or "live_filters"
    label = source.get("label") or ""
    columns = source.get("columns") or default_columns
    if stype != "interactive_preset" and live_rows is None:
        live_rows, _ = _filtered_rows(as_on_date, live_filters, request)
    if stype == "scheme_abstract":
        rows = live_rows
        return {
            "label": label or "Scheme abstract",
            "headers": ABSTRACT_HEADERS,
            "rows": _scheme_summary_rows(rows),
            "projects": rows,
        }
    if stype == "interactive_preset":
        from .models import InteractivePreset
        from .preset_sharing import visible_presets

        # A private preset looks exactly like a missing one; no request means no user.
        user = getattr(request, "user", None)
        preset = None
        if user is not None:
            preset = (
                visible_presets(InteractivePreset.objects.all(), user)
                .filter(pk=source.get("preset_id"))
                .first()
            )
        if preset is None:
            return {
                "label": label or "Interactive report",
                "headers": ["Message"],
                "rows": [["Saved Interactive report not found."]],
                "projects": [],
            }
        preview = build_interactive_preview(
            preset.sheet_by,
            preset.columns or [],
            as_on_date,
            preset.setup_filters,
            request,
        )
        headers, body, projects, keys = _interactive_table(preview, columns or None)
        return {
            "label": label or preset.title,
            "headers": headers,
            "keys": keys,
            "rows": body,
            "projects": projects,
        }
    rows = live_rows
    headers, body = _glance_table(rows, columns)
    return {
        "label": label or "Filtered projects",
        "headers": headers,
        "keys": list(columns),
        "rows": body,
        "projects": rows,
    }


def _chunk_rows(rows, size):
    if not rows:
        return [[]]
    return [rows[index : index + size] for index in range(0, len(rows), size)]


def _column_groups(keys):
    """Category id per column, so related columns stay together when a table is split."""
    groups = [None] * len(keys)
    for start, end, category, _label in category_runs(keys):
        for index in range(start, end + 1):
            groups[index] = category
    return groups


def _row_labels(table, keys, rows):
    """Project name per row for continuation identifiers ("" when unknown)."""
    projects = table.get("projects") or []
    if not keys or len(projects) != len(rows):
        return []
    return [_cell(project, "project_name") if isinstance(project, dict) else "" for project in projects]


def _plan_for(table, headers, keys, rows, font_size, max_rows, profile, has_band=False):
    return plan_table(
        headers,
        rows,
        font_size=font_size,
        max_rows=max_rows,
        pinned=[index for index, key in enumerate(keys) if key in PINNED_TABLE_KEYS],
        groups=_column_groups(keys) if keys else None,
        sl_col=keys.index("sl_no") if "sl_no" in keys else None,
        name_col=keys.index("project_name") if "project_name" in keys else None,
        row_labels=_row_labels(table, keys, rows),
        has_band=has_band,
        profile=profile,
    )


def _full_table_slides(table, headers, keys, title, spec, options):
    """Table slides sized to their content: font, column widths and parts, and row pages
    are measured once here, so the preview and the PowerPoint show the same slides."""
    rows = table.get("rows") or []
    review = is_review(options)
    has_band = not review and bool(keys) and bool(_category_band(keys))
    plan = _plan_for(
        table,
        headers,
        keys,
        rows,
        int(options["theme"].get("body_font_size") or 11),
        spec["rows_limit"],
        TIMES_PROFILE if review else CALIBRI_PROFILE,
        has_band,
    )
    projects = table.get("projects") or []
    slides = []
    for page in plan.pages:
        parts = plan.parts if page.rows else plan.parts[:1]
        for part_no, part in enumerate(parts):
            page_keys = [keys[index] for index in part.columns] if keys else []
            slide = {
                "type": "table",
                "title": f"{title} (contd.)" if part_no or page.continued else title,
                "categories": _category_band(page_keys) if has_band else [],
                "note": "" if page.rows else "No rows for this report source.",
                **plan.render(page, part),
                **_slide_chrome(spec),
            }
            if review:
                stretch_rows(slide)
                if len(projects) == len(rows):
                    slide["link_cells"] = table_links(slide, page_keys, projects)
            slides.append(slide)
    return slides


def _review_side(table, spec, options):
    """Measured views of one side of a two-column slide; each view fills one slide."""
    headers = table.get("headers") or []
    if not headers:
        return []
    keys = table.get("keys") or []
    if len(keys) != len(headers):
        keys = []
    size = max(int(options["theme"].get("body_font_size") or 12) - 1, 8)
    rows = table.get("rows") or []
    plan = _plan_for(table, headers, keys, rows, size, spec["rows_limit"], HALF_PROFILE)
    views = []
    for page in plan.pages:
        for part in plan.parts if page.rows else plan.parts[:1]:
            views.append(stretch_rows(plan.render(page, part), HALF_PROFILE))
    return views


def _review_two_column(left, right, spec, options):
    sides = (
        ("left", left, _review_side(left, spec, options), "Report A"),
        ("right", right, _review_side(right, spec, options), "Report B"),
    )
    slides = []
    for index in range(max(len(sides[0][2]), len(sides[1][2]), 1)):
        slide = {"type": "two_column", "title": spec.get("title") or "Reports"}
        for name, table, views, fallback in sides:
            view = views[index] if index < len(views) else {"headers": [], "rows": []}
            slide[name] = {"label": table.get("label") or fallback, **view}
        slides.append({**slide, **_slide_chrome(spec)})
    return slides


def _category_band(keys):
    """[{label, color, span}] for the category row above a table header; [] when none."""
    from .views import CATEGORY_COLORS, SHOW_CATEGORY_BAND

    if not SHOW_CATEGORY_BAND:
        return []
    runs = category_runs(keys)
    if not any(category for _start, _end, category, _label in runs):
        return []
    return [
        {
            "label": label,
            "color": CATEGORY_COLORS.get(category, "FFFFFF") if category else "FFFFFF",
            "span": end - start + 1,
        }
        for start, end, category, label in runs
    ]


def _kpi_pairs(row, keys, review=False):
    lookup = {key: (label, kind) for key, label, kind in KPI_FIELDS}
    pairs = []
    for key in keys:
        meta = lookup.get(key)
        if not meta:
            continue
        label, kind = meta
        value = _field_value(row, key, kind)
        pairs.append(list(review_kpi(key, label, kind, value)) if review else [label, value])
    return pairs


def _project_consultants(project_ids):
    """{(project id, consultant type): [names]}, latest appointment first."""
    from .models import ProjectConsultant

    names = {}
    rows = (
        ProjectConsultant.objects.filter(
            project_id__in=project_ids,
            consultant_type__name__in=KPI_CONSULTANTS.values(),
        )
        .order_by("-date_of_appointment", "-id")
        .values_list("project_id", "consultant_type__name", "consultant__name")
    )
    for project_id, type_name, name in rows:
        names.setdefault((project_id, type_name), []).append(name)
    return names


def _with_kpi_extras(projects, keys, review=False):
    """Project rows plus any joined KPI fields ``keys`` asks for; unchanged when it asks for none."""
    wanted = KPI_DERIVED.intersection(keys)
    if not wanted:
        return projects
    consultants = {}
    if wanted.intersection(KPI_CONSULTANTS):
        consultants = _project_consultants([row.get("id") for row in projects if row.get("id")])
    date_text = review_date if review else _display_date
    amount_text = amount_display if review else str

    def joined(row, amount_key, date_key):
        parts = (amount_text(_cell(row, amount_key)), date_text(row.get(date_key)))
        return " / ".join(part for part in parts if part)

    rows = []
    for row in projects:
        item = dict(row)
        item["aa_with_date"] = joined(row, "aa_amount", "aa_date")
        item["estimate_nit"] = joined(row, "boq_amount", "nit_date")
        # The date the extension runs to; a project without one keeps its Yes/No answer.
        eot_date = row.get("supp_extension_till") or row.get("eot_expected_completion")
        item["eot_granted"] = date_text(eot_date) or _cell(row, "eot_granted")
        for key, type_name in KPI_CONSULTANTS.items():
            item[key] = ", ".join(consultants.get((row.get("id"), type_name), []))
        rows.append(item)
    return rows


def _cover_slide(title, subtitle, options):
    return {
        "type": "cover",
        "layout": options.get("cover_layout") or "centered",
        "title": title,
        "subtitle": subtitle,
        "logo_data_url": options.get("logo_data_url") or "",
    }


def build_presentation_preview(
    template_key,
    title="",
    as_on_date=None,
    setup_filters=None,
    settings=None,
    request=None,
):
    template_key = str(template_key or "custom_deck").strip()
    if template_key not in TEMPLATE_KEYS:
        template_key = "custom_deck"
    options = normalize_settings(settings, template_key)
    if title and not options["title"]:
        options["title"] = str(title).strip()
    live_filters = _normalize_setup_filters(setup_filters)
    as_on = _as_on_label(as_on_date)
    deck_title = options["title"] or next(
        (item["name"] for item in TEMPLATES if item["key"] == template_key),
        "Presentation",
    )
    review = is_review(options)
    if review:
        date_line = timezone.localdate().strftime("%d-%m-%Y")  # the day the deck is generated
    else:
        date_line = f"As on {as_on}" if as_on else "Live register"
    subtitle = options["subtitle"] or date_line
    slides = []
    too_many = False
    message = ""
    unfit_projects = []
    matched_rows, _filters = _filtered_rows(as_on_date, live_filters, request)

    for spec in options["slides"]:
        if not spec.get("enabled"):
            continue
        layout = spec["layout"]
        if layout == "cover":
            slides.append({**_cover_slide(deck_title, subtitle, options), **_slide_chrome(spec)})
            continue
        if layout == "thank_you":
            slides.append(
                {
                    "type": "cover",
                    "layout": options.get("cover_layout") or "centered",
                    "title": spec.get("title") or "Thank You",
                    "subtitle": deck_title,
                    "logo_data_url": spec.get("logo_data_url")
                    or options.get("logo_data_url")
                    or "",
                    **_slide_chrome(spec),
                    **(
                        {"role": "thank_you", "own_logo": bool(spec.get("logo_data_url"))}
                        if review
                        else {}
                    ),
                }
            )
            continue
        if layout == "section":
            slides.append(
                {
                    "type": "section",
                    "title": spec.get("title") or "Section",
                    **_slide_chrome(spec),
                }
            )
            continue

        if layout == "progress_images":
            photos = _photos_for_slide_spec(spec, matched_rows, request)
            per = spec.get("photos_per_slide") or 4
            chunks = _chunk_rows(photos, per) if photos else [[]]
            for chunk in chunks:
                slides.append(
                    {
                        "type": "photos",
                        "title": spec.get("title") or "Progress photos",
                        "images": chunk,
                        "note": ""
                        if chunk
                        else "No progress photos match this slide’s selection or filters.",
                        **_slide_chrome(spec),
                    }
                )
            continue

        sources = spec.get("sources") or []
        tables = [
            _resolve_source_table(
                source,
                as_on_date,
                live_filters,
                request,
                options["default_columns"],
                live_rows=matched_rows,
            )
            for source in sources
        ]
        if review:
            tables = [
                review_table(table, REVIEW_DATE_KEYS, REVIEW_MONEY_KEYS, REVIEW_PERCENT_KEYS)
                for table in tables
            ]

        if layout in {"kpi_stack", "kpi_photo"}:
            projects = tables[0]["projects"] if tables else []
            limit = options["max_projects"]
            if len(projects) > limit:
                too_many = True
                advice = (
                    "Narrow filters or raise the limit."
                    if limit < MAX_FLAGSHIP_PROJECTS
                    else "Narrow filters or disable this slide."
                )
                message = (
                    f"KPI cards need {len(projects)} projects but Max projects is "
                    f"{limit}. {advice}"
                )
                break
            photos_by_project = {}
            if layout == "kpi_photo":
                project_ids = [row.get("id") for row in projects if row.get("id")]
                photos_by_project = _latest_project_photos(project_ids, request)
                for photo in _load_photos_by_ids(spec.get("photo_ids") or [], request):
                    project_id = photo.get("project_id")
                    if project_id in project_ids:
                        photos_by_project[project_id] = photo
            kpi_keys = [*spec["kpi_left"], *spec["kpi_right"]]
            for row in _with_kpi_extras(projects, kpi_keys, review):
                name_parts = (_cell(row, "project_name"), _cell(row, "district"))
                name = ", ".join(part for part in name_parts if part) or "Project"
                slide = {
                    "type": "kpi",
                    "variant": "photo" if layout == "kpi_photo" else "stack",
                    "title": name,
                    "left": _kpi_pairs(row, spec["kpi_left"], review),
                    "right": _kpi_pairs(row, spec["kpi_right"], review),
                    "photo": photos_by_project.get(row.get("id")),
                    **_slide_chrome(spec),
                }
                if review:
                    slide["project_id"] = row.get("id")
                    slide["fit"] = fit_kpi(
                        name,
                        slide["left"],
                        slide["right"],
                        photo_area=slide["variant"] == "photo",
                        title_size=options["theme"]["title_font_size"],
                        link_label=slide["link_label"] or "Back to top",
                    )
                    if not slide["fit"]["fits"]:
                        unfit_projects.append(name)
                slides.append(slide)
            continue

        if layout == "two_column":
            left = tables[0] if tables else {"label": "", "headers": [], "rows": []}
            right = (
                tables[1]
                if len(tables) > 1
                else {"label": "", "headers": [], "rows": []}
            )
            if review:
                slides.extend(_review_two_column(left, right, spec, options))
                continue
            left_chunks = _chunk_rows(left["rows"], spec["rows_limit"])
            right_chunks = _chunk_rows(right["rows"], spec["rows_limit"])
            pages = max(len(left_chunks), len(right_chunks), 1)
            for index in range(pages):
                slides.append(
                    {
                        "type": "two_column",
                        "title": spec.get("title") or "Reports",
                        "left": {
                            "label": left.get("label") or "Report A",
                            "headers": left.get("headers") or [],
                            "rows": left_chunks[index]
                            if index < len(left_chunks)
                            else [],
                        },
                        "right": {
                            "label": right.get("label") or "Report B",
                            "headers": right.get("headers") or [],
                            "rows": right_chunks[index]
                            if index < len(right_chunks)
                            else [],
                        },
                        **_slide_chrome(spec),
                    }
                )
            continue

        # full_table
        table = tables[0] if tables else {"label": "", "headers": [], "rows": []}
        headers = table.get("headers") or []
        keys = table.get("keys") or []
        if len(keys) != len(headers):
            keys = []
        title = spec.get("title") or table.get("label") or "Report"
        slides.extend(_full_table_slides(table, headers, keys, title, spec, options))

    if unfit_projects and not too_many:
        too_many = True
        message = kpi_overflow_message(unfit_projects)

    first_index = {}
    for index, slide in enumerate(slides):
        source_id = slide.get("source_id")
        if source_id and source_id not in first_index:
            first_index[source_id] = index
    for slide in slides:
        target = first_index.get(slide.get("link_target_id") or "")
        slide["link_slide_index"] = target
        if target is None:
            slide["link_label"] = ""

    return {
        "template": template_key,
        "template_name": next(
            (item["name"] for item in TEMPLATES if item["key"] == template_key),
            template_key,
        ),
        "title": deck_title,
        "as_on_date": as_on,
        "row_count": len(matched_rows),
        "slides": slides,
        "too_many": too_many,
        "message": message,
        "setup_filters": live_filters,
        "settings": {
            **options,
            "logo_data_url": "[set]" if options.get("logo_data_url") else "",
        },
        "how": (
            f"{len(matched_rows)} project{'s' if len(matched_rows) != 1 else ''} match "
            f"the live filters. {len(slides)} generated slide"
            f"{'s' if len(slides) != 1 else ''} from {sum(1 for s in options['slides'] if s.get('enabled'))} "
            "configured slide(s)."
        ),
    }


def _set_run(paragraph, text, *, size=18, bold=False, color=None):
    paragraph.clear()
    run = paragraph.add_run()
    run.text = text or ""
    run.font.size = Pt(size)
    run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color
    return run


def _estimate_wrapped_lines(text, width_in, size_pt):
    content = str(text or "").strip()
    if not content:
        return 1
    # Average glyph width ≈ 0.55em for title/body fonts used in decks.
    chars_per_line = max(6, int((width_in * 72) / max(size_pt * 0.55, 1)))
    lines = 0
    for part in content.splitlines() or [""]:
        chunk = part.strip() or " "
        lines += max(1, (len(chunk) + chars_per_line - 1) // chars_per_line)
    return lines


def _fit_font_size(text, width_in, height_in, max_size, min_size=10):
    size = int(max_size or 18)
    floor = int(min_size or 10)
    while size > floor:
        line_height = (size / 72.0) * 1.28
        lines_avail = max(1, int(height_in / max(line_height, 0.12)))
        if _estimate_wrapped_lines(text, width_in, size) <= lines_avail:
            return size
        size -= 1
    return floor


def _write_fitted_textbox(
    slide,
    left,
    top,
    width,
    height,
    text,
    *,
    max_size,
    min_size=10,
    bold=False,
    color=None,
    align=None,
):
    box = slide.shapes.add_textbox(
        Inches(left), Inches(top), Inches(width), Inches(height)
    )
    tf = box.text_frame
    tf.word_wrap = True
    size = _fit_font_size(text or "", width, height, max_size, min_size)
    paragraph = tf.paragraphs[0]
    if align is not None:
        paragraph.alignment = align
    _set_run(paragraph, text or "", size=size, bold=bold, color=color)
    return box, size


def _logo_stream(data_url):
    match = DATA_URL_RE.match(data_url or "")
    if not match:
        return None
    try:
        payload = base64.b64decode(match.group(2))
    except Exception:
        return None
    return _pptx_safe_image(payload)


def _pptx_safe_image(payload):
    """Return image bytes python-pptx can embed; e.g. WebP is re-encoded as PNG (keeps transparency)."""
    try:
        with Image.open(BytesIO(payload)) as image:
            if image.format in PPTX_IMAGE_FORMATS:
                return BytesIO(payload)
            if image.mode not in ("RGB", "RGBA", "L", "LA", "P"):
                image = image.convert("RGBA")
            converted = BytesIO()
            image.save(converted, format="PNG")
    except Exception:
        # Unreadable image: skip the logo rather than failing the whole export.
        return None
    converted.seek(0)
    return converted


def _add_picture_centered(slide, stream, top_in, height_in, slide_width_in=13.333):
    """Place a picture at a fixed height, then shift left so it stays horizontally centered."""
    if stream is None:
        return None
    stream.seek(0)
    picture = slide.shapes.add_picture(
        stream, Inches(0), Inches(top_in), height=Inches(height_in)
    )
    picture.left = int((Inches(slide_width_in) - picture.width) / 2)
    return picture


def _add_picture_right(slide, stream, top_in, height_in, right_margin_in=0.45, slide_width_in=13.333):
    if stream is None:
        return None
    stream.seek(0)
    picture = slide.shapes.add_picture(
        stream, Inches(0), Inches(top_in), height=Inches(height_in)
    )
    picture.left = int(Inches(slide_width_in) - picture.width - Inches(right_margin_in))
    return picture


def _fill_category_band(table, band, body_size):
    """Row 0: one merged, coloured cell per category run (see ``_category_band``)."""
    color = RGBColor(0x1F, 0x4E, 0x79)
    col = 0
    for item in band:
        span = max(int(item.get("span") or 1), 1)
        cell = table.cell(0, col)
        if span > 1:
            cell.merge(table.cell(0, col + span - 1))
        cell.text = str(item.get("label") or "").upper()
        cell.fill.solid()
        cell.fill.fore_color.rgb = _hex_to_rgb(f"#{item.get('color') or 'FFFFFF'}", "#FFFFFF")
        for paragraph in cell.text_frame.paragraphs:
            paragraph.alignment = PP_ALIGN.CENTER
            for run in paragraph.runs:
                run.font.bold = True
                run.font.size = Pt(max(body_size - 1, 8))
                run.font.color.rgb = color
        col += span


def _pad_cell(cell, margins):
    """Explicit padding, top-anchored, matching what the table layout measured.

    Same tcPr attributes as ``cell.margin_*`` / ``vertical_anchor``, set in one pass because
    big decks have thousands of cells. Table cells always wrap their text.
    """
    if not margins:
        return
    x, y = (str(int(Inches(value))) for value in margins)
    tc_pr = cell._tc.get_or_add_tcPr()
    for name, value in (("marL", x), ("marR", x), ("marT", y), ("marB", y), ("anchor", "t")):
        tc_pr.set(name, value)


def _fill_table(table, headers, rows, theme, body_size, band=None, margins=None):
    header_bg = _hex_to_rgb(theme["table_header_color"], "#1A365D")
    header_fg = _hex_to_rgb(theme["table_header_text_color"], "#FFFFFF")
    text = _hex_to_rgb(theme["text_color"], "#1A202C")
    offset = 0
    if band:
        _fill_category_band(table, band, body_size)
        offset = 1
    for col, header in enumerate(headers):
        cell = table.cell(offset, col)
        cell.text = header
        for paragraph in cell.text_frame.paragraphs:
            for run in paragraph.runs:
                run.font.bold = True
                run.font.size = Pt(max(body_size - 1, 8))
                run.font.color.rgb = header_fg
        _pad_cell(cell, margins)
        cell.fill.solid()
        cell.fill.fore_color.rgb = header_bg
    for r_index, row in enumerate(rows, 1 + offset):
        for c_index, value in enumerate(row):
            cell = table.cell(r_index, c_index)
            cell.text = str(value)
            for paragraph in cell.text_frame.paragraphs:
                for run in paragraph.runs:
                    run.font.size = Pt(body_size)
                    run.font.color.rgb = text
            _pad_cell(cell, margins)


def _add_title(slide, text, theme, top=0.28, width=12.4):
    title = str(text or "")
    max_size = int(theme.get("title_font_size") or 28)
    height = 0.95 if len(title) > 42 else 0.6
    _write_fitted_textbox(
        slide,
        0.45,
        top,
        width,
        height,
        title,
        max_size=max_size,
        min_size=12,
        bold=True,
        color=_hex_to_rgb(theme["title_color"], "#1A365D"),
        align=PP_ALIGN.LEFT,
    )


def _style_kpi_cell(cell, text, *, size, color, bold=False, align=PP_ALIGN.LEFT, fill=None):
    cell.text = str(text or "")
    if fill is not None:
        cell.fill.solid()
        cell.fill.fore_color.rgb = fill
    for paragraph in cell.text_frame.paragraphs:
        paragraph.alignment = align
        for run in paragraph.runs:
            run.font.size = Pt(size)
            run.font.bold = bold
            run.font.color.rgb = color


def _add_kpi_table(slide, pairs, left, top, width, height, theme):
    body = pairs or [["", BLANK]]
    table = slide.shapes.add_table(
        len(body) + 1, 2, Inches(left), Inches(top), Inches(width), Inches(height)
    ).table
    table.columns[0].width = Inches(width * 0.46)
    table.columns[1].width = Inches(width * 0.54)
    header_fill = RGBColor(0xD6, 0xE6, 0xF5)
    value_fill = RGBColor(0xEE, 0xF4, 0xFB)
    header_color = _hex_to_rgb(theme["title_color"], "#1A365D")
    text = _hex_to_rgb(theme["text_color"], "#1A202C")
    size = int(theme.get("body_font_size") or 11) + 1
    _style_kpi_cell(
        table.cell(0, 0),
        "Indicator",
        size=size,
        color=header_color,
        bold=True,
        align=PP_ALIGN.CENTER,
        fill=header_fill,
    )
    _style_kpi_cell(
        table.cell(0, 1),
        "Status / Remarks",
        size=size,
        color=header_color,
        bold=True,
        align=PP_ALIGN.CENTER,
        fill=header_fill,
    )
    for index, (label, value) in enumerate(body, start=1):
        _style_kpi_cell(
            table.cell(index, 0),
            label,
            size=size,
            color=header_color,
            bold=True,
        )
        _style_kpi_cell(
            table.cell(index, 1),
            value,
            size=size,
            color=text,
            align=PP_ALIGN.RIGHT,
            fill=value_fill,
        )


def _render_cover(slide, slide_data, theme, options):
    layout = slide_data.get("layout") or options.get("cover_layout") or "centered"
    logo = _logo_stream(slide_data.get("logo_data_url") or options.get("logo_data_url"))
    logo_h = _clamp_float(
        options.get("logo_height_in"),
        DEFAULT_LOGO_HEIGHT_IN,
        MIN_LOGO_HEIGHT_IN,
        MAX_LOGO_HEIGHT_IN,
    )
    title_text = slide_data.get("title") or ""
    subtitle_text = slide_data.get("subtitle") or ""
    title_color = _hex_to_rgb(theme["title_color"], "#1A365D")
    text_color = _hex_to_rgb(theme["text_color"], "#4A5568")
    accent = _hex_to_rgb(theme["accent_color"], "#2B6CB0")
    cover_size = int(theme.get("cover_title_size") or 32)
    as_on_size = int(theme.get("as_on_font_size") or 16)

    if layout == "banner":
        bar = slide.shapes.add_shape(
            1, Inches(0), Inches(0), Inches(13.333), Inches(1.85)
        )
        bar.fill.solid()
        bar.fill.fore_color.rgb = accent
        bar.line.fill.background()
        _write_fitted_textbox(
            slide,
            0.7,
            0.35,
            11.9,
            1.25,
            title_text,
            max_size=cover_size,
            min_size=14,
            bold=True,
            color=RGBColor(0xFF, 0xFF, 0xFF),
            align=PP_ALIGN.LEFT,
        )
        if subtitle_text:
            _write_fitted_textbox(
                slide,
                0.7,
                2.2,
                11.9,
                0.85,
                subtitle_text,
                max_size=as_on_size,
                min_size=10,
                color=text_color,
                align=PP_ALIGN.LEFT,
            )
        if logo is not None:
            placed_h = min(logo_h, 3.2)
            _add_picture_right(
                slide,
                logo,
                max(2.4, 7.5 - placed_h - 0.25),
                placed_h,
            )
        return

    if layout == "logo_left":
        title_left = 0.7
        title_width = 11.9
        title_top = 2.35
        if logo is not None:
            placed_h = min(logo_h, 3.5)
            if placed_h <= 2.4:
                picture = slide.shapes.add_picture(
                    logo,
                    Inches(0.55),
                    Inches(max(0.7, 3.75 - placed_h / 2)),
                    height=Inches(placed_h),
                )
                # Push title clear of the actual rendered logo width.
                logo_right_in = (picture.left + picture.width) / 914400.0
                title_left = min(logo_right_in + 0.35, 6.5)
                title_width = 12.6 - title_left
                title_top = 2.2
            else:
                slide.shapes.add_picture(
                    logo, Inches(0.7), Inches(0.45), height=Inches(placed_h)
                )
                title_top = 0.45 + placed_h + 0.25
                title_left = 0.7
                title_width = 11.9
        title_height = min(2.2, max(0.9, 6.6 - title_top))
        _write_fitted_textbox(
            slide,
            title_left,
            title_top,
            title_width,
            title_height,
            title_text,
            max_size=cover_size,
            min_size=14,
            bold=True,
            color=title_color,
            align=PP_ALIGN.LEFT,
        )
        if subtitle_text:
            sub_top = title_top + min(title_height, 1.35) + 0.1
            if sub_top < 6.8:
                _write_fitted_textbox(
                    slide,
                    title_left,
                    sub_top,
                    title_width,
                    min(0.9, 7.2 - sub_top),
                    subtitle_text,
                    max_size=as_on_size,
                    min_size=10,
                    color=text_color,
                    align=PP_ALIGN.LEFT,
                )
        return

    title_top = 2.45
    if logo is not None:
        placed_h = min(logo_h, 3.5)
        logo_top = 0.35
        _add_picture_centered(slide, logo, logo_top, placed_h)
        title_top = logo_top + placed_h + 0.3
        if title_top > 4.6:
            title_top = 4.6
    title_height = min(2.0, max(0.9, 6.5 - title_top))
    _write_fitted_textbox(
        slide,
        0.8,
        title_top,
        11.7,
        title_height,
        title_text,
        max_size=cover_size,
        min_size=14,
        bold=True,
        color=title_color,
        align=PP_ALIGN.CENTER,
    )
    if subtitle_text:
        sub_top = title_top + min(title_height, 1.4) + 0.1
        if sub_top < 6.9:
            _write_fitted_textbox(
                slide,
                0.8,
                sub_top,
                11.7,
                min(0.95, 7.25 - sub_top),
                subtitle_text,
                max_size=as_on_size,
                min_size=10,
                color=text_color,
                align=PP_ALIGN.CENTER,
            )


def _render_photo_slide(slide, slide_data, theme):
    _add_title(
        slide,
        slide_data.get("title") or "Progress photos",
        theme,
        width=_title_width(slide_data),
    )
    images = slide_data.get("images") or []
    if slide_data.get("note") and not images:
        note = slide.shapes.add_textbox(
            Inches(0.7), Inches(3.2), Inches(11.9), Inches(0.5)
        )
        p = note.text_frame.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        _set_run(
            p,
            slide_data.get("note") or "",
            size=14,
            color=_hex_to_rgb(theme["text_color"], "#4A5568"),
        )
        return
    cells = _photo_grid(len(images))
    text_color = _hex_to_rgb(theme["text_color"], "#4A5568")
    for index, image in enumerate(images[: len(cells)]):
        left, top, width, height = cells[index]
        caption_h = 0.45
        pic_h = max(height - caption_h, 1.2)
        stream = _photo_stream(image.get("id"))
        if stream is not None:
            try:
                slide.shapes.add_picture(
                    stream, Inches(left), Inches(top), width=Inches(width), height=Inches(pic_h)
                )
            except Exception:
                pass
        caption_parts = [
            part
            for part in (
                image.get("project_name"),
                image.get("district"),
                image.get("report_date"),
                image.get("caption"),
            )
            if part
        ]
        if caption_parts:
            box = slide.shapes.add_textbox(
                Inches(left), Inches(top + pic_h + 0.05), Inches(width), Inches(caption_h)
            )
            _set_run(
                box.text_frame.paragraphs[0],
                " · ".join(caption_parts)[:160],
                size=9,
                color=text_color,
            )


def _link_run_to_slide(run, source_slide, target_slide):
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.oxml.ns import qn

    rel_id = source_slide.part.relate_to(target_slide.part, RT.SLIDE)
    r_pr = run._r.get_or_add_rPr()
    hlink = r_pr.makeelement(
        qn("a:hlinkClick"),
        {qn("r:id"): rel_id, "action": "ppaction://hlinksldjump"},
    )
    r_pr.append(hlink)


def _add_slide_link(slide, target_slide, label, theme):
    box = slide.shapes.add_textbox(Inches(9.7), Inches(0.22), Inches(3.2), Inches(0.4))
    paragraph = box.text_frame.paragraphs[0]
    paragraph.alignment = PP_ALIGN.RIGHT
    run = _set_run(
        paragraph,
        label,
        size=14,
        color=_hex_to_rgb(theme.get("accent_color"), "#2B6CB0"),
    )
    run.font.underline = True
    _link_run_to_slide(run, slide, target_slide)


def _title_width(slide_data):
    return 9.0 if slide_data.get("link_label") else 12.4


def _render_table_slide(slide, slide_data, theme, body_size):
    """Draw a measured table slide (see ``_full_table_slides``). Widths, heights and font size
    are applied as stored, never recalculated, so the file matches the preview."""
    headers = slide_data.get("headers") or []
    rows = slide_data.get("rows") or []
    size = int(slide_data.get("font_size") or body_size)
    muted = _hex_to_rgb(IDENTIFIER_COLOR, IDENTIFIER_COLOR)
    top = TABLE_TOP
    caption = slide_data.get("caption") or ""
    if caption:
        height = float(slide_data.get("caption_height") or 0.3)
        box = slide.shapes.add_textbox(
            Inches(TABLE_LEFT), Inches(top), Inches(TABLE_WIDTH), Inches(height)
        )
        frame = box.text_frame
        frame.word_wrap = True
        frame.margin_left = frame.margin_right = Inches(CELL_MARGIN_X)
        frame.margin_top = frame.margin_bottom = Inches(CELL_MARGIN_Y)
        _set_run(frame.paragraphs[0], caption, size=size, color=muted).font.italic = True
        top += height
    bottom = top
    if headers:
        band = slide_data.get("categories") or []
        body = rows or [[BLANK] * len(headers)]
        widths = slide_data.get("col_widths") or [TABLE_WIDTH / len(headers)] * len(headers)
        heights = [float(slide_data.get("header_height") or 0.4)]
        heights += [float(height) for height in slide_data.get("row_heights") or []]
        heights += [0.35] * (len(body) + 1 - len(heights))
        if band:
            heights.insert(0, float(slide_data.get("band_height") or 0.3))
        table = slide.shapes.add_table(
            len(heights),
            len(headers),
            Inches(TABLE_LEFT),
            Inches(top),
            Inches(sum(widths)),
            Inches(sum(heights)),
        ).table
        for col, width in enumerate(widths):
            table.columns[col].width = Inches(width)
        for index, height in enumerate(heights):
            table.rows[index].height = Inches(height)
        _fill_table(
            table,
            headers,
            body,
            theme,
            size,
            band=band,
            margins=(CELL_MARGIN_X, CELL_MARGIN_Y),
        )
        offset = 2 if band else 1
        for r_index, c_index in slide_data.get("identifier_cells") or []:
            for paragraph in table.cell(r_index + offset, c_index).text_frame.paragraphs:
                for run in paragraph.runs:
                    run.font.italic = True
                    run.font.color.rgb = muted
        bottom = top + sum(heights)
    if slide_data.get("note") and not rows:
        note = slide.shapes.add_textbox(
            Inches(0.55), Inches(bottom + 0.15), Inches(12), Inches(0.4)
        )
        _set_run(
            note.text_frame.paragraphs[0],
            slide_data.get("note") or "",
            size=body_size,
            color=_hex_to_rgb(theme["text_color"], "#4A5568"),
        )


def presentation_pptx_bytes(preview, settings=None):
    options = settings if isinstance(settings, dict) else preview.get("settings") or {}
    if is_review(preview.get("settings")):
        return render_deck(preview, options)
    theme = options.get("theme") or DESIGN_TEMPLATES[0]["theme"]
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]
    body_size = int(theme.get("body_font_size") or 11)

    built = []
    for slide_data in preview.get("slides") or []:
        slide = prs.slides.add_slide(blank)
        built.append((slide, slide_data))
        kind = slide_data.get("type")
        title_width = _title_width(slide_data)
        if kind in {"cover"}:
            _render_cover(slide, slide_data, theme, options)
            continue
        if kind == "section":
            _write_fitted_textbox(
                slide,
                0.8,
                2.6,
                11.7,
                2.2,
                slide_data.get("title") or "",
                max_size=theme.get("cover_title_size") or 32,
                min_size=16,
                bold=True,
                color=_hex_to_rgb(theme["title_color"], "#1A365D"),
                align=PP_ALIGN.CENTER,
            )
            continue
        if kind == "table":
            _add_title(
                slide, slide_data.get("title") or "Table", theme, width=title_width
            )
            _render_table_slide(slide, slide_data, theme, body_size)
            continue
        if kind == "two_column":
            _add_title(
                slide, slide_data.get("title") or "Reports", theme, width=title_width
            )
            for side, left in (("left", 0.35), ("right", 6.85)):
                block = slide_data.get(side) or {}
                label = slide.shapes.add_textbox(
                    Inches(left), Inches(1.05), Inches(6.0), Inches(0.35)
                )
                _set_run(
                    label.text_frame.paragraphs[0],
                    block.get("label") or side.title(),
                    size=body_size + 1,
                    bold=True,
                    color=_hex_to_rgb(theme["accent_color"], "#2B6CB0"),
                )
                headers = block.get("headers") or []
                rows = block.get("rows") or []
                if headers:
                    table = slide.shapes.add_table(
                        max(len(rows), 1) + 1,
                        len(headers),
                        Inches(left),
                        Inches(1.4),
                        Inches(6.1),
                        Inches(5.5),
                    ).table
                    _fill_table(
                        table,
                        headers,
                        rows or [[BLANK] * len(headers)],
                        theme,
                        max(body_size - 1, 8),
                    )
            continue
        if kind == "kpi":
            _add_title(
                slide, slide_data.get("title") or "Project", theme, width=title_width
            )
            if slide_data.get("variant") == "photo":
                _add_kpi_table(
                    slide, slide_data.get("left") or [], 0.4, 1.15, 6.15, 5.9, theme
                )
                right_pairs = slide_data.get("right") or []
                right_height = min(
                    3.35, max(0.95, 0.36 * (max(len(right_pairs), 1) + 1))
                )
                _add_kpi_table(
                    slide,
                    right_pairs,
                    6.75,
                    1.15,
                    6.15,
                    right_height,
                    theme,
                )
                photo = slide_data.get("photo") or {}
                stream = _photo_stream(photo.get("id"), photo.get("source")) if photo else None
                picture_top = 1.15 + right_height + 0.12
                picture_height = max(7.15 - picture_top, 1.1)
                if stream is not None:
                    try:
                        slide.shapes.add_picture(
                            stream,
                            Inches(6.75),
                            Inches(picture_top),
                            width=Inches(6.15),
                            height=Inches(picture_height),
                        )
                    except Exception:
                        pass
            else:
                _add_kpi_table(
                    slide, slide_data.get("left") or [], 0.45, 1.15, 6.0, 5.6, theme
                )
                _add_kpi_table(
                    slide, slide_data.get("right") or [], 6.7, 1.15, 6.0, 5.6, theme
                )
            continue
        if kind == "photos":
            _render_photo_slide(slide, slide_data, theme)

    first_slide = {}
    for slide, slide_data in built:
        source_id = slide_data.get("source_id")
        if source_id and source_id not in first_slide:
            first_slide[source_id] = slide
    for slide, slide_data in built:
        label = slide_data.get("link_label") or ""
        target = first_slide.get(slide_data.get("link_target_id") or "")
        if label and target is not None and target is not slide:
            _add_slide_link(slide, target, label, theme)

    payload = BytesIO()
    prs.save(payload)
    return payload.getvalue()


# Work scopes shown on every block slide, in template order (missing ones show 0%).
BLOCK_WORK_SCOPES = [
    "Structure",
    "Brick work",
    "Plastering",
    "Electrical work",
    "Plumbing",
    "Flooring",
    "Fire fighting",
    "HVAC",
    "Painting",
]
BLOCK_SLIDE_PHOTOS = 2
MAX_BLOCK_SLIDES = 200


def _scope_key(name):
    return re.sub(r"[^a-z0-9]", "", str(name or "").lower())


def _fmt_percent(value):
    if value is None:
        return "0%"
    text = format(Decimal(value).normalize(), "f")
    return f"{text}%"


def _load_block_groups(project_rows, as_on_date=None):
    """Return [(project_name, block_name, {scope: latest record}, [image rows])] for the projects."""
    from .models import PhysicalProgressDetails

    names = {
        row.get("id"): _cell(row, "project_name") for row in project_rows if row.get("id")
    }
    if not names:
        return []
    qs = (
        PhysicalProgressDetails.objects.filter(project_id__in=list(names))
        .select_related("work_type")
        .prefetch_related("photos")
        .order_by("-report_date", "-id")
    )
    if as_on_date:
        qs = qs.filter(report_date__lte=as_on_date)
    groups = {}
    for record in qs:
        block = (record.block_name or "").strip()
        if not block:
            continue
        group = groups.setdefault(
            (record.project_id, block), {"scopes": {}, "photos": []}
        )
        # Newest first: the first record seen for a work type is its latest status.
        group["scopes"].setdefault(record.work_type.name, record)
        group["photos"].extend(record.photos.all())
    ordered = sorted(
        groups.items(), key=lambda item: (names[item[0][0]].lower(), item[0][1].lower())
    )
    return [
        (names[project_id], block, data["scopes"], data["photos"])
        for (project_id, block), data in ordered
    ]


def _block_table_rows(scopes):
    by_key = {_scope_key(name): (name, rec) for name, rec in scopes.items()}
    rows = []
    for scope in BLOCK_WORK_SCOPES:
        _name, record = by_key.pop(_scope_key(scope), (scope, None))
        rows.append((scope, record))
    for name, record in by_key.values():  # work types outside the standard nine
        rows.append((name, record))
    return [
        [
            str(index),
            name,
            (record.progress_remarks or "").strip() if record else "",
            _fmt_percent(record.progress_percent if record else None),
        ]
        for index, (name, record) in enumerate(rows, 1)
    ]


# Block slide design, measured from the reference slides (Hospital Block / IPD Ward).
# Positions are inches on a 13.333 x 7.5 slide.
BLOCK_FONT = "Arial"
BLOCK_TITLE_COLOR = "#3465B2"
BLOCK_TEXT_COLOR = "#1F1F1F"
BLOCK_HEADER_FILL = "#4472C4"
BLOCK_ROW_FILLS = ("#CFD5EA", "#E9EBF5")
BLOCK_BORDER = "#FFFFFF"
BLOCK_PHOTO_LEFT, BLOCK_PHOTO_WIDTH = 0.43, 5.04
BLOCK_PHOTO_TOP, BLOCK_PHOTO_BOTTOM, BLOCK_PHOTO_GAP = 0.80, 6.45, 0.07
BLOCK_TABLE_LEFT, BLOCK_TABLE_WIDTH = 5.58, 7.46
BLOCK_TABLE_TOP, BLOCK_TABLE_BOTTOM = 0.80, 6.45
BLOCK_COLUMN_SHARES = (0.07, 0.18, 0.53, 0.22)
BLOCK_HEADER_HEIGHT, BLOCK_MIN_ROW_HEIGHT = 0.65, 0.42
BLOCK_CELL_MARGIN_X, BLOCK_CELL_MARGIN_Y = 0.06, 0.03
BLOCK_PERCENT_INDENT = 0.22
# Photo boxes are ~5 inches wide, so 1600 px stays sharp while keeping the deck small.
BLOCK_PHOTO_MAX_PX = 1600
# Photos read per block while looking for a GPS-tagged second photo.
BLOCK_PHOTO_SCAN = 4


def _block_photo(photo):
    """Return (image stream, has_gps) for an uploaded photo; None when unreadable."""
    try:
        photo.image.open("rb")
        payload = photo.image.read()
        photo.image.close()
    except Exception:
        return None
    return _upright_photo(payload)


def _upright_photo(payload):
    """Return (image stream, has_gps) for image bytes; None when unreadable.

    The image is re-encoded upright (EXIF orientation applied) so phone photos are not rotated,
    and scaled down to BLOCK_PHOTO_MAX_PX on its longer side.
    """
    try:
        with Image.open(BytesIO(payload)) as image:
            has_gps = bool(image.getexif().get_ifd(0x8825))
            image = ImageOps.exif_transpose(image)
            image.thumbnail((BLOCK_PHOTO_MAX_PX, BLOCK_PHOTO_MAX_PX))
            keep_alpha = image.mode in ("RGBA", "LA", "P")
            out = BytesIO()
            if keep_alpha:
                image.convert("RGBA").save(out, format="PNG")
            else:
                image.convert("RGB").save(out, format="JPEG", quality=92)
    except Exception:
        return None
    out.seek(0)
    return out, has_gps


def _pick_block_photos(photos):
    """Up to two photos: the newest first, then (preferably) a GPS-tagged one."""
    loaded = []
    for photo in photos:
        item = _block_photo(photo)
        if item is not None:
            loaded.append(item)
        # Stop once a GPS photo is in hand for the second slot; reading photos is slow.
        if len(loaded) >= BLOCK_PHOTO_SCAN or (len(loaded) > 1 and loaded[-1][1]):
            break
    if not loaded:
        return []
    first = loaded[0]
    rest = loaded[1:]
    second = next((item for item in rest if item[1]), rest[0] if rest else None)
    return [first[0]] + ([second[0]] if second else [])


def _add_picture_cover(slide, stream, left, top, width, height):
    """Fill the box with the picture, cropping equally from the sides that overflow (no stretch)."""
    stream.seek(0)
    with Image.open(stream) as image:
        ratio = image.width / max(image.height, 1)
    stream.seek(0)
    picture = slide.shapes.add_picture(
        stream, Inches(left), Inches(top), Inches(width), Inches(height)
    )
    box_ratio = width / height
    if ratio > box_ratio:
        crop = (1 - box_ratio / ratio) / 2
        picture.crop_left = picture.crop_right = crop
    elif ratio < box_ratio:
        crop = (1 - ratio / box_ratio) / 2
        picture.crop_top = picture.crop_bottom = crop
    return picture


def _set_cell_border(cell, color_hex, width_pt=0.75):
    """Thin solid border on all four sides of a table cell."""
    from lxml import etree
    from pptx.oxml.ns import qn

    tc_pr = cell._tc.get_or_add_tcPr()
    tags = ("a:lnL", "a:lnR", "a:lnT", "a:lnB")
    for tag in tags:
        for old in tc_pr.findall(qn(tag)):
            tc_pr.remove(old)
    # Border lines must come before the fill element inside tcPr.
    for index, tag in enumerate(tags):
        line = etree.Element(qn(tag), w=str(int(width_pt * 12700)), cap="flat", cmpd="sng")
        fill = etree.SubElement(line, qn("a:solidFill"))
        etree.SubElement(fill, qn("a:srgbClr"), val=color_hex.lstrip("#"))
        tc_pr.insert(index, line)


def _write_block_cell(cell, text, *, size, bold=False, color, fill, align):
    cell.margin_left = cell.margin_right = Inches(BLOCK_CELL_MARGIN_X)
    cell.margin_top = cell.margin_bottom = Inches(BLOCK_CELL_MARGIN_Y)
    cell.vertical_anchor = MSO_ANCHOR.TOP
    cell.fill.solid()
    cell.fill.fore_color.rgb = _hex_to_rgb(fill, fill)
    frame = cell.text_frame
    frame.word_wrap = True
    paragraph = frame.paragraphs[0]
    paragraph.alignment = align
    run = _set_run(paragraph, text, size=size, bold=bold, color=_hex_to_rgb(color, color))
    run.font.name = BLOCK_FONT
    _set_cell_border(cell, BLOCK_BORDER)


def _block_row_height(texts, widths, size):
    lines = max(
        _estimate_wrapped_lines(text, width - 2 * BLOCK_CELL_MARGIN_X, size)
        for text, width in zip(texts, widths)
    )
    return max(
        BLOCK_MIN_ROW_HEIGHT, lines * size * 1.2 / 72 + 2 * BLOCK_CELL_MARGIN_Y + 0.04
    )


BLOCK_MAX_FONT, BLOCK_MIN_FONT = 17, 8


def _fit_block_rows(rows, widths):
    """Pick the largest body size (17pt down to 8pt) whose table fits the slide.

    If even 8pt overflows, the longest remarks are shortened with an ellipsis until it fits.
    """
    available = BLOCK_TABLE_BOTTOM - BLOCK_TABLE_TOP - BLOCK_HEADER_HEIGHT
    rows = [list(row) for row in rows]

    def height(size):
        return sum(_block_row_height(row, widths, size) for row in rows)

    for size in range(BLOCK_MAX_FONT, BLOCK_MIN_FONT - 1, -1):
        if height(size) <= available:
            return size, rows
    while height(BLOCK_MIN_FONT) > available:
        longest = max(rows, key=lambda row: len(row[2]))
        if len(longest[2]) <= 20:
            break
        longest[2] = longest[2][: int(len(longest[2]) * 0.85)].rstrip() + "…"
    return BLOCK_MIN_FONT, rows


def _add_block_table(slide, rows):
    headers = ["Sl. No.", "Work Scope", "Status", "Percentage Completion"]
    widths = [BLOCK_TABLE_WIDTH * share for share in BLOCK_COLUMN_SHARES]
    size, rows = _fit_block_rows(rows, widths)
    heights = [_block_row_height(row, widths, size) for row in rows]
    spare = BLOCK_TABLE_BOTTOM - BLOCK_TABLE_TOP - BLOCK_HEADER_HEIGHT - sum(heights)
    if spare > 0:  # rows share the spare height so the table ends level with the photos
        heights = [height + spare / len(heights) for height in heights]
    shape = slide.shapes.add_table(
        len(rows) + 1,
        4,
        Inches(BLOCK_TABLE_LEFT),
        Inches(BLOCK_TABLE_TOP),
        Inches(BLOCK_TABLE_WIDTH),
        Inches(BLOCK_HEADER_HEIGHT + sum(heights)),
    )
    table = shape.table
    # Fills and borders are set per cell, so switch off the built-in banded style.
    table.first_row = False
    table.horz_banding = False
    for col, width in enumerate(widths):
        table.columns[col].width = Inches(width)
    table.rows[0].height = Inches(BLOCK_HEADER_HEIGHT)
    for index, height in enumerate(heights, 1):
        table.rows[index].height = Inches(height)
    for col, header in enumerate(headers):
        _write_block_cell(
            table.cell(0, col),
            header,
            size=min(size, 16),
            bold=True,
            color="#FFFFFF",
            fill=BLOCK_HEADER_FILL,
            align=PP_ALIGN.CENTER,
        )
    aligns = (PP_ALIGN.LEFT, PP_ALIGN.CENTER, PP_ALIGN.LEFT, PP_ALIGN.LEFT)
    for r_index, row in enumerate(rows, 1):
        fill = BLOCK_ROW_FILLS[(r_index - 1) % 2]
        for col, value in enumerate(row):
            _write_block_cell(
                table.cell(r_index, col),
                value,
                size=size,
                color=BLOCK_TEXT_COLOR,
                fill=fill,
                align=aligns[col],
            )
            if col == 3:
                table.cell(r_index, col).margin_left = Inches(BLOCK_PERCENT_INDENT)


def _add_block_photos(slide, streams):
    top, bottom = BLOCK_PHOTO_TOP, BLOCK_PHOTO_BOTTOM
    if len(streams) == 1:
        _add_picture_cover(
            slide, streams[0], BLOCK_PHOTO_LEFT, top, BLOCK_PHOTO_WIDTH, bottom - top
        )
    elif len(streams) == 2:
        # Reference split: the lower (site / GPS) photo is slightly taller than the upper one.
        usable = bottom - top - BLOCK_PHOTO_GAP
        upper = usable * 0.46
        _add_picture_cover(
            slide, streams[0], BLOCK_PHOTO_LEFT, top, BLOCK_PHOTO_WIDTH, upper
        )
        _add_picture_cover(
            slide,
            streams[1],
            BLOCK_PHOTO_LEFT,
            top + upper + BLOCK_PHOTO_GAP,
            BLOCK_PHOTO_WIDTH,
            usable - upper,
        )


def blocks_pptx_bytes(project_rows, as_on_date=None, settings=None):
    """One slide per block (from Physical progress of work), matching the block review template.

    ``settings`` is accepted for call-site symmetry with the full deck; the block slide uses
    the fixed reference design.
    """
    groups = _load_block_groups(project_rows, as_on_date)
    if not groups:
        raise ValueError(
            "No block progress data found. Please save at least one physical progress "
            "record with a block/building name before exporting."
        )
    if len(groups) > MAX_BLOCK_SLIDES:
        raise ValueError(
            f"{len(groups)} blocks match but the limit is {MAX_BLOCK_SLIDES}. Narrow the filters."
        )
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]
    multi_project = len({group[0] for group in groups}) > 1

    for project_name, block, scopes, photos in groups:
        slide = prs.slides.add_slide(blank)
        title = f"{block} — {project_name}" if multi_project and project_name else block
        box, _size = _write_fitted_textbox(
            slide,
            0.45,
            0.1,
            12.44,
            0.62,
            title,
            max_size=30,
            min_size=14,
            bold=True,
            color=_hex_to_rgb(BLOCK_TITLE_COLOR, BLOCK_TITLE_COLOR),
            align=PP_ALIGN.CENTER,
        )
        box.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        for run in box.text_frame.paragraphs[0].runs:
            run.font.name = BLOCK_FONT
        _add_block_photos(slide, _pick_block_photos(photos))
        _add_block_table(slide, _block_table_rows(scopes))

    payload = BytesIO()
    prs.save(payload)
    return payload.getvalue()


def blocks_pptx_response(project_rows, as_on_date=None, settings=None, title=""):
    payload = blocks_pptx_bytes(project_rows, as_on_date, settings)
    response = HttpResponse(
        payload,
        content_type=(
            "application/vnd.openxmlformats-officedocument.presentationml.presentation"
        ),
    )
    name = presentation_filename(f"{title or 'Presentation'} - Blocks", as_on_date)
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    return response


def presentation_filename(title, as_on_date=None):
    base = (title or "presentation").strip() or "presentation"
    safe = "".join(ch if ch.isalnum() or ch in " -_" else "_" for ch in base)
    safe = " ".join(safe.split())[:80] or "presentation"
    suffix = _as_on_label(as_on_date)
    return f"{safe} {suffix}.pptx" if suffix else f"{safe}.pptx"


def presentation_pptx_response(preview, as_on_date=None, settings=None):
    if preview.get("too_many"):
        raise ValueError(preview.get("message") or "Too many projects for this template.")
    merged = settings if isinstance(settings, dict) else {}
    if preview.get("settings") and isinstance(preview["settings"], dict):
        # Prefer request settings (includes logo bytes); fall back to preview theme.
        merged = {
            **preview["settings"],
            **merged,
            "theme": (merged.get("theme") or preview["settings"].get("theme")),
            "logo_data_url": merged.get("logo_data_url")
            or preview["settings"].get("logo_data_url")
            or "",
        }
    payload = presentation_pptx_bytes(preview, settings=merged)
    response = HttpResponse(
        payload,
        content_type=(
            "application/vnd.openxmlformats-officedocument.presentationml.presentation"
        ),
    )
    response["Content-Disposition"] = (
        f'attachment; filename="{presentation_filename(preview.get("title"), as_on_date)}"'
    )
    return response


def preset_config_from_payload(payload):
    data = payload if isinstance(payload, dict) else {}
    title = str(data.get("title") or "").strip()
    if not title:
        raise ValueError("Give this saved presentation a title.")
    if len(title) > 160:
        raise ValueError("Title must be 160 characters or fewer.")
    description = str(data.get("description") or "").strip()
    if len(description) > 2000:
        raise ValueError("Description must be 2000 characters or fewer.")
    template = str(data.get("template") or "custom_deck").strip()
    if template not in TEMPLATE_KEYS:
        template = "custom_deck"
    settings = normalize_settings(data.get("settings"), template)
    settings["logo_data_url"] = ""
    for slide in settings.get("slides") or []:
        slide["logo_data_url"] = ""
        slide["logo_name"] = ""
    filters = _normalize_setup_filters(data.get("setup_filters"))
    return {
        "title": title,
        "description": description,
        "template": template,
        "deck_title": settings["title"],
        "setup_filters": filters,
        "settings": settings,
    }


def serialize_preset(row):
    actor = ""
    if getattr(row, "created_by_id", None) and row.created_by:
        actor = row.created_by.get_full_name() or row.created_by.username
    filters = row.setup_filters if isinstance(row.setup_filters, dict) else {}
    template = next((item for item in TEMPLATES if item["key"] == row.template), None)
    try:
        settings = normalize_settings(getattr(row, "settings", None) or {}, row.template)
    except ValueError:
        settings = _default_settings(row.template)
        settings["title"] = row.deck_title or ""
    settings["logo_data_url"] = ""
    for slide in settings.get("slides") or []:
        slide["logo_data_url"] = ""
        slide["logo_name"] = ""
    return {
        "id": row.id,
        "title": row.title,
        "description": row.description or "",
        "template": row.template,
        "template_name": (template or {}).get("name") or row.template,
        "deck_title": row.deck_title or settings.get("title") or "",
        "setup_filters": {
            "text": filters.get("text") or {},
            "number": filters.get("number") or {},
            "date": filters.get("date") or {},
            "text_match": filters.get("text_match") or {},
            "keyword": filters.get("keyword") or None,
        },
        "settings": settings,
        "filter_count": _filter_count(filters),
        "filter_items": _preset_filter_items(filters),
        "created_by": actor,
        "created_date": row.created_date,
        "updated_date": row.updated_date,
    }
