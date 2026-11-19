from decimal import Decimal, InvalidOperation
from pathlib import Path
import base64
import re

from django.db.models import Q

from core_app.view_helpers import serialize_date

from .models import Agency, AgencyStatus, SoftwareSetting

TENDER_AGENCY_STATUSES_KEY = "tender_agency_statuses"
DEFAULT_TENDER_AGENCY_STATUSES = [AgencyStatus.ACTIVE]

#: Amount Bracket Dashboard edges in crore. Each bracket includes its lower edge.
AMOUNT_BRACKET_EDGES_KEY = "amount_bracket_edges"
DEFAULT_AMOUNT_BRACKET_EDGES = ["0.5", "1", "5", "10", "50", "500"]
MAX_AMOUNT_BRACKET_EDGES = 10
MAX_AMOUNT_BRACKET_EDGE_CR = Decimal("100000")

FILE_LIMITS_KEY = "file_upload_limits"
PRESENTATION_LOGO_KEY = "presentation_default_logo"
DEFAULT_MAX_IMAGE_MB = 10
DEFAULT_MAX_PDF_MB = 10
DEFAULT_MAX_OTHER_MB = 10
MIN_FILE_LIMIT_MB = 1
MAX_FILE_LIMIT_MB = 100
MB = 1024 * 1024
MAX_PRESENTATION_LOGO_BYTES = 800_000
PRESENTATION_LOGO_DATA_URL_RE = re.compile(
    r"^data:(image/(?:png|jpeg|jpg|gif|webp));base64,(.+)$", re.IGNORECASE
)

ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg"}
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/jpg"}
ALLOWED_DOCUMENT_EXTS = {".pdf"}
ALLOWED_DOCUMENT_TYPES = {"application/pdf"}
IMAGE_TYPE_LABEL = ".jpg"
DOCUMENT_TYPE_LABEL = ".pdf"
IMAGE_ACCEPT = ".jpg,.jpeg,image/jpeg"
DOCUMENT_ACCEPT = ".pdf,application/pdf"


def normalize_tender_agency_statuses(raw) -> list[str]:
    allowed = {choice.value for choice in AgencyStatus}
    values = []
    if isinstance(raw, list):
        for item in raw:
            key = str(item or "").strip().upper()
            if key in allowed and key not in values:
                values.append(key)
    if AgencyStatus.ACTIVE not in values:
        values.insert(0, AgencyStatus.ACTIVE)
    return values


def tender_agency_statuses() -> list[str]:
    row = SoftwareSetting.objects.filter(key=TENDER_AGENCY_STATUSES_KEY).first()
    return normalize_tender_agency_statuses(row.value if row else None)


def save_tender_agency_statuses(statuses, user=None) -> list[str]:
    values = normalize_tender_agency_statuses(statuses)
    SoftwareSetting.objects.update_or_create(
        key=TENDER_AGENCY_STATUSES_KEY,
        defaults={"value": values, "updated_by": user},
    )
    return values


def tender_agency_queryset(include_id=None):
    statuses = tender_agency_statuses()
    lookup = Q(current_status__in=statuses)
    if include_id:
        lookup |= Q(pk=include_id)
    return Agency.objects.filter(lookup).select_related("country").order_by("name")


def serialize_tender_agency_option(agency):
    status = agency.current_status or AgencyStatus.ACTIVE
    try:
        label = AgencyStatus(status).label
    except ValueError:
        label = AgencyStatus.ACTIVE.label
    return {
        "id": agency.id,
        "name": agency.name,
        "current_status": status,
        "current_status_label": label,
        "registration_number": agency.registration_number,
        "registration_valid_to": serialize_date(agency.registration_valid_to),
    }


def serialize_tender_agency_settings(*, can_edit=False):
    statuses = tender_agency_statuses()
    return {
        "tender_agency_statuses": statuses,
        "status_options": [
            {
                "value": AgencyStatus.ACTIVE,
                "label": AgencyStatus.ACTIVE.label,
                "required": True,
            },
            {
                "value": AgencyStatus.DEBARRED,
                "label": AgencyStatus.DEBARRED.label,
                "required": False,
            },
            {
                "value": AgencyStatus.BLACKLISTED,
                "label": AgencyStatus.BLACKLISTED.label,
                "required": False,
            },
        ],
        "can_edit": can_edit,
    }


def _clamp_limit_mb(raw, default: int) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = default
    return max(MIN_FILE_LIMIT_MB, min(MAX_FILE_LIMIT_MB, value))


def _parse_limit_mb(raw, field: str) -> int:
    if raw in (None, ""):
        raise ValueError(f"{field} is required")
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be a whole number of MB") from exc
    if value < MIN_FILE_LIMIT_MB or value > MAX_FILE_LIMIT_MB:
        raise ValueError(
            f"{field} must be between {MIN_FILE_LIMIT_MB} and {MAX_FILE_LIMIT_MB} MB"
        )
    return value


