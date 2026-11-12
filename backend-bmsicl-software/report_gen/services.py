from __future__ import annotations

import hashlib
import re
import time
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from core_app.view_helpers import parse_date_value
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.utils import timezone

from .activity import record_activity
from .classify import classify_facility
from .models import (
    DEFAULT_AGENCY_TYPES,
    DEFAULT_CONSULTANT_TYPES,
    DEFAULT_COUNTRY_CODE,
    ActivityEvent,
    ActivitySource,
    AdministrativeApproval,
    AdministrativeRevision,
    Agency,
    AgencyStatus,
    AgencyStatusEvent,
    AgencyType,
    Block,
    Constituency,
    ConsultantMaster,
    ConsultantType,
    Country,
    District,
    FacilityType,
    FinancialProgress,
    ImportBatch,
    ImportBatchStatus,
    ImportIssue,
    IssueCategory,
    IssueSeverity,
    Panchayat,
    PhysicalProgress,
    Project,
    ProjectBill,
    ProjectBillPayment,
    ProjectIssue,
    ProjectMilestone,
    Scheme,
    Subdivision,
    SupplementaryDetail,
    TechnicalRevision,
    TenderDetail,
    project_code_for,
)
from .official_geo import district_key, suggest_block, suggest_constituency
from .parser import (
    ParsedMonthlyFundRequirement,
    ParsedRow,
    parse_date,
    parse_district_wise,
    parse_month,
    parse_number,
    slug,
)
from .seeds import COUNTRIES, DISTRICTS, FACILITY_TYPES, SCHEMES

OFFICIAL_DISTRICT_KEYS = {name.casefold() for name, _, _ in DISTRICTS}

CR_TO_RUPEES = Decimal("10000000")
APPLY_CHUNK_SIZE = 250
APPLY_REQUEST_BUDGET_SECONDS = 12

PROJECT_UPDATE_FIELDS = [
    "facility_type",
    "scheme",
    "district",
    "constituency",
    "subdivision",
    "block",
    "panchayat",
    "ward_no",
    "location_text",
    "gps_location",
    "latitude",
    "longitude",
    "project_name",
    "major_project_class",
    "project_letter_num",
    "project_group_name",
    "description",
    "status",
    "source_file",
    "source_sheet",
    "source_row",
    "natural_key",
    "natural_key_collision_seq",
    "updated_date",
]
BATCH_PROGRESS_FIELDS = [
    "status",
    "processed_count",
    "created_count",
    "updated_count",
    "snapshot_count",
    "skipped_count",
    "error_message",
    "updated_date",
]


def seed_reference_data() -> dict:
    for code, name in COUNTRIES:
        active = code == DEFAULT_COUNTRY_CODE
        obj, created = Country.objects.get_or_create(
            code=code, defaults={"name": name, "is_active": active}
        )
        if not created and obj.is_active != active:
            obj.is_active = active
            obj.save(update_fields=["is_active"])

    gaya = District.objects.filter(name_en__iexact="Gaya").first()
    gaya_ji = District.objects.filter(name_en__iexact="Gaya Ji").first()
    if gaya and not gaya_ji:
        gaya.name_en = "Gaya Ji"
        gaya.save(update_fields=["name_en"])

    for name, division, region in DISTRICTS:
        District.objects.get_or_create(
            name_en=name, defaults={"division": division, "region": region}
        )

    for code, name, report_code in SCHEMES:
        obj, created = Scheme.objects.get_or_create(
            code=code, defaults={"name_en": name, "report_code": report_code}
        )
        if not created and report_code and obj.report_code != report_code:
            obj.report_code = report_code
            obj.save(update_fields=["report_code"])

    for code, name, major, aliases in FACILITY_TYPES:
        FacilityType.objects.get_or_create(
            code=code,
            defaults={
                "name_en": name,
                "major_project_class": major,
                "name_aliases": aliases,
            },
        )
    seed_agency_types()
    seed_consultant_types()
    return {
        "countries": Country.objects.count(),
        "districts": District.objects.count(),
        "schemes": Scheme.objects.count(),
        "agency_types": AgencyType.objects.count(),
        "consultant_types": ConsultantType.objects.count(),
    }


def seed_agency_types() -> int:
    for order, (code, name) in enumerate(DEFAULT_AGENCY_TYPES, start=1):
        AgencyType.objects.get_or_create(
            code=code,
            defaults={"name": name, "sort_order": order, "is_active": True},
        )
    return AgencyType.objects.count()


def seed_consultant_types() -> int:
    for name in DEFAULT_CONSULTANT_TYPES:
        ConsultantType.objects.get_or_create(name=name, defaults={"is_active": True})
    return ConsultantType.objects.count()


def default_country() -> Country | None:
    return Country.objects.filter(code=DEFAULT_COUNTRY_CODE).first()


def resolve_country(raw: str) -> Country | None:
    """Match a country by code or name, falling back to the default (IN)."""
    text = re.sub(r"\s+", " ", (raw or "").strip())
    if not text:
        return default_country()
    hit = Country.objects.filter(code__iexact=text).first()
    if hit:
        return hit
    return Country.objects.filter(name__iexact=text).first() or default_country()


AGENCY_TEXT_FIELDS = (
    "registration_number",
    "contact_no1",
    "contact_no2",
    "email_id",
    "address",
    "city",
    "state",
    "pin_code",
    "cin_no",
    "pan_no",
    "gst_no",
    "aadhar_no",
)
AGENCY_UPPER_FIELDS = frozenset({"cin_no", "pan_no", "gst_no"})
AGENCY_DIGIT_FIELDS = frozenset({"pin_code", "aadhar_no"})
AGENCY_UNIQUE_FIELDS = (
    ("registration_number", "Registration number"),
    ("cin_no", "CIN"),
    ("pan_no", "PAN"),
    ("gst_no", "GST"),
    ("aadhar_no", "Aadhaar"),
)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PIN_RE = re.compile(r"^[1-9][0-9]{5}$")
PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
GST_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
CIN_RE = re.compile(r"^[UL][0-9]{5}[A-Z]{2}[0-9]{4}[A-Z]{3}[0-9]{6}$")
AADHAAR_RE = re.compile(r"^[2-9][0-9]{11}$")


class AgencyProfileError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def normalize_agency_text(field: str, raw) -> str:
    text = str(raw or "").strip()
    if field == "email_id":
        return text.lower()
    if field in AGENCY_DIGIT_FIELDS:
        return re.sub(r"\D", "", text)
    if field in AGENCY_UPPER_FIELDS:
        return re.sub(r"\s+", "", text).upper()
    if field == "registration_number":
        return re.sub(r"\s+", " ", text)
    return text


def validate_agency_profile(body: dict, *, exclude_id=None) -> None:
    values = {
        field: normalize_agency_text(field, body.get(field))
        for field in AGENCY_TEXT_FIELDS
        if field in body
    }
    email = values.get("email_id", "")
    if email and not EMAIL_RE.match(email):
        raise AgencyProfileError("Enter a valid email id")
    pin = values.get("pin_code", "")
    if pin and not PIN_RE.match(pin):
        raise AgencyProfileError("PIN code must be 6 digits")
    cin = values.get("cin_no", "")
    if cin and not CIN_RE.match(cin):
        raise AgencyProfileError("Enter a valid CIN")
    pan = values.get("pan_no", "")
    if pan and not PAN_RE.match(pan):
        raise AgencyProfileError("Enter a valid PAN")
    gst = values.get("gst_no", "")
    if gst and not GST_RE.match(gst):
        raise AgencyProfileError("Enter a valid GST number")
    aadhaar = values.get("aadhar_no", "")
    if aadhaar and not AADHAAR_RE.match(aadhaar):
        raise AgencyProfileError("Enter a valid 12-digit Aadhaar number")

    for field, label in AGENCY_UNIQUE_FIELDS:
        value = values.get(field, "")
        if not value:
            continue
        lookup = {f"{field}__iexact": value}
        qs = Agency.objects.filter(**lookup)
        if exclude_id:
            qs = qs.exclude(pk=exclude_id)
        if qs.exists():
            raise AgencyProfileError(f"That {label} is already in use", 409)
    body.update(values)


AGENCY_DATE_FIELDS = (
    "registration_valid_from",
    "registration_valid_to",
    "status_effected_from",
    "status_effected_to",
)
AGENCY_STATUS_ALIASES = {
    "ACTIVE": AgencyStatus.ACTIVE,
    "DEBARRED": AgencyStatus.DEBARRED,
    "DE-BARRED": AgencyStatus.DEBARRED,
    "DE BARRED": AgencyStatus.DEBARRED,
    "BLACKLISTED": AgencyStatus.BLACKLISTED,
    "BLACK LISTED": AgencyStatus.BLACKLISTED,
}


def parse_agency_status(raw) -> str | None:
    text = re.sub(r"[\s_]+", " ", str(raw or "").strip()).upper()
    if not text:
        return None
    if text in AGENCY_STATUS_ALIASES:
        return AGENCY_STATUS_ALIASES[text]
    folded = text.replace("-", "").replace(" ", "")
    for key, value in AGENCY_STATUS_ALIASES.items():
        if key.replace("-", "").replace(" ", "") == folded:
            return value
    return None


def lookup_country(body: dict) -> Country | None:
    country_id = body.get("country_id")
    if country_id not in (None, ""):
        try:
            return Country.objects.filter(pk=int(country_id)).first()
        except (TypeError, ValueError):
            return None
    raw = body.get("country_code") or body.get("country") or ""
    if not str(raw).strip():
        return None
    return resolve_country(str(raw))


def lookup_agency_type(
    body: dict, *, current: AgencyType | None = None
) -> AgencyType | None:
    obj = None
    if any(key in body for key in ("company_type_id", "companyType")):
        raw = body.get("company_type_id", body.get("companyType"))
        if raw in (None, ""):
            return None
        try:
            obj = AgencyType.objects.filter(pk=int(raw)).first()
        except (TypeError, ValueError):
            obj = None
        if not obj:
            raise AgencyProfileError("Choose a valid company type")
    else:
        raw = str(body.get("company_type") or "").strip()
        if not raw:
            return None
        obj = AgencyType.objects.filter(
            Q(name__iexact=raw) | Q(code__iexact=raw)
        ).first()
        if not obj:
            raise AgencyProfileError("Choose a valid company type")
    if not obj.is_active and (current is None or obj.pk != current.pk):
        raise AgencyProfileError("Choose an active company type")
    return obj