def file_upload_limits() -> dict[str, int]:
    row = SoftwareSetting.objects.filter(key=FILE_LIMITS_KEY).first()
    raw = row.value if row and isinstance(row.value, dict) else {}
    return {
        "max_image_mb": _clamp_limit_mb(raw.get("max_image_mb"), DEFAULT_MAX_IMAGE_MB),
        "max_pdf_mb": _clamp_limit_mb(raw.get("max_pdf_mb"), DEFAULT_MAX_PDF_MB),
    }


def serialize_file_upload_limits() -> dict:
    limits = file_upload_limits()
    return {
        "max_image_mb": limits["max_image_mb"],
        "max_pdf_mb": limits["max_pdf_mb"],
        "max_image_bytes": limits["max_image_mb"] * MB,
        "max_pdf_bytes": limits["max_pdf_mb"] * MB,
        "min_file_limit_mb": MIN_FILE_LIMIT_MB,
        "max_file_limit_mb": MAX_FILE_LIMIT_MB,
        "image_types": [IMAGE_TYPE_LABEL],
        "document_types": [DOCUMENT_TYPE_LABEL],
        "image_accept": IMAGE_ACCEPT,
        "document_accept": DOCUMENT_ACCEPT,
    }


def _parse_amount_bracket_edges(raw) -> list[Decimal]:
    """Edges in crore, sorted and de-duplicated. Raises ValueError on bad input."""
    if isinstance(raw, str):
        raw = [part for part in raw.replace(";", ",").split(",") if part.strip()]
    if not isinstance(raw, (list, tuple)) or not raw:
        raise ValueError("Enter at least one bracket edge in crore.")
    edges = set()
    for item in raw:
        try:
            value = Decimal(str(item).strip())
        except (InvalidOperation, ValueError) as exc:
            raise ValueError(f"'{item}' is not a number.") from exc
        if not value.is_finite() or value <= 0:
            raise ValueError("Bracket edges must be more than 0 crore.")
        if value > MAX_AMOUNT_BRACKET_EDGE_CR:
            raise ValueError(
                f"Bracket edges must be at most {MAX_AMOUNT_BRACKET_EDGE_CR} crore."
            )
        edges.add(value.normalize())
    if len(edges) > MAX_AMOUNT_BRACKET_EDGES:
        raise ValueError(f"Use at most {MAX_AMOUNT_BRACKET_EDGES} bracket edges.")
    return sorted(edges)


def _edge_text(value: Decimal) -> str:
    return format(value.normalize(), "f")


def amount_bracket_edges() -> list[Decimal]:
    """Saved edges, or the defaults when nothing valid is saved."""
    row = SoftwareSetting.objects.filter(key=AMOUNT_BRACKET_EDGES_KEY).first()
    if row:
        try:
            return _parse_amount_bracket_edges(row.value)
        except ValueError:
            pass
    return _parse_amount_bracket_edges(DEFAULT_AMOUNT_BRACKET_EDGES)


def save_amount_bracket_edges(raw, user=None) -> list[Decimal]:
    edges = _parse_amount_bracket_edges(raw)
    SoftwareSetting.objects.update_or_create(
        key=AMOUNT_BRACKET_EDGES_KEY,
        defaults={"value": [_edge_text(edge) for edge in edges], "updated_by": user},
    )
    return edges


def serialize_amount_bracket_edges() -> dict:
    return {
        "amount_bracket_edges": [_edge_text(edge) for edge in amount_bracket_edges()],
        "default_amount_bracket_edges": DEFAULT_AMOUNT_BRACKET_EDGES,
        "max_amount_bracket_edges": MAX_AMOUNT_BRACKET_EDGES,
    }


def serialize_software_settings(*, can_edit=False):
    payload = serialize_tender_agency_settings(can_edit=can_edit)
    payload.update(serialize_file_upload_limits())
    payload.update(serialize_presentation_default_logo())
    payload.update(serialize_amount_bracket_edges())
    return payload


def _normalize_presentation_logo(raw) -> str:
    text = str(raw or "").strip()
    if not text:
        return ""
    match = PRESENTATION_LOGO_DATA_URL_RE.match(text)
    if not match:
        raise ValueError("Logo must be a PNG, JPG, GIF, or WebP image.")
    try:
        payload = base64.b64decode(match.group(2), validate=True)
    except Exception as exc:
        raise ValueError("Logo image could not be read.") from exc
    if len(payload) > MAX_PRESENTATION_LOGO_BYTES:
        raise ValueError("Logo must be 800 KB or smaller.")
    return f"data:{match.group(1).lower()};base64,{match.group(2)}"


def presentation_default_logo() -> dict:
    row = SoftwareSetting.objects.filter(key=PRESENTATION_LOGO_KEY).first()
    raw = row.value if row and isinstance(row.value, dict) else {}
    data_url = str(raw.get("logo_data_url") or "").strip()
    name = str(raw.get("logo_name") or "").strip()[:120]
    if not data_url:
        return {"logo_data_url": "", "logo_name": "", "logo_set": False}
    return {
        "logo_data_url": data_url,
        "logo_name": name or "default-logo",
        "logo_set": True,
    }


def serialize_presentation_default_logo() -> dict:
    logo = presentation_default_logo()
    return {
        "presentation_logo_data_url": logo["logo_data_url"],
        "presentation_logo_name": logo["logo_name"],
        "presentation_logo_set": logo["logo_set"],
        "presentation_logo_max_bytes": MAX_PRESENTATION_LOGO_BYTES,
    }


def save_presentation_default_logo(body: dict, user=None) -> dict:
    source = body.get("presentation_logo")
    if not isinstance(source, dict):
        source = body
    if body.get("clear_presentation_logo") or source.get("clear_presentation_logo"):
        SoftwareSetting.objects.update_or_create(
            key=PRESENTATION_LOGO_KEY,
            defaults={
                "value": {"logo_data_url": "", "logo_name": ""},
                "updated_by": user,
            },
        )
        return presentation_default_logo()
    raw_url = source.get("presentation_logo_data_url", source.get("logo_data_url"))
    raw_name = source.get("presentation_logo_name", source.get("logo_name"))
    if raw_url in ("", None) and (
        "logo_data_url" in source or "presentation_logo_data_url" in source
    ):
        SoftwareSetting.objects.update_or_create(
            key=PRESENTATION_LOGO_KEY,
            defaults={
                "value": {"logo_data_url": "", "logo_name": ""},
                "updated_by": user,
            },
        )
        return presentation_default_logo()
    data_url = _normalize_presentation_logo(raw_url)
    if not data_url:
        raise ValueError("Choose a PNG, JPG, GIF, or WebP logo.")
    name = str(raw_name or "").strip()[:120] or "default-logo"
    SoftwareSetting.objects.update_or_create(
        key=PRESENTATION_LOGO_KEY,
        defaults={
            "value": {"logo_data_url": data_url, "logo_name": name},
            "updated_by": user,
        },
    )
    return presentation_default_logo()


def save_file_upload_limits(body: dict, user=None) -> dict[str, int]:
    current = file_upload_limits()
    raw = body.get("file_upload_limits")
    source = raw if isinstance(raw, dict) else body
    image = current["max_image_mb"]
    pdf = current["max_pdf_mb"]
    if "max_image_mb" in source:
        image = _parse_limit_mb(source.get("max_image_mb"), "Maximum image size")
    if "max_pdf_mb" in source:
        pdf = _parse_limit_mb(source.get("max_pdf_mb"), "Maximum PDF size")
    value = {"max_image_mb": image, "max_pdf_mb": pdf}
    SoftwareSetting.objects.update_or_create(
        key=FILE_LIMITS_KEY,
        defaults={"value": value, "updated_by": user},
    )
    return value


def _upload_name(upload) -> str:
    return Path(getattr(upload, "name", "") or "").suffix.lower()


def _upload_type(upload) -> str:
    return (getattr(upload, "content_type", "") or "").lower()


def is_allowed_image(upload) -> bool:
    name = _upload_name(upload)
    ctype = _upload_type(upload)
    return name in ALLOWED_IMAGE_EXTS or ctype in ALLOWED_IMAGE_TYPES


def is_allowed_document(upload) -> bool:
    name = _upload_name(upload)
    ctype = _upload_type(upload)
    return name in ALLOWED_DOCUMENT_EXTS or ctype in ALLOWED_DOCUMENT_TYPES


def classify_upload(upload) -> str:
    if is_allowed_image(upload) or _upload_type(upload).startswith("image/"):
        return "image"
    if is_allowed_document(upload) or "pdf" in _upload_type(upload):
        return "pdf"
    return "other"


def limit_mb_for(kind: str) -> int:
    limits = file_upload_limits()
    if kind == "image":
        return limits["max_image_mb"]
    if kind in {"pdf", "document"}:
        return limits["max_pdf_mb"]
    return DEFAULT_MAX_OTHER_MB


def upload_type_error(upload, *, kind=None, noun=None) -> str | None:
    kind = kind or classify_upload(upload)
    if kind == "image":
        if is_allowed_image(upload):
            return None
        return f"{noun or 'Photo'} must be a {IMAGE_TYPE_LABEL} file"
    if kind in {"pdf", "document"}:
        if is_allowed_document(upload):
            return None
        return f"{noun or 'File'} must be a PDF"
    if is_allowed_image(upload) or is_allowed_document(upload):
        return None
    return f"{noun or 'File'} must be a {IMAGE_TYPE_LABEL} or PDF"


def upload_size_error(upload, *, kind=None, noun=None) -> str | None:
    kind = kind or classify_upload(upload)
    limit_mb = limit_mb_for(kind)
    size = getattr(upload, "size", 0) or 0
    if size <= limit_mb * MB:
        return None
    label = noun or {"image": "Photo", "pdf": "PDF", "document": "PDF"}.get(
        kind, "File"
    )
    return f"{label} must be {limit_mb} MB or smaller"


def upload_error(upload, *, kind=None, noun=None) -> str | None:
    return upload_type_error(upload, kind=kind, noun=noun) or upload_size_error(
        upload, kind=kind, noun=noun
    )