def apply_agency_profile(
    agency: Agency, body: dict, *, user=None
) -> AgencyStatusEvent | None:
    """Write profile fields, sync the Active window, and record a status event.

    Status-history fields (order_no, order_date, remarks) are optional. An event
    is written only when current_status actually changes, or when a new agency
    is created already de-barred or blacklisted.
    """
    creating = agency.pk is None
    previous_status = "" if creating else (agency.current_status or "")
    validate_agency_profile(body, exclude_id=None if creating else agency.pk)

    name = re.sub(r"\s+", " ", str(body.get("name") or agency.name or "").strip())[:255]
    if name:
        agency.name = name
    for field in AGENCY_TEXT_FIELDS:
        if field in body:
            setattr(agency, field, str(body.get(field) or "").strip())
    for field in AGENCY_DATE_FIELDS:
        if field in body:
            setattr(agency, field, parse_date_value(body.get(field)))
    if "is_jv" in body:
        raw = body.get("is_jv")
        agency.is_jv = (
            str(raw).lower() in {"1", "true", "yes", "on"} if raw is not None else False
        )
    if any(key in body for key in ("country_id", "country_code", "country")):
        agency.country = lookup_country(body) or default_country()
    elif creating and agency.country_id is None:
        agency.country = default_country()
    if any(key in body for key in ("company_type_id", "company_type", "companyType")):
        agency.company_type = lookup_agency_type(body, current=agency.company_type)

    next_status = parse_agency_status(body.get("current_status"))
    if next_status:
        agency.current_status = next_status
    elif creating:
        agency.current_status = AgencyStatus.ACTIVE

    agency.sync_status_dates()
    try:
        agency.save()
    except IntegrityError as exc:
        raise AgencyProfileError(
            "That agency identifier is already in use", 409
        ) from exc

    changed = previous_status != agency.current_status
    restricted_create = creating and agency.current_status != AgencyStatus.ACTIVE
    if not (changed or restricted_create):
        return None
    return AgencyStatusEvent.objects.create(
        agency=agency,
        from_status=previous_status,
        to_status=agency.current_status,
        effected_from=agency.status_effected_from,
        effected_to=agency.status_effected_to,
        order_no=str(body.get("order_no") or "").strip()[:120],
        order_date=parse_date_value(body.get("order_date")),
        remarks=str(body.get("remarks") or "").strip(),
        changed_by=user if getattr(user, "is_authenticated", False) else None,
    )


CONSULTANT_TEXT_FIELDS = (
    "contact_no1",
    "contact_no2",
    "city",
    "state",
    "pin_code",
    "cin_no",
    "pan_no",
    "gst_no",
    "aadhar_no",
)
CONSULTANT_UNIQUE_FIELDS = (
    ("cin_no", "CIN"),
    ("pan_no", "PAN"),
    ("gst_no", "GST"),
    ("aadhar_no", "Aadhaar"),
)


class ConsultantProfileError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def lookup_consultant_type(
    body: dict, *, current: ConsultantType | None = None
) -> ConsultantType | None:
    if "consultant_type_id" in body:
        raw = body.get("consultant_type_id")
        if raw in (None, ""):
            return None
        try:
            obj = ConsultantType.objects.filter(pk=int(raw)).first()
        except (TypeError, ValueError):
            obj = None
        if not obj:
            raise ConsultantProfileError("Choose a valid consultant type")
    else:
        raw = str(body.get("consultant_type") or "").strip()
        if not raw:
            return None
        obj = ConsultantType.objects.filter(name__iexact=raw).first()
        if not obj:
            raise ConsultantProfileError("Choose a valid consultant type")
    if not obj.is_active and (current is None or obj.pk != current.pk):
        raise ConsultantProfileError("Choose an active consultant type")
    return obj


def validate_consultant_profile(body: dict, *, exclude_id=None) -> None:
    values = {
        field: normalize_agency_text(field, body.get(field))
        for field in CONSULTANT_TEXT_FIELDS
        if field in body
    }
    pin = values.get("pin_code", "")
    if pin and not PIN_RE.match(pin):
        raise ConsultantProfileError("PIN code must be 6 digits")
    cin = values.get("cin_no", "")
    if cin and not CIN_RE.match(cin):
        raise ConsultantProfileError("Enter a valid CIN")
    pan = values.get("pan_no", "")
    if pan and not PAN_RE.match(pan):
        raise ConsultantProfileError("Enter a valid PAN")
    gst = values.get("gst_no", "")
    if gst and not GST_RE.match(gst):
        raise ConsultantProfileError("Enter a valid GST number")
    aadhaar = values.get("aadhar_no", "")
    if aadhaar and not AADHAAR_RE.match(aadhaar):
        raise ConsultantProfileError("Enter a valid 12-digit Aadhaar number")
    for field, label in CONSULTANT_UNIQUE_FIELDS:
        value = values.get(field, "")
        if not value:
            continue
        qs = ConsultantMaster.objects.filter(**{f"{field}__iexact": value})
        if exclude_id:
            qs = qs.exclude(pk=exclude_id)
        if qs.exists():
            raise ConsultantProfileError(f"That {label} is already in use", 409)
    body.update(values)


def apply_consultant_profile(consultant: ConsultantMaster, body: dict, *, user=None):
    creating = consultant.pk is None
    validate_consultant_profile(body, exclude_id=None if creating else consultant.pk)
    name = re.sub(r"\s+", " ", str(body.get("name") or consultant.name or "").strip())[
        :255
    ]
    if not name:
        raise ConsultantProfileError("Name is required")
    consultant.name = name
    for field in CONSULTANT_TEXT_FIELDS:
        if field in body:
            setattr(consultant, field, str(body.get(field) or "").strip())
    if any(key in body for key in ("country_id", "country_code", "country")):
        consultant.country = lookup_country(body) or default_country()
    elif creating and consultant.country_id is None:
        consultant.country = default_country()
    if (
        any(key in body for key in ("consultant_type_id", "consultant_type"))
        or creating
    ):
        consultant_type = lookup_consultant_type(
            body, current=consultant.consultant_type if not creating else None
        )
        if consultant_type is None:
            raise ConsultantProfileError("Consultant type is required")
        consultant.consultant_type = consultant_type
    elif not consultant.consultant_type_id:
        raise ConsultantProfileError("Consultant type is required")
    if "is_active" in body:
        raw = body.get("is_active")
        if isinstance(raw, bool):
            consultant.is_active = raw
        else:
            consultant.is_active = str(raw).lower() in {"1", "true", "yes", "on"}

    raw_serial = body.get("serial_number", consultant.serial_number)

    if raw_serial in (None, ""):
        serial_number = None
    else:
        try:
            serial_number = int(raw_serial)
        except (TypeError, ValueError):
            raise ConsultantProfileError("Serial number must be a positive integer")

        if serial_number < 1:
            raise ConsultantProfileError("Serial number must be a positive integer")

    if consultant.consultant_type.name.casefold() == "design consultant":
        if serial_number is None:
            raise ConsultantProfileError(
                "Serial number is required for Design Consultants"
            )

        duplicates = ConsultantMaster.objects.filter(
            consultant_type=consultant.consultant_type,
            serial_number=serial_number,
        )
        if not creating:
            duplicates = duplicates.exclude(pk=consultant.pk)

        if duplicates.exists():
            raise ConsultantProfileError(
                "That serial number is already used for this consultant type",
                409,
            )

    consultant.serial_number = serial_number

    if creating:
        consultant.created_by = (
            user if getattr(user, "is_authenticated", False) else None
        )
    consultant.updated_by = user if getattr(user, "is_authenticated", False) else None
    try:
        consultant.save()
    except IntegrityError as exc:
        raise ConsultantProfileError(
            "That consultant identifier is already in use", 409
        ) from exc
    return consultant


def _alias_key(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").strip()).lower()


def _clean_sanction(raw: str) -> str | None:
    text = re.sub(r"\s+", " ", (raw or "").strip())[:80]
    return text or None


def _append_unique(bucket: dict, key, project: Project):
    items = bucket.setdefault(key, [])
    if project not in items:
        items.append(project)


def _natural_key(
    district_name: str, block: str, location: str, project_name: str
) -> str:
    return "|".join(
        [slug(district_name), slug(block), slug(location), slug(project_name)]
    )[:512]


def _row_identity(row: ParsedRow, cache: _LookupCache) -> tuple[District | None, str]:
    district = cache.get_or_create_district(row.district_raw, row.source_sheet)
    label = (
        district.name_en
        if district
        else (row.district_raw or row.source_sheet or "unknown")
    )
    return district, _natural_key(
        label, row.block_raw, row.location_raw, row.project_name
    )


def _code_row_updates(
    batch: ImportBatch, row: ParsedRow, project: Project, cache: _LookupCache
) -> dict:
    """Project fields to change for a Project Code row. Blank cells are left
    out, so they keep the saved value instead of clearing it."""
    updates: dict = {}
    district = project.district
    if row.district_raw:
        district = cache.get_or_create_district(row.district_raw, row.source_sheet)
        if district:
            updates["district"] = district
    for field, raw, getter in (
        ("block", row.block_raw, cache.get_or_create_block),
        ("constituency", row.constituency_raw, cache.get_or_create_constituency),
        ("subdivision", row.subdivision_raw, cache.get_or_create_subdivision),
        ("panchayat", row.panchayat_raw, cache.get_or_create_panchayat),
    ):
        if raw and district:
            value = getter(district, raw[:255])
            if value:
                updates[field] = value
    for field, raw, limit in (
        ("ward_no", row.ward_raw, 255),
        ("location_text", row.location_raw, 500),
        ("gps_location", row.gps_location_raw, 255),
        ("latitude", row.latitude_raw, 40),
        ("longitude", row.longitude_raw, 40),
        ("project_name", row.project_name, 500),
        ("project_group_name", row.project_group_raw, 255),
        ("description", row.description_raw, None),
    ):
        if raw:
            updates[field] = raw[:limit] if limit else raw
    if row.facility_type_raw:
        facility = cache.resolve_facility_from_raw(row.facility_type_raw)
        if facility:
            updates["facility_type"] = facility
            if facility.major_project_class:
                updates["major_project_class"] = facility.major_project_class
    if row.fund_raw:
        scheme = cache.get_or_create_scheme(row.fund_raw)
        if scheme:
            updates["scheme"] = scheme
    status = _import_status(row)
    if status:
        updates["status"] = status
    incoming = _clean_sanction(row.sanction_raw)
    if incoming:
        owner = cache.by_sanction.get(_alias_key(incoming))
        if owner is None or owner is project:
            updates["project_letter_num"] = incoming
    updates["source_file"] = batch.source_filename[:255]
    updates["source_sheet"] = row.source_sheet[:80]
    updates["source_row"] = row.source_row
    return updates


def _rekey_code_project(project: Project, cache: _LookupCache) -> None:
    """Keep natural_key in step with a renamed/moved project without ever
    colliding with another project's (natural_key, seq) pair."""
    district_name = project.district.name_en if project.district else "unknown"
    block_name = project.block.name_en if project.block else ""
    key = _natural_key(
        district_name, block_name, project.location_text or "", project.project_name
    )
    if key == project.natural_key:
        return
    taken = {
        item.natural_key_collision_seq or 0
        for item in cache.by_natural_seq.get(key) or []
        if item is not project
    }
    seq = 0
    while seq in taken:
        seq += 1
    old_key = project.natural_key
    bucket = cache.by_natural_seq.get(old_key) or []
    cache.by_natural_seq[old_key] = [item for item in bucket if item is not project]
    if cache.by_natural.get(old_key) is project:
        del cache.by_natural[old_key]
    project.natural_key = key
    project.natural_key_collision_seq = seq


def _district_display_name(raw: str, sheet_name: str) -> str:
    for candidate in (raw, sheet_name):
        name = re.sub(r"\s+", " ", (candidate or "").strip())[:80]
        if name:
            return name
    return ""


def resolve_district(raw: str, sheet_name: str) -> District | None:
    names = []
    for candidate in (raw, sheet_name):
        name = re.sub(r"\s+", " ", (candidate or "").strip())
        if name:
            names.append(name)
    if not names:
        return None
    keys = {district_key(name) for name in names if district_key(name)}
    name_keys = {name.casefold() for name in names}
    exact = None
    folded = None
    official = None
    for district in District.objects.all():
        label = (district.name_en or "").casefold()
        if exact is None and label in name_keys:
            exact = district
        if keys and district_key(district.name_en) in keys:
            if folded is None:
                folded = district
            if label in OFFICIAL_DISTRICT_KEYS:
                official = district
    return official or folded or exact


def get_or_create_district(raw: str, sheet_name: str) -> District | None:
    hit = resolve_district(raw, sheet_name)
    if hit:
        return hit
    name = _district_display_name(raw, sheet_name)
    if not name:
        return None
    obj, _created = District.objects.get_or_create(name_en=name)
    return obj


def resolve_scheme(raw: str) -> Scheme | None:
    name = re.sub(r"\s+", " ", (raw or "").strip())
    if not name:
        return None
    return (
        Scheme.objects.filter(code__iexact=name).first()
        or Scheme.objects.filter(name_en__iexact=name).first()
    )


def _scheme_code(name: str) -> str:
    code = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").upper()[:32]
    return code or "UNKNOWN"


def get_or_create_scheme(raw: str) -> Scheme | None:
    hit = resolve_scheme(raw)
    if hit:
        return hit
    name = re.sub(r"\s+", " ", (raw or "").strip())[:120]
    if not name:
        return None
    code = _scheme_code(name)
    existing = Scheme.objects.filter(code__iexact=code).first()
    if existing:
        return existing
    obj, _created = Scheme.objects.get_or_create(code=code, defaults={"name_en": name})
    return obj


def resolve_agency(raw: str) -> Agency | None:
    name = re.sub(r"\s+", " ", (raw or "").strip())[:255]
    if not name:
        return None
    hit = Agency.objects.filter(name__iexact=name).first()
    if hit:
        return hit
    return Agency.objects.create(name=name)


def find_agency(raw: str) -> Agency | None:
    name = re.sub(r"\s+", " ", (raw or "").strip())[:255]
    if not name:
        return None
    return Agency.objects.filter(name__iexact=name).first()


def find_block(district: District | None, name: str) -> Block | None:
    name = re.sub(r"\s+", " ", (name or "").strip())
    if not district or not name:
        return None
    hit = Block.objects.filter(district=district, name_en__iexact=name).first()
    if hit:
        return hit
    return None


def find_constituency(district: District | None, name: str) -> Constituency | None:
    name = re.sub(r"\s+", " ", (name or "").strip())
    if not district or not name:
        return None
    hit = Constituency.objects.filter(district=district, name_en__iexact=name).first()
    if hit:
        return hit
    return None


def get_or_create_block(district: District | None, name: str) -> Block | None:
    name = re.sub(r"\s+", " ", (name or "").strip())
    if not district or not name:
        return None
    hit = Block.objects.filter(district=district, name_en__iexact=name).first()
    if hit:
        return hit
    obj, _ = Block.objects.get_or_create(district=district, name_en=name[:255])
    return obj


def get_or_create_constituency(
    district: District | None, name: str
) -> Constituency | None:
    name = re.sub(r"\s+", " ", (name or "").strip())
    if not district or not name:
        return None
    hit = Constituency.objects.filter(district=district, name_en__iexact=name).first()
    if hit:
        return hit
    obj, _ = Constituency.objects.get_or_create(district=district, name_en=name[:255])
    return obj


def get_or_create_subdivision(
    district: District | None, name: str
) -> Subdivision | None:
    name = re.sub(r"\s+", " ", (name or "").strip())
    if not district or not name:
        return None
    hit = Subdivision.objects.filter(district=district, name_en__iexact=name).first()
    if hit:
        return hit
    obj, _ = Subdivision.objects.get_or_create(district=district, name_en=name[:255])
    return obj


def get_or_create_panchayat(district: District | None, name: str) -> Panchayat | None:
    name = re.sub(r"\s+", " ", (name or "").strip())
    if not district or not name:
        return None
    hit = Panchayat.objects.filter(district=district, name_en__iexact=name).first()
    if hit:
        return hit
    obj, _ = Panchayat.objects.get_or_create(district=district, name_en=name[:255])
    return obj


def retain_geo_names(project: Project, district: District | None) -> None:
    if project.constituency_id and district:
        name = project.constituency.name_en
        if project.constituency.district_id != district.id:
            project.constituency = get_or_create_constituency(district, name)
    if project.subdivision_id and district:
        name = project.subdivision.name_en
        if project.subdivision.district_id != district.id:
            project.subdivision = get_or_create_subdivision(district, name)
    if project.block_id and district:
        name = project.block.name_en
        if project.block.district_id != district.id:
            project.block = get_or_create_block(district, name)
    if project.panchayat_id and district:
        name = project.panchayat.name_en
        if project.panchayat.district_id != district.id:
            project.panchayat = get_or_create_panchayat(district, name)


def infer_status(text: str) -> str:
    """Status guessed from Current Status text. Only the old 0015/0018 data
    migrations use it; imports and edits never set Status from Current Status."""
    t = (text or "").lower()
    if "handed over" in t or "handover" in t:
        return "COMPLETED"
    if "completed" in t or t.strip() == "complete":
        return "COMPLETED"
    if "dropped" in t:
        return "DROPPED"
    if re.search(r"(^|[^A-Za-z])land", t):
        return "LAND_ISSUE"
    if "tender" in t:
        return "IN_TENDER"
    if "loa" in t or "agreement" in t:
        return "LOA_ISSUED"
    if "not started" in t or "yet to start" in t or "not yet start" in t:
        return "NOT_STARTED"
    if t:
        return "IN_PROGRESS"
    return ""


def parse_status_text(text: str) -> str:
    """Status column value -> ProjectStatus code, matched exactly against the
    project form's labels (or codes), ignoring case, extra spaces, '-' and '/'.
    A retired status (Handed over, On hold, ...) maps to the status it counts as
    now. Returns "" for unknown text — never a guess."""
    from .views import _status_codes_matching_label, retired_status

    codes = _status_codes_matching_label(text)
    if len(codes) == 1:
        return codes[0]
    retired = retired_status(text)
    return retired[1] if retired else ""


def _import_status(row: ParsedRow) -> str | None:
    """Status for an import row, read only from the Status column — Current
    Status never sets it. Blank or unknown Status returns None so the saved
    status is kept (the preview flags unknown text as UNKNOWN_STATUS)."""
    if row.project_status_raw:
        return parse_status_text(row.project_status_raw) or None
    return None


def create_import_batch(
    *,
    path: Path,
    as_on_date: date,
    user,
    parsed_rows: list[ParsedRow],
    source_filename: str | None = None,
    column_map: dict | None = None,
) -> ImportBatch:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    filename = source_filename or path.name
    batch = ImportBatch.objects.create(
        source_filename=filename,
        file_sha256=digest,
        as_on_date=as_on_date,
        imported_by=user if getattr(user, "is_authenticated", False) else None,
        row_count=len(parsed_rows),
        status=ImportBatchStatus.PENDING,
        column_map=column_map or {},
        mapping_confirmed=False,
    )
    with path.open("rb") as fh:
        batch.upload.save(filename, ContentFile(fh.read()), save=True)

    issues = _collect_import_issues(batch, parsed_rows)
    _store_parsed_rows(batch, parsed_rows, issues)
    return batch


def _flag_project_code_rows(
    batch: ImportBatch, parsed_rows: list[ParsedRow], issues: list[ImportIssue]
) -> None:
    """A Project Code must point at exactly one saved project, else the row is
    skipped — never guessed by name, never turned into a new project."""
    counts: dict[str, int] = {}
    for row in parsed_rows:
        row.skip_reason = ""
        if row.project_code:
            counts[row.project_code] = counts.get(row.project_code, 0) + 1
    if not counts:
        return
    known = set(
        Project.objects.filter(project_code__in=list(counts)).values_list(
            "project_code", flat=True
        )
    )
    for row in parsed_rows:
        code = row.project_code
        if not code:
            continue
        if counts[code] > 1:
            issue_type = "DUPLICATE_PROJECT_CODE"
        elif code not in known:
            issue_type = "UNKNOWN_PROJECT_CODE"
        else:
            continue
        row.skip_reason = issue_type
        issues.append(
            ImportIssue(
                batch=batch,
                source_sheet=row.source_sheet,
                source_row=row.source_row,
                column_name="Project Code",
                raw_value=code,
                issue_type=issue_type,
                severity=IssueSeverity.BLOCKER,
            )
        )


def _collect_import_issues(
    batch: ImportBatch, parsed_rows: list[ParsedRow]
) -> list[ImportIssue]:
    """Build warning rows for unknown masters. Lookups are cached — empty masters
    after a register clear must not re-query / re-suggest on every Excel row."""
    from .views import _status_label, retired_status

    district_cache: dict[tuple[str, str], District | None] = {}
    scheme_cache: dict[str, Scheme | None] = {}
    agency_cache: dict[str, Agency | None] = {}
    block_cache: dict[tuple[int | None, str], Block | None] = {}
    constituency_cache: dict[tuple[int | None, str], Constituency | None] = {}
    block_suggest_cache: dict[tuple[str, str], str] = {}
    constituency_suggest_cache: dict[tuple[str, str], str] = {}
    issues: list[ImportIssue] = []
    _flag_project_code_rows(batch, parsed_rows, issues)

    for row in parsed_rows:
        dkey = ((row.district_raw or "").strip().lower(), row.source_sheet or "")
        if dkey not in district_cache:
            district_cache[dkey] = resolve_district(row.district_raw, row.source_sheet)
        district = district_cache[dkey]
        if district is None:
            name = _district_display_name(row.district_raw, row.source_sheet)
            issues.append(
                ImportIssue(
                    batch=batch,
                    source_sheet=row.source_sheet,
                    source_row=row.source_row,
                    column_name="District Name",
                    raw_value=row.district_raw or row.source_sheet,
                    issue_type="UNKNOWN_DISTRICT_ALIAS",
                    severity=IssueSeverity.WARN,
                    suggested_value=name,
                )
            )

        fund_key = (row.fund_raw or "").strip().lower()
        if fund_key:
            if fund_key not in scheme_cache:
                scheme_cache[fund_key] = resolve_scheme(row.fund_raw)
            if scheme_cache[fund_key] is None:
                issues.append(
                    ImportIssue(
                        batch=batch,
                        source_sheet=row.source_sheet,
                        source_row=row.source_row,
                        column_name="Source of Fund",
                        raw_value=row.fund_raw,
                        issue_type="UNKNOWN_SCHEME",
                        severity=IssueSeverity.WARN,
                        suggested_value=_scheme_code(row.fund_raw),
                    )
                )

        district_label = (
            district.name_en
            if district
            else _district_display_name(row.district_raw, row.source_sheet)
        )
        district_id = district.id if district else None

        block_name = re.sub(r"\s+", " ", (row.block_raw or "").strip())
        if block_name:
            bkey = (district_id, block_name.lower())
            if bkey not in block_cache:
                block_cache[bkey] = find_block(district, block_name)
            if block_cache[bkey] is None:
                skey = (district_label.lower(), block_name.lower())
                if skey not in block_suggest_cache:
                    match = suggest_block(district_label, block_name)
                    block_suggest_cache[skey] = match.suggested or block_name
                issues.append(
                    ImportIssue(
                        batch=batch,
                        source_sheet=row.source_sheet,
                        source_row=row.source_row,
                        column_name="Block",
                        raw_value=row.block_raw,
                        issue_type="UNKNOWN_BLOCK",
                        severity=IssueSeverity.WARN,
                        suggested_value=block_suggest_cache[skey],
                    )
                )

        constituency_name = re.sub(r"\s+", " ", (row.constituency_raw or "").strip())
        if constituency_name:
            ckey = (district_id, constituency_name.lower())
            if ckey not in constituency_cache:
                constituency_cache[ckey] = find_constituency(
                    district, constituency_name
                )
            if constituency_cache[ckey] is None:
                skey = (district_label.lower(), constituency_name.lower())
                if skey not in constituency_suggest_cache:
                    match = suggest_constituency(district_label, constituency_name)
                    constituency_suggest_cache[skey] = (
                        match.suggested or constituency_name
                    )
                issues.append(
                    ImportIssue(
                        batch=batch,
                        source_sheet=row.source_sheet,
                        source_row=row.source_row,
                        column_name="Vidhan Sabha",
                        raw_value=row.constituency_raw,
                        issue_type="UNKNOWN_CONSTITUENCY",
                        severity=IssueSeverity.WARN,
                        suggested_value=constituency_suggest_cache[skey],
                    )
                )

        agency_name = re.sub(r"\s+", " ", (row.agency_raw or "").strip())[:255]
        if agency_name:
            akey = agency_name.lower()
            if akey not in agency_cache:
                agency_cache[akey] = find_agency(agency_name)
            if agency_cache[akey] is None:
                issues.append(
                    ImportIssue(
                        batch=batch,
                        source_sheet=row.source_sheet,
                        source_row=row.source_row,
                        column_name="Name of Agency",
                        raw_value=row.agency_raw,
                        issue_type="UNKNOWN_AGENCY",
                        severity=IssueSeverity.WARN,
                        suggested_value=agency_name,
                    )
                )

        retired = retired_status(row.project_status_raw)
        if not (row.project_status_raw or "").strip():
            issues.append(
                ImportIssue(
                    batch=batch,
                    source_sheet=row.source_sheet,
                    source_row=row.source_row,
                    column_name="Status",
                    raw_value="",
                    issue_type="BLANK_STATUS",
                    severity=IssueSeverity.WARN,
                    suggested_value=(
                        "Status is blank: an existing project keeps its saved "
                        "Status; a new project is saved blank and counted as Others"
                    ),
                )
            )
        elif retired:
            old_label, current = retired
            issues.append(
                ImportIssue(
                    batch=batch,
                    source_sheet=row.source_sheet,
                    source_row=row.source_row,
                    column_name="Status",
                    raw_value=row.project_status_raw,
                    issue_type="RETIRED_STATUS",
                    severity=IssueSeverity.WARN,
                    suggested_value=(
                        f"{_status_label(current)} ('{old_label}' is no longer a "
                        f"status, so it is saved as {_status_label(current)})"
                    )[:255],
                )
            )
        elif row.project_status_raw and not parse_status_text(row.project_status_raw):
            issues.append(
                ImportIssue(
                    batch=batch,
                    source_sheet=row.source_sheet,
                    source_row=row.source_row,
                    column_name="Status",
                    raw_value=row.project_status_raw,
                    issue_type="UNKNOWN_STATUS",
                    severity=IssueSeverity.WARN,
                )
            )

        for issue in row.issues:
            issues.append(
                ImportIssue(
                    batch=batch,
                    source_sheet=row.source_sheet,
                    source_row=row.source_row,
                    column_name=issue.column_name,
                    raw_value=issue.raw_value,
                    issue_type=issue.issue_type,
                    severity=issue.severity,
                )
            )
    return issues


def _store_parsed_rows(
    batch: ImportBatch, parsed_rows: list[ParsedRow], issues: list[ImportIssue]
) -> None:
    ImportIssue.objects.bulk_create(issues, batch_size=500)
    batch.warning_count = len(issues)
    batch.parsed_rows = [_parsed_row_to_dict(row) for row in parsed_rows]
    batch.row_count = len(parsed_rows)
    batch.save(update_fields=["warning_count", "parsed_rows", "row_count"])


def _json_decimal(value) -> str | None:
    if value is None:
        return None
    return str(value)


def _parse_decimal(value) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _parsed_row_to_dict(row: ParsedRow) -> dict:
    return {
        "source_sheet": row.source_sheet,
        "source_row": row.source_row,
        "district_raw": row.district_raw,
        "constituency_raw": row.constituency_raw,
        "subdivision_raw": row.subdivision_raw,
        "block_raw": row.block_raw,
        "panchayat_raw": row.panchayat_raw,
        "ward_raw": row.ward_raw,
        "location_raw": row.location_raw,
        "gps_location_raw": row.gps_location_raw,
        "latitude_raw": row.latitude_raw,
        "longitude_raw": row.longitude_raw,
        "project_name": row.project_name,
        "fund_raw": row.fund_raw,
        "facility_type_raw": row.facility_type_raw,
        "aa_raw": row.aa_raw,
        "aa_value": _json_decimal(row.aa_value),
        "agency_raw": row.agency_raw,
        "agreement_raw": row.agreement_raw,
        "agreement_value": _json_decimal(row.agreement_value),
        "start_raw": row.start_raw,
        "completion_raw": row.completion_raw,
        "physical_pct": _json_decimal(row.physical_pct),
        "financial_pct": _json_decimal(row.financial_pct),
        "pct_scale": row.pct_scale,
        "status_text": row.status_text,
        "remarks": row.remarks,
        "expected_completion_raw": row.expected_completion_raw,
        "sanction_raw": row.sanction_raw,
        "project_code": row.project_code,
        "skip_reason": row.skip_reason,
        "revised_aa_raw": row.revised_aa_raw,
        "revised_aa_value": _json_decimal(row.revised_aa_value),
        "nit_publish_raw": row.nit_publish_raw,
        "tec_completed_raw": row.tec_completed_raw,
        "financial_complete_raw": row.financial_complete_raw,
        "loa_issued_raw": row.loa_issued_raw,
        "revised_amount_raw": row.revised_amount_raw,
        "revised_amount_value": _json_decimal(row.revised_amount_value),
        "agreement_date_raw": row.agreement_date_raw,
        "work_order_date_raw": row.work_order_date_raw,
        "duration_months_raw": row.duration_months_raw,
        "project_group_raw": row.project_group_raw,
        "description_raw": row.description_raw,
        "project_status_raw": row.project_status_raw,
        "revised_aa_date_raw": row.revised_aa_date_raw,
        "revised_aa_comments": row.revised_aa_comments,
        "aa_amount_comments": row.aa_amount_comments,
        "nit_publish_comment": row.nit_publish_comment,
        "tec_completed_comment": row.tec_completed_comment,
        "financial_complete_comment": row.financial_complete_comment,
        "loa_issued_note": row.loa_issued_note,
        "duration_actual_raw": row.duration_actual_raw,
        "agency_notes": row.agency_notes,
        "agreement_amount_comments": row.agreement_amount_comments,
        "bill_submitted_date_raw": row.bill_submitted_date_raw,
        "bill_date_raw": row.bill_date_raw,
        "bill_reimbursed_date_raw": row.bill_reimbursed_date_raw,
        "bill_amount_hq_raw": row.bill_amount_hq_raw,
        "bill_amount_hq_value": _json_decimal(row.bill_amount_hq_value),
        "bill_remarks": row.bill_remarks,
        "expenditure_raw": row.expenditure_raw,
        "expenditure_value": _json_decimal(row.expenditure_value),
        "expenditure_as_of_month_raw": row.expenditure_as_of_month_raw,
        "fund_requirement_raw": row.fund_requirement_raw,
        "fund_requirement_value": _json_decimal(row.fund_requirement_value),
        "fund_required_month_raw": row.fund_required_month_raw,
        "forecast_remarks": row.forecast_remarks,
        "land_issue_details": row.land_issue_details,
        "monthly_fund_requirements": [
            {
                "month": item.month.isoformat(),
                "raw_value": item.raw_value,
                "value": _json_decimal(item.value),
            }
            for item in row.monthly_fund_requirements
        ],
    }


def _parsed_row_from_dict(data: dict) -> ParsedRow:
    return ParsedRow(
        source_sheet=data.get("source_sheet") or "",
        source_row=int(data.get("source_row") or 0),
        district_raw=data.get("district_raw") or "",
        constituency_raw=data.get("constituency_raw") or "",
        subdivision_raw=data.get("subdivision_raw") or "",
        block_raw=data.get("block_raw") or "",
        panchayat_raw=data.get("panchayat_raw") or "",
        ward_raw=data.get("ward_raw") or "",
        location_raw=data.get("location_raw") or "",
        gps_location_raw=data.get("gps_location_raw") or "",
        latitude_raw=data.get("latitude_raw") or "",
        longitude_raw=data.get("longitude_raw") or "",
        project_name=data.get("project_name") or "",
        fund_raw=data.get("fund_raw") or "",
        facility_type_raw=data.get("facility_type_raw") or "",
        aa_raw=data.get("aa_raw") or "",
        aa_value=_parse_decimal(data.get("aa_value")),
        agency_raw=data.get("agency_raw") or "",
        agreement_raw=data.get("agreement_raw") or "",
        agreement_value=(
            _parse_decimal(data.get("agreement_value"))
            if data.get("agreement_value") not in (None, "")
            else parse_number(data.get("agreement_raw") or "")[0]
        ),
        start_raw=data.get("start_raw") or "",
        completion_raw=data.get("completion_raw") or "",
        physical_pct=_parse_decimal(data.get("physical_pct")),
        financial_pct=_parse_decimal(data.get("financial_pct")),
        pct_scale=data.get("pct_scale") or "AS_GIVEN",
        status_text=data.get("status_text") or "",
        remarks=data.get("remarks") or "",
        expected_completion_raw=data.get("expected_completion_raw") or "",
        sanction_raw=data.get("sanction_raw") or "",
        project_code=data.get("project_code") or "",
        skip_reason=data.get("skip_reason") or "",
        revised_aa_raw=data.get("revised_aa_raw") or "",
        revised_aa_value=_parse_decimal(data.get("revised_aa_value")),
        nit_publish_raw=data.get("nit_publish_raw") or "",
        tec_completed_raw=data.get("tec_completed_raw") or "",
        financial_complete_raw=data.get("financial_complete_raw") or "",
        loa_issued_raw=data.get("loa_issued_raw") or "",
        revised_amount_raw=data.get("revised_amount_raw") or "",
        revised_amount_value=_parse_decimal(data.get("revised_amount_value")),
        agreement_date_raw=data.get("agreement_date_raw") or "",
        work_order_date_raw=data.get("work_order_date_raw") or "",
        duration_months_raw=data.get("duration_months_raw") or "",
        project_group_raw=data.get("project_group_raw") or "",
        description_raw=data.get("description_raw") or "",
        project_status_raw=data.get("project_status_raw") or "",
        revised_aa_date_raw=data.get("revised_aa_date_raw") or "",
        revised_aa_comments=data.get("revised_aa_comments") or "",
        aa_amount_comments=data.get("aa_amount_comments") or "",
        nit_publish_comment=data.get("nit_publish_comment") or "",
        tec_completed_comment=data.get("tec_completed_comment") or "",
        financial_complete_comment=data.get("financial_complete_comment") or "",
        loa_issued_note=data.get("loa_issued_note") or "",
        duration_actual_raw=data.get("duration_actual_raw") or "",
        agency_notes=data.get("agency_notes") or "",
        agreement_amount_comments=data.get("agreement_amount_comments") or "",
        bill_submitted_date_raw=data.get("bill_submitted_date_raw") or "",
        bill_date_raw=data.get("bill_date_raw") or "",
        bill_reimbursed_date_raw=data.get("bill_reimbursed_date_raw") or "",
        bill_amount_hq_raw=data.get("bill_amount_hq_raw") or "",
        bill_amount_hq_value=_parse_decimal(data.get("bill_amount_hq_value")),
        bill_remarks=data.get("bill_remarks") or "",
        expenditure_raw=data.get("expenditure_raw") or "",
        expenditure_value=_parse_decimal(data.get("expenditure_value")),
        expenditure_as_of_month_raw=data.get("expenditure_as_of_month_raw") or "",
        fund_requirement_raw=data.get("fund_requirement_raw") or "",
        fund_requirement_value=_parse_decimal(data.get("fund_requirement_value")),
        fund_required_month_raw=data.get("fund_required_month_raw") or "",
        forecast_remarks=data.get("forecast_remarks") or "",
        land_issue_details=data.get("land_issue_details") or "",
        monthly_fund_requirements=[
            ParsedMonthlyFundRequirement(
                month=parse_month(item.get("month")),
                raw_value=item.get("raw_value") or "",
                value=_parse_decimal(item.get("value")),
            )
            for item in (data.get("monthly_fund_requirements") or [])
            if parse_month(item.get("month"))
        ],
    )


def _ensure_parsed_rows(batch: ImportBatch) -> list:
    payload = batch.parsed_rows
    if payload:
        return payload
    upload = batch.upload
    path = upload.path if upload else ""
    if not path or not Path(path).exists():
        raise ValueError("Import file is missing. Re-upload the workbook.")
    parsed = parse_district_wise(path, column_map=batch.column_map or None)
    payload = [_parsed_row_to_dict(row) for row in parsed]
    batch.parsed_rows = payload
    batch.row_count = len(parsed)
    batch.save(update_fields=["parsed_rows", "row_count", "updated_date"])
    return payload


def _batch_result(batch: ImportBatch) -> dict:
    return {
        "created": batch.created_count,
        "updated": batch.updated_count,
        "snapshots": batch.snapshot_count,
        "skipped": batch.skipped_count,
        "processed": batch.processed_count,
        "row_count": batch.row_count,
        "done": batch.status == ImportBatchStatus.APPLIED,
    }


def _log_import_applied(batch: ImportBatch):
    if ActivityEvent.objects.filter(
        entity_type="import_batch",
        entity_id=batch.id,
        source=ActivitySource.IMPORT,
    ).exists():
        return
    summary = (
        f"Applied: {batch.created_count} created, {batch.updated_count} updated, "
        f"{batch.snapshot_count} snapshots, {batch.skipped_count} skipped."
    )
    record_activity(
        actor=batch.imported_by,
        source=ActivitySource.IMPORT,
        entity_type="import_batch",
        entity_id=batch.id,
        entity_label=batch.source_filename,
        new_value=summary,
        meta={
            "batch_id": batch.id,
            "created": batch.created_count,
            "updated": batch.updated_count,
            "snapshots": batch.snapshot_count,
            "skipped": batch.skipped_count,
        },
    )


class _LookupCache:
    def __init__(self):
        self._loaded = False
        self.districts_by_name: dict[str, District] = {}
        self.schemes_by_name: dict[str, Scheme] = {}
        self.facilities: dict[str, FacilityType] = {}
        self.facilities_by_label: dict[str, FacilityType] = {}
        self.agencies: dict[str, Agency] = {}
        self.blocks: dict[tuple[int, str], Block] = {}
        self.constituencies: dict[tuple[int, str], Constituency] = {}
        self.subdivisions: dict[tuple[int, str], Subdivision] = {}
        self.panchayats: dict[tuple[int, str], Panchayat] = {}
        self._projects_loaded = False
        self.by_natural: dict[str, Project] = {}
        self.by_natural_seq: dict[str, list[Project]] = {}
        self.natural_used: dict[str, int] = {}
        self._collision_seeded = False
        self.by_sanction: dict[str, Project] = {}
        self.by_code: dict[str, Project] = {}
        self.by_name: dict[tuple[int, str], list[Project]] = {}
        self.by_name_loc: dict[tuple[int, str, str], list[Project]] = {}
        self.by_name_block: dict[tuple[int, str, str], list[Project]] = {}

    def ensure_loaded(self):
        if self._loaded:
            return
        for district in District.objects.all():
            self.districts_by_name[_alias_key(district.name_en)] = district
            folded = district_key(district.name_en)
            if folded:
                self.districts_by_name[folded] = district
        for scheme in Scheme.objects.all():
            self.schemes_by_name[_alias_key(scheme.code)] = scheme
            self.schemes_by_name[_alias_key(scheme.name_en)] = scheme
        self.facilities = {}
        self.facilities_by_label = {}
        for item in FacilityType.objects.all():
            self._index_facility(item)
        for agency in Agency.objects.all():
            self.agencies[_alias_key(agency.name)] = agency
        for block in Block.objects.all():
            self.blocks[(block.district_id, block.name_en.lower())] = block
        for constituency in Constituency.objects.all():
            self.constituencies[
                (constituency.district_id, constituency.name_en.lower())
            ] = constituency
        for subdivision in Subdivision.objects.all():
            self.subdivisions[
                (subdivision.district_id, subdivision.name_en.lower())
            ] = subdivision
        for panchayat in Panchayat.objects.all():
            self.panchayats[(panchayat.district_id, panchayat.name_en.lower())] = (
                panchayat
            )
        self._loaded = True

    def resolve_district(self, raw: str, sheet_name: str) -> District | None:
        self.ensure_loaded()
        for source in (raw, sheet_name):
            folded = district_key(source)
            if folded:
                hit = self.districts_by_name.get(folded)
                if hit:
                    return hit
            alias = _alias_key(source)
            if alias:
                hit = self.districts_by_name.get(alias)
                if hit:
                    return hit
        return None

    def get_or_create_district(self, raw: str, sheet_name: str) -> District | None:
        self.ensure_loaded()
        hit = self.resolve_district(raw, sheet_name)
        if hit:
            return hit
        obj = get_or_create_district(raw, sheet_name)
        if not obj:
            return None
        for candidate in (
            _alias_key(raw),
            _alias_key(sheet_name),
            _alias_key(obj.name_en),
            district_key(raw),
            district_key(sheet_name),
            district_key(obj.name_en),
        ):
            if candidate:
                self.districts_by_name[candidate] = obj
        return obj

    def resolve_scheme(self, raw: str) -> Scheme | None:
        self.ensure_loaded()
        key = _alias_key(raw)
        if not key:
            return None
        return self.schemes_by_name.get(key)

    def get_or_create_scheme(self, raw: str) -> Scheme | None:
        self.ensure_loaded()
        key = _alias_key(raw)
        if not key:
            return None
        cached = self.schemes_by_name.get(key)
        if cached:
            return cached
        obj = get_or_create_scheme(raw)
        if not obj:
            return None
        self.schemes_by_name[_alias_key(obj.code)] = obj
        self.schemes_by_name[_alias_key(obj.name_en)] = obj
        self.schemes_by_name[key] = obj
        return obj

    def _index_facility(self, obj: FacilityType) -> None:
        if not obj:
            return
        self.facilities[obj.code] = obj
        for candidate in (obj.code, obj.name_en, *(obj.name_aliases or [])):
            key = _alias_key(str(candidate))
            if key:
                self.facilities_by_label[key] = obj

    def get_or_create_facility(self, code: str, major: str = "") -> FacilityType | None:
        self.ensure_loaded()
        if not code:
            return None
        cached = self.facilities.get(code) or self.facilities_by_label.get(
            _alias_key(code)
        )
        if cached:
            return cached
        obj = FacilityType.objects.filter(code__iexact=code).first()
        if obj is None:
            obj, _created = FacilityType.objects.get_or_create(
                code=code[:40],
                defaults={
                    "name_en": code[:120],
                    "major_project_class": (major or "")[:32],
                },
            )
        self._index_facility(obj)
        return obj

    def resolve_facility_from_raw(self, raw: str) -> FacilityType | None:
        """Match Excel Facility Type text; create when unknown (cleanup-style)."""
        self.ensure_loaded()
        text = re.sub(r"\s+", " ", (raw or "").strip())
        if not text:
            return None
        key = _alias_key(text)
        cached = self.facilities_by_label.get(key)
        if cached:
            return cached
        obj = FacilityType.objects.filter(name_en__iexact=text).first()
        if obj is None:
            obj = FacilityType.objects.filter(code__iexact=text).first()
        if obj is None:
            code = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").upper()[:40]
            obj, _created = FacilityType.objects.get_or_create(
                code=code or "UNKNOWN",
                defaults={"name_en": text[:120]},
            )
        self._index_facility(obj)
        return obj

    def resolve_agency(self, raw: str) -> Agency | None:
        self.ensure_loaded()
        name = re.sub(r"\s+", " ", (raw or "").strip())[:255]
        if not name:
            return None
        key = _alias_key(name)
        cached = self.agencies.get(key)
        if cached:
            return cached
        hit = Agency.objects.filter(name__iexact=name).first()
        agency = hit or Agency.objects.create(name=name)
        self.agencies[key] = agency
        return agency

    def get_or_create_block(self, district: District | None, name: str) -> Block | None:
        self.ensure_loaded()
        name = re.sub(r"\s+", " ", name.strip())
        if not district or not name:
            return None
        key = (district.id, name.lower())
        cached = self.blocks.get(key)
        if cached:
            return cached
        obj, _ = Block.objects.get_or_create(district=district, name_en=name)
        self.blocks[key] = obj
        return obj

    def get_or_create_constituency(
        self, district: District | None, name: str
    ) -> Constituency | None:
        self.ensure_loaded()
        name = re.sub(r"\s+", " ", name.strip())
        if not district or not name:
            return None
        key = (district.id, name.lower())
        cached = self.constituencies.get(key)
        if cached:
            return cached
        obj, _ = Constituency.objects.get_or_create(district=district, name_en=name)
        self.constituencies[key] = obj
        return obj

    def get_or_create_subdivision(
        self, district: District | None, name: str
    ) -> Subdivision | None:
        self.ensure_loaded()
        name = re.sub(r"\s+", " ", name.strip())
        if not district or not name:
            return None
        key = (district.id, name.lower())
        cached = self.subdivisions.get(key)
        if cached:
            return cached
        obj, _ = Subdivision.objects.get_or_create(district=district, name_en=name)
        self.subdivisions[key] = obj
        return obj

    def get_or_create_panchayat(
        self, district: District | None, name: str
    ) -> Panchayat | None:
        self.ensure_loaded()
        name = re.sub(r"\s+", " ", name.strip())
        if not district or not name:
            return None
        key = (district.id, name.lower())
        cached = self.panchayats.get(key)
        if cached:
            return cached
        obj, _ = Panchayat.objects.get_or_create(district=district, name_en=name)
        self.panchayats[key] = obj
        return obj

    def ensure_projects_loaded(self):
        self.ensure_loaded()
        if self._projects_loaded:
            return
        for project in Project.objects.select_related("district", "block"):
            self.index_project(project)
        self._projects_loaded = True

    def next_collision_seq(self, natural_key: str) -> int:
        seq = self.natural_used.get(natural_key, 0)
        self.natural_used[natural_key] = seq + 1
        return seq

    def find_by_natural_seq(self, natural_key: str, seq: int) -> Project | None:
        for item in self.by_natural_seq.get(natural_key) or []:
            if (item.natural_key_collision_seq or 0) == seq:
                return item
        return None

    def seed_collision_counts(self, rows: list[ParsedRow]):
        if self._collision_seeded:
            return
        self._collision_seeded = True
        for row in rows:
            _district, natural_key = _row_identity(row, self)
            self.natural_used[natural_key] = self.natural_used.get(natural_key, 0) + 1

    def index_project(self, project: Project):
        key = project.natural_key
        seq = getattr(project, "natural_key_collision_seq", 0) or 0
        bucket = self.by_natural_seq.setdefault(key, [])
        for i, item in enumerate(bucket):
            if item is project or (item.natural_key_collision_seq or 0) == seq:
                bucket[i] = project
                break
        else:
            bucket.append(project)
        current = self.by_natural.get(key)
        if current is None or (
            getattr(current, "natural_key_collision_seq", 0) and not seq
        ):
            self.by_natural[key] = project
        sanction = _clean_sanction(project.project_letter_num or "")
        if sanction:
            self.by_sanction[_alias_key(sanction)] = project
        if project.project_code:
            self.by_code[project.project_code] = project
        district_id = project.district_id
        if not district_id:
            return
        name = slug(project.project_name)
        loc = slug(project.location_text or "")
        block = slug(project.block.name_en if project.block else "")
        _append_unique(self.by_name, (district_id, name), project)
        _append_unique(self.by_name_loc, (district_id, name, loc), project)
        _append_unique(self.by_name_block, (district_id, name, block), project)

    def find_project(
        self,
        district: District | None,
        row: ParsedRow,
        natural_key: str,
        seq: int = 0,
    ) -> Project | None:
        self.ensure_projects_loaded()
        sanction = _clean_sanction(row.sanction_raw)
        if sanction:
            hit = self.by_sanction.get(_alias_key(sanction))
            if hit:
                hit_seq = getattr(hit, "natural_key_collision_seq", 0) or 0
                if seq == 0 or (hit.natural_key == natural_key and hit_seq == seq):
                    return hit
        hit = self.find_by_natural_seq(natural_key, seq)
        if hit:
            return hit
        if seq or not district:
            return None
        name = slug(row.project_name)
        loc = slug(row.location_raw)
        block = slug(row.block_raw)
        if loc:
            loc_hits = list(self.by_name_loc.get((district.id, name, loc)) or [])
            if block:
                loc_hits = [
                    item
                    for item in loc_hits
                    if slug(item.block.name_en if item.block else "") in ("", block)
                ]
            if len(loc_hits) == 1:
                return loc_hits[0]
            return None
        if block:
            block_hits = list(self.by_name_block.get((district.id, name, block)) or [])
            empty_loc = [
                item for item in block_hits if not slug(item.location_text or "")
            ]
            candidates = empty_loc or block_hits
            if len(candidates) == 1:
                return candidates[0]
            return None
        name_hits = [
            item
            for item in (self.by_name.get((district.id, name)) or [])
            if not slug(item.location_text or "")
            and not slug(item.block.name_en if item.block else "")
        ]
        if len(name_hits) == 1:
            return name_hits[0]
        return None

    def take_natural_key(self, project: Project, natural_key: str):
        seq = getattr(project, "natural_key_collision_seq", 0) or 0
        if seq == 0:
            occupied = self.by_natural.get(natural_key)
            if occupied is not None and occupied is not project:
                return
            old = project.natural_key
            if old in self.by_natural and self.by_natural[old] is project:
                del self.by_natural[old]
            project.natural_key = natural_key
            self.by_natural[natural_key] = project
        else:
            project.natural_key = natural_key
        self.index_project(project)


def _drop_blank(values: dict) -> dict:
    return {key: value for key, value in values.items() if value not in (None, "")}


def _matches_latest(model, project: Project, date_field: str, values: dict) -> bool:
    """True when the newest saved row already holds these (non-blank) values,
    so re-uploading an unchanged download adds no duplicate snapshot."""
    values = _drop_blank(values)
    if not values:
        return True
    latest = (
        model.objects.filter(project=project)
        .order_by(F(date_field).desc(nulls_last=True), "-id")
        .first()
    )
    if latest is None:
        return False
    return all(getattr(latest, field) == value for field, value in values.items())


def _update_or_create_latest(
    model, project: Project, defaults: dict, *, keep_blank: bool = False, **lookup
):
    if keep_blank:
        defaults = _drop_blank(defaults)
    row = model.objects.filter(project=project, **lookup).order_by("-id").first()
    if row is None:
        return model.objects.create(project=project, **lookup, **defaults)
    for field, value in defaults.items():
        if field == "created_by":
            continue
        setattr(row, field, value)
    row.save()
    return row


def _cr_to_rupees(value: Decimal | None) -> Decimal | None:
    return value * CR_TO_RUPEES if value is not None else None


def _amount_field(name: str, crore: Decimal | None) -> dict:
    """{name: rupees}, or {} when the cell had no number (blank or text only).

    Leaving the field out keeps the saved amount, on rows with or without a
    Project Code. A new row gets no amount.
    """
    return {} if crore is None else {name: _cr_to_rupees(crore)}


def _sync_import_lifecycle(
    project: Project,
    row: ParsedRow,
    batch: ImportBatch,
    cache: _LookupCache,
    *,
    keep_blank: bool = False,
) -> bool:
    """Write one parsed register row into the lifecycle tables.

    keep_blank (Project Code rows): blank cells keep saved values, and dated
    snapshots (progress, expenditure, land issue) are only added when the
    value actually changed — so re-uploading a download never duplicates data.

    On every row, an A.A., Revised A.A. or Agreement Amount cell with no number
    keeps the saved amount (see _amount_field).

    Returns True when a progress row was written for batch.as_on_date.
    """
    actor = batch.imported_by
    audit = {"created_by": actor, "updated_by": actor}
    if row.aa_value is not None or row.aa_raw or row.aa_amount_comments:
        _update_or_create_latest(
            AdministrativeApproval,
            project,
            {
                **_amount_field("amount", row.aa_value),
                "remarks": row.aa_amount_comments or "",
                **audit,
            },
            keep_blank=keep_blank,
        )
    # Text-only Revised A.A. / Revised Amount cells have no value, only wording
    # in revised_aa_comments; save it like the A.A. block does.
    if (
        row.revised_aa_value is not None
        or row.revised_aa_raw
        or row.revised_aa_comments
    ):
        _update_or_create_latest(
            AdministrativeRevision,
            project,
            {
                **_amount_field("revised_amount", row.revised_aa_value),
                "letter_date": parse_date(row.revised_aa_date_raw),
                "remarks": row.revised_aa_comments,
                **audit,
            },
            keep_blank=keep_blank,
        )
    if row.revised_amount_value is not None or row.revised_amount_raw:
        _update_or_create_latest(
            TechnicalRevision,
            project,
            {"revised_amount": _cr_to_rupees(row.revised_amount_value), **audit},
            keep_blank=keep_blank,
        )

    tender_values = (
        row.nit_publish_raw,
        row.tec_completed_raw,
        row.financial_complete_raw,
        row.loa_issued_raw,
        row.nit_publish_comment,
        row.tec_completed_comment,
        row.financial_complete_comment,
        row.loa_issued_note,
    )
    if any(tender_values):
        loa_text = (row.loa_issued_note or row.loa_issued_raw or "").strip().lower()
        loa_date = parse_date(row.loa_issued_raw)
        _update_or_create_latest(
            TenderDetail,
            project,
            {
                "nit_publish_date": parse_date(row.nit_publish_raw),
                "nit_remarks": row.nit_publish_comment or "",
                "technical_evaluation_completed": parse_date(row.tec_completed_raw),
                "tender_evaluation_remarks": row.tec_completed_comment or "",
                "financial_bid_completed": parse_date(row.financial_complete_raw),
                "financial_bid_remarks": row.financial_complete_comment or "",
                "loa_issued": (
                    "Yes"
                    if loa_date or loa_text in {"yes", "y"}
                    else ("No" if loa_text in {"no", "n"} else "")
                ),
                "loa_issue_date": loa_date,
                **audit,
            },
            keep_blank=keep_blank,
        )

    expected_completion = parse_date(row.expected_completion_raw)
    if expected_completion:
        _update_or_create_latest(
            SupplementaryDetail,
            project,
            {"expected_completion": expected_completion, **audit},
        )

    progressed = False
    physical = {
        "physical_pct": row.physical_pct,
        "remarks": row.status_text,
        "update_remarks": row.remarks,
    }
    if (row.physical_pct is not None or row.status_text or row.remarks) and not (
        keep_blank
        and _matches_latest(PhysicalProgress, project, "report_date", physical)
    ):
        _update_or_create_latest(
            PhysicalProgress,
            project,
            {**physical, **audit},
            keep_blank=keep_blank,
            report_date=batch.as_on_date,
        )
        progressed = True
    financial = {"financial_pct": row.financial_pct}
    if row.financial_pct is not None and not (
        keep_blank
        and _matches_latest(FinancialProgress, project, "report_date", financial)
    ):
        _update_or_create_latest(
            FinancialProgress,
            project,
            {**financial, "remarks": row.remarks, **audit},
            keep_blank=keep_blank,
            report_date=batch.as_on_date,
        )
        progressed = True
    spent = _cr_to_rupees(row.expenditure_value)
    if (
        spent is not None
        and spent >= 0
        and not (
            keep_blank
            and _matches_latest(
                ProjectMilestone,
                project,
                "as_on_date",
                {"expenditure_amount": spent},
            )
        )
    ):
        spent_on = parse_month(row.expenditure_as_of_month_raw) or batch.as_on_date
        _update_or_create_latest(
            ProjectMilestone,
            project,
            {
                "expenditure_amount": spent,
                "physical_pct": row.physical_pct,
                "financial_pct": row.financial_pct,
                "work_details": row.status_text or "",
                **audit,
            },
            keep_blank=keep_blank,
            as_on_date=spent_on,
        )

    bill_date = parse_date(row.bill_submitted_date_raw)
    has_bill = (
        row.bill_amount_hq_value is not None
        or row.bill_amount_hq_raw
        or bill_date
        or row.bill_date_raw
        or row.bill_reimbursed_date_raw
        or row.bill_remarks
    )
    if has_bill and keep_blank and not bill_date:
        # No bill date to key on: only add a bill when the amount is new.
        has_bill = not _matches_latest(
            ProjectBill,
            project,
            "submitted_date",
            {"amount_submitted_hq": _cr_to_rupees(row.bill_amount_hq_value)},
        )
    if has_bill:
        amount = _cr_to_rupees(row.bill_amount_hq_value)
        bill = _update_or_create_latest(
            ProjectBill,
            project,
            {
                "amount_submitted_hq": amount,
                "ra_bill_date": parse_date(row.bill_date_raw),
                "remarks": row.bill_remarks or "",
                **audit,
            },
            keep_blank=keep_blank,
            submitted_date=bill_date or batch.as_on_date,
        )
        reimbursed = parse_date(row.bill_reimbursed_date_raw)
        if reimbursed:
            _update_or_create_latest(
                ProjectBillPayment,
                project,
                {"amount_paid": amount, **audit},
                bill=bill,
                payment_date=reimbursed,
            )

    unchanged = False
    if row.land_issue_details:
        category, _ = IssueCategory.objects.get_or_create(
            name="Land Issue", defaults={"is_active": True}
        )
        latest_land_issue = (
            ProjectIssue.objects.filter(project=project, issue_type=category)
            .order_by("-reported_on", "-id")
            .values_list("issue_details", flat=True)
            .first()
        )
        # Same text as the latest land issue: nothing new to log.
        unchanged = keep_blank and latest_land_issue == row.land_issue_details
    if row.land_issue_details and not unchanged:
        _update_or_create_latest(
            ProjectIssue,
            project,
            {
                "issue_details": row.land_issue_details,
                "resolution_status": ProjectIssue.ResolutionStatus.OPEN,
                **audit,
            },
            issue_type=category,
            reported_on=batch.as_on_date,
        )

    agreement_values = {
        "agency": cache.resolve_agency(row.agency_raw),
        "agency_notes": row.agency_notes or "",
        **_amount_field("agreement_amount", row.agreement_value),
        "agreement_amount_comments": row.agreement_amount_comments or "",
        "agreement_date": parse_date(row.agreement_date_raw),
        "work_order_date": parse_date(row.work_order_date_raw),
        "start_date": parse_date(row.start_raw),
        "completion_date": parse_date(row.completion_raw) or expected_completion,
        "duration_months": _duration_months(row),
    }
    if keep_blank:
        agreement_values = _drop_blank(agreement_values)
    if any(value not in (None, "") for value in agreement_values.values()):
        from .projections import sync_import_agreement

        sync_import_agreement(project.id, agreement_values)
    return progressed


def _duration_months(row: ParsedRow) -> int | None:
    for raw in (row.duration_months_raw, row.duration_actual_raw):
        match = re.search(r"\d+", raw or "")
        if match and int(match.group()) > 0:
            return int(match.group())
    return None


def _apply_rows(
    batch: ImportBatch,
    rows: list[ParsedRow],
    cache: _LookupCache,
    prior_rows: list[ParsedRow] | None = None,
) -> dict:
    from .consultant_allocation import allocate_next_design_consultant

    cache.ensure_loaded()
    cache.seed_collision_counts(
        [row for row in (prior_rows or []) if not row.project_code]
    )
    cache.ensure_projects_loaded()
    skipped = 0
    prepared: list[tuple[ParsedRow, str, int, dict, District | None]] = []
    code_rows: list[tuple[ParsedRow, Project, dict]] = []
    for row in rows:
        if row.skip_reason:
            skipped += 1
            continue
        if row.project_code:
            project = cache.by_code.get(row.project_code)
            if project is None:
                # Deleted between upload and apply — never guess a match.
                skipped += 1
                continue
            code_rows.append(
                (row, project, _code_row_updates(batch, row, project, cache))
            )
            continue
        district, natural_key = _row_identity(row, cache)
        facility = cache.resolve_facility_from_raw(row.facility_type_raw)
        if facility:
            major = facility.major_project_class or ""
        else:
            facility_code, major = classify_facility(row.project_name, row.location_raw)
            facility = cache.get_or_create_facility(facility_code, major)
        scheme = cache.get_or_create_scheme(row.fund_raw)
        block = cache.get_or_create_block(district, row.block_raw[:255])
        constituency = cache.get_or_create_constituency(
            district, row.constituency_raw[:255]
        )
        subdivision = cache.get_or_create_subdivision(
            district, row.subdivision_raw[:255]
        )
        panchayat = cache.get_or_create_panchayat(district, row.panchayat_raw[:255])
        # Same district/block/location/name can appear more than once in the
        # workbook (e.g. multiple UHWC in one Nagar Nigam). Each Excel row is
        # its own project — collision seq keeps natural_key unique.
        seq = cache.next_collision_seq(natural_key)
        defaults = {
            "facility_type": facility,
            "scheme": scheme,
            "district": district,
            "constituency": constituency,
            "subdivision": subdivision,
            "block": block,
            "panchayat": panchayat,
            "ward_no": row.ward_raw[:255],
            "location_text": row.location_raw[:500],
            "gps_location": row.gps_location_raw[:255],
            "latitude": row.latitude_raw[:40],
            "longitude": row.longitude_raw[:40],
            "project_name": row.project_name[:500],
            "major_project_class": major
            or (facility.major_project_class if facility else ""),
            "source_file": batch.source_filename[:255],
            "source_sheet": row.source_sheet[:80],
            "source_row": row.source_row,
        }
        if row.project_group_raw:
            defaults["project_group_name"] = row.project_group_raw[:255]
        if row.description_raw:
            defaults["description"] = row.description_raw
        status = _import_status(row)
        if status is not None:
            defaults["status"] = status
        prepared.append((row, natural_key, seq, defaults, district))

    cache.ensure_projects_loaded()
    now = timezone.now()
    to_create: list[Project] = []
    to_update: list[Project] = []
    seen: dict[tuple[str, int], Project] = {}
    update_ids: set[int] = set()
    for _row, project, updates in code_rows:
        for field, value in updates.items():
            setattr(project, field, value)
        _rekey_code_project(project, cache)
        cache.index_project(project)
        project.updated_date = now
        if project.pk not in update_ids:
            to_update.append(project)
            update_ids.add(project.pk)
    for row, natural_key, seq, defaults, district in prepared:
        slot = (natural_key, seq)
        project = seen.get(slot) or cache.find_project(district, row, natural_key, seq)
        incoming = _clean_sanction(row.sanction_raw)
        if project:
            owner = cache.by_sanction.get(_alias_key(incoming)) if incoming else None
            if incoming and (owner is None or owner is project):
                defaults["project_letter_num"] = incoming
            else:
                defaults["project_letter_num"] = project.project_letter_num
            for field, value in defaults.items():
                setattr(project, field, value)
            cache.take_natural_key(project, natural_key)
            cache.index_project(project)
            project.updated_date = now
            if project.pk and project.pk not in update_ids:
                to_update.append(project)
                update_ids.add(project.pk)
            seen[slot] = project
        else:
            if incoming and cache.by_sanction.get(_alias_key(incoming)):
                incoming = None
            defaults["project_letter_num"] = incoming
            # A new project with a blank or unknown Status stays blank (counted as Others).
            defaults.setdefault("status", "")
            project = Project(
                natural_key=natural_key,
                natural_key_collision_seq=seq,
                **defaults,
            )
            to_create.append(project)
            cache.index_project(project)
            seen[slot] = project

    if to_create:
        Project.objects.bulk_create(to_create, batch_size=200)
        # bulk_create skips Project.save(), so give new rows their code here.
        for project in to_create:
            project.project_code = project_code_for(project.pk)
        Project.objects.bulk_update(to_create, ["project_code"], batch_size=200)
        for project in to_create:
            allocate_next_design_consultant(
                project,
                created_by=batch.imported_by,
            )
            cache.index_project(project)
    if to_update:
        Project.objects.bulk_update(to_update, PROJECT_UPDATE_FIELDS, batch_size=200)

    progress_rows = 0
    for row, natural_key, seq, _defaults, _district in prepared:
        project = seen[(natural_key, seq)]
        if _sync_import_lifecycle(project, row, batch, cache):
            progress_rows += 1
    for row, project, _updates in code_rows:
        if _sync_import_lifecycle(project, row, batch, cache, keep_blank=True):
            progress_rows += 1

    return {
        "created": len(to_create),
        "updated": len(to_update),
        "snapshots": progress_rows,
        "skipped": skipped,
    }


def apply_import_batch_chunk(
    batch: ImportBatch,
    *,
    chunk_size: int = APPLY_CHUNK_SIZE,
    cache: _LookupCache | None = None,
) -> dict:
    payload = _ensure_parsed_rows(batch)
    cache = cache or _LookupCache()
    result = _batch_result(batch)
    try:
        with transaction.atomic():
            locked = ImportBatch.objects.select_for_update().get(pk=batch.pk)
            if locked.status == ImportBatchStatus.REJECTED:
                raise ValueError("Batch was rejected")
            if locked.status == ImportBatchStatus.APPLIED:
                result = _batch_result(locked)
            else:
                offset = locked.processed_count
                if offset >= len(payload):
                    locked.status = ImportBatchStatus.APPLIED
                    locked.error_message = ""
                    locked.save(update_fields=BATCH_PROGRESS_FIELDS)
                    result = _batch_result(locked)
                else:
                    chunk = [
                        _parsed_row_from_dict(item)
                        for item in payload[offset : offset + chunk_size]
                    ]
                    prior_rows = []
                    if offset and not cache._collision_seeded:
                        prior_rows = [
                            _parsed_row_from_dict(item) for item in payload[:offset]
                        ]
                    stats = _apply_rows(locked, chunk, cache, prior_rows=prior_rows)
                    locked.processed_count = offset + len(chunk)
                    locked.created_count += stats["created"]
                    locked.updated_count += stats["updated"]
                    locked.snapshot_count += stats["snapshots"]
                    locked.skipped_count += stats["skipped"]
                    locked.error_message = ""
                    if locked.processed_count >= len(payload):
                        locked.status = ImportBatchStatus.APPLIED
                    else:
                        locked.status = ImportBatchStatus.APPLYING
                    locked.save(update_fields=BATCH_PROGRESS_FIELDS)
                    result = _batch_result(locked)
    except ValueError:
        raise
    except Exception as exc:
        ImportBatch.objects.filter(pk=batch.pk).exclude(
            status=ImportBatchStatus.APPLIED
        ).update(
            status=ImportBatchStatus.FAILED,
            error_message=str(exc)[:2000],
        )
        raise
    if result["done"]:
        _log_import_applied(ImportBatch.objects.get(pk=batch.pk))
        from .scheme_dashboard import refresh_status_snapshot

        refresh_status_snapshot()
    return result


def apply_import_batch(
    batch: ImportBatch,
    *,
    chunk_size: int = APPLY_CHUNK_SIZE,
    time_budget: float | None = None,
) -> dict:
    if batch.status == ImportBatchStatus.APPLIED:
        _log_import_applied(batch)
        return _batch_result(batch)
    cache = _LookupCache()
    deadline = time.monotonic() + time_budget if time_budget else None
    result = _batch_result(batch)
    while True:
        result = apply_import_batch_chunk(batch, chunk_size=chunk_size, cache=cache)
        if result["done"]:
            return result
        if deadline is not None and time.monotonic() >= deadline:
            return result
    return result


def remap_import_batch(batch: ImportBatch, column_map: dict) -> ImportBatch:
    if batch.status == ImportBatchStatus.APPLIED:
        raise ValueError("Applied imports cannot be remapped")
    upload = batch.upload
    path = upload.path if upload else ""
    if not path or not Path(path).exists():
        raise ValueError("Import file is missing. Re-upload the workbook.")
    cleaned = {}
    for key, value in (column_map or {}).items():
        header = str(key or "").strip()
        field = str(value or "").strip()
        if not header:
            continue
        cleaned[header] = field
    parsed = parse_district_wise(path, column_map=cleaned or None)
    batch.column_map = cleaned
    batch.mapping_confirmed = True
    batch.status = ImportBatchStatus.PENDING
    batch.processed_count = 0
    batch.created_count = 0
    batch.updated_count = 0
    batch.snapshot_count = 0
    batch.skipped_count = 0
    batch.error_message = ""
    batch.save(
        update_fields=[
            "column_map",
            "mapping_confirmed",
            "status",
            "processed_count",
            "created_count",
            "updated_count",
            "snapshot_count",
            "skipped_count",
            "error_message",
            "updated_date",
        ]
    )
    batch.issues.all().delete()
    issues = _collect_import_issues(batch, parsed)
    _store_parsed_rows(batch, parsed, issues)
    return batch
