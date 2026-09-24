from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from authentication.access import can_add, can_delete_record, can_edit_record
from core_app.view_helpers import (parse_bool, parse_date_value, parse_decimal,
                                   parse_int, serialize_date,
                                   serialize_datetime)

from .models import (AdministrativeApproval, AdministrativeRevision, Agency,
                     BoqDetail, ConsultantMaster, ConsultantType, Contract, EventType,
                     ExtensionOfTime,
                     FactType, FinancialProgress, FinancialProjection,
                     IssueCategory, PhysicalProgress,
                     PreliminaryProjectDetail, ProjectBill, ProjectBillPayment,
                     ProjectAgreement, ProjectConsultant, ProjectDpr,
                     ProjectEvent, ProjectKeyFact,
                     ProjectIssue, ProjectMilestone, UnitMaster,
                     SupplementaryDetail, TechnicalApproval, TechnicalRevision,
                     TechnicalSanction, TenderDetail)

CR_TO_RUPEES = Decimal("10000000")
RUPEE_AMOUNT_FIELDS = {
    "technical-approvals": {"amount"},
    "administrative-approvals": {"amount"},
    "technical-sanctions": {"amount"},
    "boq-details": {"amount"},
    "preliminary-project-details": {"amount"},
    "project-dpr": {"amount"},
    "administrative-revisions": {"revised_amount"},
    "technical-revisions": {"revised_amount"},
    "project-agreements": {"agreement_amount", "security_deposit_amount"},
}

# Restricted "choice" fields: key -> (allowed values, label used in errors).
CHOICE_OPTIONS = {
    "responsible_department": (
        ProjectIssue.RESPONSIBLE_DEPARTMENTS,
        "responsible department",
    ),
    "mode_of_deposit": (ProjectAgreement.DEPOSIT_MODES, "mode of deposit"),
    "bid_check": (ProjectAgreement.BID_CHECK_OPTIONS, "bid check"),
    "extension_granted": (("Yes", "No"), "extension granted value"),
}

LIFECYCLE_MODULES = {
    "project-key-facts": {
        "model": ProjectKeyFact,
        "label": "Project Key Facts",
        "fields": {
            "fact_type": "fact_type",
            "value": "decimal",
            "unit": "unit",
        },
    },
    "project-issues": {
        "model": ProjectIssue,
        "label": "Project Issues",
        "fields": {
            "issue_type": "issue_category",
            "issue_details": "text",
            "reported_on": "date",
            "responsible_department": "choice",
            "resolution_status": "choice",
            "resolution_remarks": "text",
            "resolved_on": "date",
        },
    },
    "project-events": {
        "model": ProjectEvent,
        "label": "Project Key Events",
        "fields": {
            "event_type": "event_type",
            "event_completed": "bool",
            "event_date": "date",
            "attachment": "file",
        },
    },
    "technical-approvals": {
        "model": TechnicalApproval,
        "label": "Technical Approval",
        "fields": {
            "letter_no": "text",
            "approval_date": "date",
            "amount": "decimal",
            "attachment": "file",
        },
    },
    "administrative-approvals": {
        "model": AdministrativeApproval,
        "label": "Administrative Approval",
        "fields": {
            "letter_no": "text",
            "approval_date": "date",
            "amount": "decimal",
            "remarks": "text",
            "attachment": "file",
        },
    },
    "technical-sanctions": {
        "model": TechnicalSanction,
        "label": "Technical Sanction",
        "fields": {
            "letter_no": "text",
            "sanction_date": "date",
            "amount": "decimal",
            "attachment": "file",
        },
    },
    "boq-details": {
        "model": BoqDetail,
        "label": "BOQ Details",
        "fields": {"amount": "decimal", "attachment": "file"},
    },
    "preliminary-project-details": {
        "model": PreliminaryProjectDetail,
        "label": "Preliminary Project Report",
        "fields": {
            "amount": "decimal",
            "report_date": "date",
            "attachment": "file",
        },
    },
    "project-consultants": {
        "model": ProjectConsultant,
        "label": "Project Consultants",
        "fields": {
            "consultant_type": "consultant_type",
            "consultant": "consultant",
            "date_of_appointment": "date",
            "appointment_letter_no": "text",
            "appointment_letter_file": "file",
        },
    },
    "project-dpr": {
        "model": ProjectDpr,
        "label": "Project DPR",
        "fields": {
            "amount": "decimal",
            "report_date": "date",
            "attachment": "file",
            "drawing_attachment": "file",
        },
    },
    "administrative-revisions": {
        "model": AdministrativeRevision,
        "label": "Administrative Revision",
        "fields": {
            "revised_amount": "decimal",
            "letter_no": "text",
            "letter_date": "date",
            "remarks": "text",
            "attachment": "file",
        },
    },
    "tender-details": {
        "model": TenderDetail,
        "label": "Tender Details",
        "fields": {
            "nit_number": "text",
            "nit_date": "date",
            "nit_group": "text",
            "nit_publish_date": "date",
            "nit_remarks": "text",
            "nit_iprd_attachment": "file",
            "nit_newspaper_attachment": "file",
            "nit_cgm_attachment": "file",
            "technical_evaluation_completed": "date",
            "tender_evaluation_remarks": "text",
            "financial_bid_completed": "date",
            "financial_bid_remarks": "text",
            "evaluation_attachment": "file",
            "loa_issued": "choice",
            "loa_issue_date": "date",
            "loa_attachment": "file",
        },
    },
    "project-agreements": {
        "model": ProjectAgreement,
        "label": "Project Agreements",
        "fields": {
            "agency": "agency",
            "agreement_date": "date",
            "agreement_amount": "decimal",
            "agreement_attachment": "file",
            "bid_check": "choice",
            "bid_check_remarks": "text",
            "security_deposit_amount": "decimal",
            "mode_of_deposit": "choice",
            "security_deposit_doc_no": "text",
            "security_deposit_attachment": "file",
            "security_deposit_returned_on": "date",
            "bg_maturity_date": "date",
            "work_order_no": "text",
            "work_order_date": "date",
            "work_order_attachment": "file",
            "start_date": "date",
            "duration_months": "int",
            "completion_date": "date",
            "actual_completion_date": "date",
        },
    },
    "extension-of-time": {
        "model": ExtensionOfTime,
        "label": "Extension of Time",
        "fields": {
            "extension_granted": "choice",
            "reason": "text",
            "extension_days": "int",
            "expected_completion_date": "date",
        },
    },
    "financial-projections": {
        "model": FinancialProjection,
        "label": "Expenditure Projection",
        "fields": {
            "as_on_date": "date",
            "assumed_expenditure_amount": "decimal",
            "actual_expenditure_amount": "decimal",
            "difference_amount": "decimal",
        },
    },
    "technical-revisions": {
        "model": TechnicalRevision,
        "label": "Technical Revision",
        "fields": {
            "revised_amount": "decimal",
            "letter_no": "text",
            "letter_date": "date",
            "request_attachment": "file",
            "attachment": "file",
        },
    },
    "supplementary-details": {
        "model": SupplementaryDetail,
        "label": "Supplementary Details",
        "fields": {
            "letter_no": "text",
            "letter_date": "date",
            "attachment": "file",
            "expected_completion": "date",
            "extension_till": "date",
        },
    },
    "project-milestones": {
        "model": ProjectMilestone,
        "label": "Project Milestone",
        "fields": {
            "work_details": "text",
            "as_on_date": "date",
            "physical_pct": "decimal",
            "expenditure_amount": "decimal",
            "financial_pct": "decimal",
        },
    },
    "physical-progress": {
        "model": PhysicalProgress,
        "label": "Physical Progress",
        "fields": {
            "report_date": "date",
            "physical_pct": "decimal",
            "remarks": "text",
            "photo": "file",
            "latitude": "decimal",
            "longitude": "decimal",
            "address": "text",
            "update_remarks": "text",
        },
    },
    "financial-progress": {
        "model": FinancialProgress,
        "label": "Financial Progress",
        "fields": {
            "report_date": "date",
            "financial_pct": "decimal",
            "remarks": "text",
            "update_remarks": "text",
        },
    },
    "project-bills": {
        "model": ProjectBill,
        "label": "Project Bill",
        "fields": {
            "ra_bill_number": "text",
            "ra_bill_date": "date",
            "submitted_date": "date",
            "amount_submitted_hq": "decimal",
            "basic_amount": "decimal",
            "gst_percent": "decimal",
            "gst_amount": "decimal",
            "amount_with_gst": "decimal",
            "attachment": "file",
        },
    },
    "project-bill-payments": {
        "model": ProjectBillPayment,
        "label": "Project Bill Payment",
        "fields": {
            "bill_id": "fk",
            "ra_bill_number": "text",
            "gross_amount": "decimal",
            "it_tds_percent": "decimal",
            "it_tds_amount": "decimal",
            "gst_tds_percent": "decimal",
            "cgst_tds_amount": "decimal",
            "sgst_tds_amount": "decimal",
            "igst_tds_amount": "decimal",
            "royalty": "decimal",
            "seigniorage_fee": "decimal",
            "escalation_bill": "decimal",
            "penalty": "decimal",
            "milestone": "text",
            "centage": "decimal",
            "cgst_on_centage": "decimal",
            "sgst_on_centage": "decimal",
            "total_centage": "decimal",
            "amount_paid": "decimal",
            "payment_date": "date",
            "allotted_fund": "decimal",
            "balance": "decimal",
        },
    },
}


class DuplicateConsultantAssignment(ValueError):
    pass


def _validate_percentage(value, label):
    if value is not None and (value < Decimal("0") or value > Decimal("100")):
        raise ValueError(f"{label} must be between 0 and 100")


def _require_amount(value, label: str, *, allow_zero: bool = False):
    if value is None:
        raise ValueError(f"{label} is required")
    if value < 0:
        raise ValueError(f"{label} cannot be negative")
    if not allow_zero and value == 0:
        raise ValueError(f"{label} must be greater than zero")


def _has_file(row, key: str) -> bool:
    field = getattr(row, key, None)
    return bool(field and getattr(field, "name", ""))


def _validate_lifecycle_row(row, kind: str, body: dict):
    if kind == "project-consultants":
        if not getattr(row, "consultant_type_id", None):
            raise ValueError("Choose a consultant type")
        if not getattr(row, "consultant_id", None):
            raise ValueError("Choose a consultant")
    if kind == "project-events" and not getattr(row, "event_type_id", None):
        raise ValueError("Choose an event type")
    if kind == "extension-of-time":
        if not row.extension_granted:
            raise ValueError("Choose whether extension of time was granted")
        if row.extension_days is not None and row.extension_days < 0:
            raise ValueError("Extension period cannot be negative")
    if kind == "project-events" and row.attachment:
        name = (
            EventType.objects.filter(pk=row.event_type_id)
            .values_list("name", flat=True)
            .first()
        )
        if (name or "").strip().lower() not in ProjectEvent.PDF_EVENT_TYPES:
            raise ValueError(
                "A PDF attachment is only allowed for Utilization Certificate events"
            )
    if kind == "project-key-facts":
        if not getattr(row, "fact_type_id", None):
            raise ValueError("Choose a fact type")
        if row.value is None:
            raise ValueError("Value is required")
    if kind == "project-issues":
        if not getattr(row, "issue_type_id", None):
            raise ValueError("Choose an issue category")
        if not getattr(row, "issue_details", "").strip():
            raise ValueError("Issue details are required")
        if not getattr(row, "reported_on", None):
            raise ValueError("Reported on date is required")
        resolved = row.resolution_status in {
            ProjectIssue.ResolutionStatus.RESOLVED,
            ProjectIssue.ResolutionStatus.CLOSED,
        }
        if resolved and not row.resolved_on:
            raise ValueError("Resolved on date is required for resolved issues")
        if row.resolved_on and row.reported_on and row.resolved_on < row.reported_on:
            raise ValueError("Resolved on date cannot be before reported on date")
    if kind == "preliminary-project-details":
        if not row.report_date:
            raise ValueError("PPR date is required")
        _require_amount(row.amount, "PPR amount")
    if kind == "project-dpr":
        if not row.report_date:
            raise ValueError("DPR date is required")
        _require_amount(row.amount, "DPR amount")
    if kind == "boq-details":
        _require_amount(row.amount, "BOQ amount")
    if kind == "technical-approvals":
        if not (row.letter_no or "").strip() and not row.approval_date and row.amount is None:
            raise ValueError("Enter letter no., approval date, or amount")
        if row.amount is not None:
            _require_amount(row.amount, "Approved amount", allow_zero=True)
    if kind == "administrative-approvals":
        if not (row.letter_no or "").strip() and not row.approval_date and row.amount is None:
            raise ValueError("Enter letter no., approval date, or amount")
        if row.amount is not None:
            _require_amount(row.amount, "A.A. amount", allow_zero=True)
    if kind == "technical-sanctions":
        if not (row.letter_no or "").strip() and not row.sanction_date and row.amount is None:
            raise ValueError("Enter letter no., sanction date, or amount")
        if row.amount is not None:
            _require_amount(row.amount, "Sanction amount", allow_zero=True)
    if kind == "administrative-revisions":
        _require_amount(row.revised_amount, "Revised A.A. amount")
    if kind == "technical-revisions":
        _require_amount(row.revised_amount, "Revised amount")
    if kind == "supplementary-details":
        if not (row.letter_no or "").strip():
            raise ValueError("Letter no. is required")
        if not row.letter_date:
            raise ValueError("Letter date is required")
        if not row.expected_completion and not row.extension_till:
            raise ValueError("Enter expected completion or extension granted till")
        if (
            row.expected_completion
            and row.extension_till
            and row.extension_till < row.expected_completion
        ):
            raise ValueError(
                "Extension granted till cannot be before expected completion"
            )
    if kind == "tender-details":
        if not any(
            [
                (row.nit_number or "").strip(),
                row.nit_date,
                row.nit_publish_date,
                row.technical_evaluation_completed,
                row.financial_bid_completed,
                row.loa_issue_date,
                (row.loa_issued or "").strip(),
                _has_file(row, "loa_attachment"),
            ]
        ):
            raise ValueError("Enter at least one tender detail before saving")
    if kind == "project-agreements":
        if not row.agreement_date:
            raise ValueError("Agreement date is required")
        if row.agreement_amount is None or row.agreement_amount <= 0:
            raise ValueError("Agreement amount must be greater than zero")
        if not row.start_date:
            raise ValueError("Project start date is required")
        if not row.duration_months or row.duration_months < 1:
            raise ValueError("Duration in months must be greater than zero")
        if row.start_date < row.agreement_date:
            raise ValueError("Project start date cannot be before agreement date")
    if kind == "financial-projections":
        if not row.as_on_date:
            raise ValueError("As on date is required")
        if row.assumed_expenditure_amount is None:
            raise ValueError("Assumed expenditure is required")
        if row.assumed_expenditure_amount < 0:
            raise ValueError("Assumed expenditure cannot be negative")
        if (
            row.actual_expenditure_amount is not None
            and row.actual_expenditure_amount < 0
        ):
            raise ValueError("Actual expenditure cannot be negative")
        if row.actual_expenditure_amount is not None:
            row.difference_amount = (
                row.assumed_expenditure_amount - row.actual_expenditure_amount
            )
        elif "difference_amount" not in body:
            row.difference_amount = None
    if kind == "physical-progress":
        if not row.report_date:
            raise ValueError("Report date is required")
        if row.physical_pct is None:
            raise ValueError("Physical progress % is required")
    if kind == "financial-progress":
        if not row.report_date:
            raise ValueError("Report date is required")
        if row.financial_pct is None:
            raise ValueError("Financial progress % is required")
    if kind == "project-milestones":
        if not row.as_on_date and not (row.work_details or "").strip():
            raise ValueError("Enter as-on date or work details")
    if kind in {"project-milestones", "physical-progress"}:
        _validate_percentage(getattr(row, "physical_pct", None), "Physical progress")
    if kind in {"project-milestones", "financial-progress"}:
        _validate_percentage(getattr(row, "financial_pct", None), "Financial progress")
    if kind == "project-milestones":
        expenditure = getattr(row, "expenditure_amount", None)
        if expenditure is not None:
            if expenditure < 0:
                raise ValueError("Expenditure amount cannot be negative")
            limit = _agreement_limit_rupees(row.project_id)
            if expenditure > limit:
                raise ValueError(
                    "Expenditure amount cannot exceed agreement amount plus revised amount "
                    f"(₹{limit})"
                )
    if kind == "project-bills":
        if not (row.ra_bill_number or "").strip() and row.amount_submitted_hq is None:
            raise ValueError("Enter RA bill number or bill amount")
    if kind == "project-bill-payments":
        if row.amount_paid is None and row.gross_amount is None:
            raise ValueError("Enter amount paid or gross amount")


def _agreement_limit_rupees(project_id):
    contract = (
        Contract.objects.filter(project_id=project_id, is_active=True)
        .order_by("-id")
        .first()
    )
    if not contract:
        return Decimal("0")
    total_rupees = (contract.agreement_amount_rupees or Decimal("0")) + (
        contract.revised_amount_rupees or Decimal("0")
    )
    return total_rupees


def lifecycle_spec(kind: str):
    return LIFECYCLE_MODULES.get(kind)


def _file_name(field):
    if not field:
        return ""
    return Path(field.name).name


def _display_file_name(row, key, field):
    for attr in (f"{key}_name", "original_name"):
        value = getattr(row, attr, None)
        if value:
            return Path(str(value)).name
    return _file_name(field)


def _set_file_original_name(row, key, upload):
    attr = f"{key}_name"
    if hasattr(row, attr):
        setattr(row, attr, Path(getattr(upload, "name", "") or "").name[:255])


def _clear_file_original_name(row, key):
    attr = f"{key}_name"
    if hasattr(row, attr):
        setattr(row, attr, "")


def _file_url(request, field):
    from .stored_files import stored_file_url

    return stored_file_url(request, field)


def serialize_lifecycle_row(request, kind, row, user=None):
    spec = LIFECYCLE_MODULES[kind]
    actor = user or getattr(request, "user", None)
    created = getattr(row, "created_on", None)
    owner = getattr(row, "created_by_id", None)
    payload = {
        "id": row.id,
        "project_id": row.project_id,
        "created_on": serialize_datetime(created),
        "updated_on": serialize_datetime(getattr(row, "updated_on", None)),
        "created_by_id": owner,
        "can_edit": can_edit_record(actor, created, owner),
        "can_delete": can_delete_record(actor, created, owner),
    }
    for key, field_type in spec["fields"].items():
        if field_type == "file":
            field = getattr(row, key)
            payload[key] = _display_file_name(row, key, field)
            payload[f"{key}_url"] = _file_url(request, field)
        elif field_type == "date":
            payload[key] = serialize_date(getattr(row, key))
        elif field_type == "fk":
            payload[key] = getattr(row, key)
        elif field_type == "agency":
            agency = getattr(row, "agency", None)
            payload["agency_id"] = getattr(row, "agency_id", None)
            payload["agency_name"] = agency.name if agency else ""
            payload["agency_status"] = agency.current_status if agency else ""
            payload["agency_registration_number"] = (
                agency.registration_number if agency else ""
            )
            payload["agency_registration_valid_to"] = (
                serialize_date(agency.registration_valid_to) if agency else ""
            ) or ""
        elif field_type == "consultant_type":
            ctype = getattr(row, "consultant_type", None)
            payload["consultant_type_id"] = getattr(row, "consultant_type_id", None)
            payload["consultant_type"] = ctype.name if ctype else ""
        elif field_type == "consultant":
            consultant = getattr(row, "consultant", None)
            payload["consultant_id"] = getattr(row, "consultant_id", None)
            payload["consultant_name"] = consultant.name if consultant else ""
        elif field_type == "event_type":
            event_type = getattr(row, "event_type", None)
            payload["event_type_id"] = getattr(row, "event_type_id", None)
            payload["event_type"] = event_type.name if event_type else ""
        elif field_type == "fact_type":
            fact_type = getattr(row, "fact_type", None)
            payload["fact_type_id"] = getattr(row, "fact_type_id", None)
            payload["fact_type"] = fact_type.name if fact_type else ""
        elif field_type == "unit":
            unit = getattr(row, "unit", None)
            payload["unit_id"] = getattr(row, "unit_id", None)
            payload["unit"] = unit.name if unit else ""
        elif field_type == "issue_category":
            category = getattr(row, "issue_type", None)
            payload["issue_type_id"] = getattr(row, "issue_type_id", None)
            payload["issue_type"] = category.name if category else ""
        elif field_type == "agreement":
            agreement = getattr(row, "agreement", None)
            payload["agreement_id"] = getattr(row, "agreement_id", None)
            payload["agreement"] = (
                f"Agreement dated {serialize_date(agreement.agreement_date)}"
                if agreement and agreement.agreement_date
                else f"Agreement #{row.agreement_id}"
            )
        elif field_type == "decimal":
            value = getattr(row, key)
            payload[key] = str(value) if value is not None else None
        else:
            payload[key] = getattr(row, key)
    if kind == "physical-progress":
        payload["map_url"] = _google_maps_url(
            payload.get("latitude"), payload.get("longitude")
        )
        payload["photos"] = [
            serialize_physical_progress_photo(request, photo)
            for photo in row.photos.all()
        ]
        if not payload["photos"] and getattr(row, "photo", None):
            payload["photos"] = [
                {
                    "id": None,
                    "url": _file_url(request, row.photo),
                    "original_name": getattr(row, "photo_name", "")
                    or _file_name(row.photo),
                    "latitude": payload.get("latitude") or "",
                    "longitude": payload.get("longitude") or "",
                    "address": payload.get("address") or "",
                    "map_url": payload.get("map_url") or "",
                    "legacy": True,
                }
            ]
        payload["photo_count"] = len(payload["photos"])
    if kind == "project-events":
        payload["images"] = [
            serialize_event_image(request, image) for image in row.images.all()
        ]
        payload["image_count"] = len(payload["images"])
    return payload


def serialize_event_image(request, image):
    return {
        "id": image.id,
        "url": _file_url(request, image.image),
        "original_name": image.original_name or _file_name(image.image),
    }


def serialize_physical_progress_photo(request, photo):
    lat = "" if photo.latitude is None else str(photo.latitude)
    lng = "" if photo.longitude is None else str(photo.longitude)
    return {
        "id": photo.id,
        "url": _file_url(request, photo.image),
        "original_name": photo.original_name or _file_name(photo.image),
        "latitude": lat,
        "longitude": lng,
        "address": photo.address or "",
        "map_url": _google_maps_url(lat, lng),
        "legacy": False,
    }


def _google_maps_url(lat, lng) -> str:
    if lat in (None, "") or lng in (None, ""):
        return ""
    return f"https://www.google.com/maps?q={lat},{lng}"


# Modules whose files can be copied from an existing record ("Use existing data").
REUSABLE_FILE_KEYS = {
    "project-dpr": ("attachment", "drawing_attachment"),
    "boq-details": ("attachment",),
}


def reuse_queryset(kind, request):
    """Records of `kind` with at least one reusable file, inside the user's district scope."""
    from django.db.models import Q

    from authentication.access import apply_project_scope

    keys = REUSABLE_FILE_KEYS.get(kind)
    if not keys:
        return None
    has_file = Q()
    for key in keys:
        has_file |= ~Q(**{key: ""})
    rows = LIFECYCLE_MODULES[kind]["model"].objects.filter(has_file)
    return apply_project_scope(rows, request, field="project__district_id")


def serialize_reuse_option(request, kind, row, project_id):
    project = row.project
    payload = {
        "id": row.id,
        "project_id": row.project_id,
        "project_name": project.project_name if project else "",
        "district": project.district.name_en if project and project.district else "",
        "same_project": row.project_id == project_id,
        "report_date": serialize_date(getattr(row, "report_date", None)),
        "amount": str(row.amount) if row.amount is not None else None,
        "files": {},
    }
    for key in REUSABLE_FILE_KEYS[kind]:
        field = getattr(row, key)
        payload["files"][key] = _display_file_name(row, key, field) if field else ""
    return payload


def _reuse_sources(row, kind, body, reuse_scope):
    """Map file key -> source record for `<key>_from` ids in the body."""
    sources = {}
    for key in REUSABLE_FILE_KEYS.get(kind, ()):
        raw = body.get(f"{key}_from")
        if raw in (None, ""):
            continue
        try:
            source_id = parse_int(raw)
        except (TypeError, ValueError):
            raise ValueError("Choose a valid record to reuse")
        if source_id == row.pk:
            continue
        source = None
        if reuse_scope is not None:
            source = reuse_scope.filter(pk=source_id).first()
        if not source or not getattr(source, key):
            raise ValueError("The selected file is no longer available")
        sources[key] = source
    return sources


def _copy_file_from(row, key, source):
    """Store an independent copy so deleting either record keeps the other's file."""
    from django.core.files.base import ContentFile

    src = getattr(source, key)
    name = _display_file_name(source, key, src)
    src.open("rb")
    try:
        content = src.read()
    finally:
        src.close()
    getattr(row, key).save(name, ContentFile(content), save=False)
    attr = f"{key}_name"
    if hasattr(row, attr):
        setattr(row, attr, name[:255])


def apply_lifecycle_payload(row, kind, body, files=None, reuse_scope=None):
    from .software_settings import upload_error

    spec = LIFECYCLE_MODULES[kind]
    files = files or {}
    reuse_sources = _reuse_sources(row, kind, body, reuse_scope)
    if kind == "project-consultants":
        raw_consultant_id = body.get(
            "consultant_id", getattr(row, "consultant_id", None)
        )
        consultant_id = (
            parse_int(raw_consultant_id)
            if raw_consultant_id not in (None, "")
            else None
        )
        if consultant_id and (
            ProjectConsultant.objects.filter(
                project_id=row.project_id, consultant_id=consultant_id
            )
            .exclude(pk=row.pk)
            .exists()
        ):
            raise DuplicateConsultantAssignment(
                "That consultant is already assigned to this project"
            )
    for key, field_type in spec["fields"].items():
        if field_type == "file":
            upload = files.get(key)
            if upload:
                file_kind = "image" if key in {"photo", "image"} else "pdf"
                error = upload_error(upload, kind=file_kind)
                if error:
                    raise ValueError(error)
                getattr(row, key).save(upload.name, upload, save=False)
                _set_file_original_name(row, key, upload)
            elif key in reuse_sources:
                _copy_file_from(row, key, reuse_sources[key])
            elif str(body.get(f"{key}_clear") or "").lower() in {"1", "true", "yes"}:
                field = getattr(row, key)
                if field:
                    field.delete(save=False)
                setattr(row, key, "")
                _clear_file_original_name(row, key)
            continue
        if field_type == "agency":
            if "agency_id" not in body and key not in body:
                continue
            raw = body.get("agency_id", body.get(key))
            value = parse_int(raw) if raw not in (None, "") else None
            agency = None
            if value:
                agency = Agency.objects.filter(pk=value).first()
                if not agency:
                    raise ValueError("Choose an agency from the list")
                from .software_settings import tender_agency_statuses

                allowed = tender_agency_statuses()
                if (
                    agency.current_status not in allowed
                    and getattr(row, "agency_id", None) != agency.id
                ):
                    raise ValueError("That agency is not available for selection")
            row.agency = agency
            continue
        if field_type == "consultant_type":
            if "consultant_type_id" not in body and key not in body:
                continue
            raw = body.get("consultant_type_id", body.get(key))
            value = parse_int(raw) if raw not in (None, "") else None
            ctype = None
            if value:
                ctype = ConsultantType.objects.filter(pk=value).first()
                if not ctype:
                    raise ValueError("Choose a consultant type")
            row.consultant_type = ctype
            continue
        if field_type == "consultant":
            if "consultant_id" not in body and key not in body:
                continue
            raw = body.get("consultant_id", body.get(key))
            value = parse_int(raw) if raw not in (None, "") else None
            consultant = None
            if value:
                consultant = ConsultantMaster.objects.filter(pk=value).first()
                if not consultant:
                    raise ValueError("Choose a consultant from the list")
                if (
                    not consultant.is_active
                    and getattr(row, "consultant_id", None) != consultant.id
                ):
                    raise ValueError("That consultant is not active")
            row.consultant = consultant
            if consultant and not getattr(row, "consultant_type_id", None):
                row.consultant_type = consultant.consultant_type
            if (
                consultant
                and row.consultant_type_id
                and consultant.consultant_type_id != row.consultant_type_id
            ):
                raise ValueError("That consultant is not of the selected type")
            continue
        if field_type == "event_type":
            if "event_type_id" not in body and key not in body:
                continue
            raw = body.get("event_type_id", body.get(key))
            value = parse_int(raw) if raw not in (None, "") else None
            event_type = EventType.objects.filter(pk=value).first() if value else None
            if not event_type:
                raise ValueError("Choose an event type")
            if (
                not event_type.is_active
                and getattr(row, "event_type_id", None) != event_type.id
            ):
                raise ValueError("That event type is not active")
            row.event_type = event_type
            continue
        if field_type == "fact_type":
            if "fact_type_id" not in body and key not in body:
                continue
            raw = body.get("fact_type_id", body.get(key))
            value = parse_int(raw) if raw not in (None, "") else None
            fact_type = FactType.objects.filter(pk=value).first() if value else None
            if not fact_type:
                raise ValueError("Choose a fact type")
            if (
                not fact_type.is_active
                and getattr(row, "fact_type_id", None) != fact_type.id
            ):
                raise ValueError("That fact type is not active")
            row.fact_type = fact_type
            continue
        if field_type == "unit":
            if "unit_id" not in body and key not in body:
                continue
            raw = body.get("unit_id", body.get(key))
            value = parse_int(raw) if raw not in (None, "") else None
            unit = UnitMaster.objects.filter(pk=value).first() if value else None
            if value and not unit:
                raise ValueError("Choose a unit from the list")
            if unit and not unit.is_active and getattr(row, "unit_id", None) != unit.id:
                raise ValueError("That unit is not active")
            row.unit = unit
            continue
        if field_type == "issue_category":
            if "issue_type_id" not in body and key not in body:
                continue
            raw = body.get("issue_type_id", body.get(key))
            value = parse_int(raw) if raw not in (None, "") else None
            category = (
                IssueCategory.objects.filter(pk=value).first() if value else None
            )
            if not category:
                raise ValueError("Choose an issue category")
            if (
                not category.is_active
                and getattr(row, "issue_type_id", None) != category.id
            ):
                raise ValueError("That issue category is not active")
            row.issue_type = category
            continue
        if field_type == "agreement":
            if "agreement_id" not in body and key not in body:
                continue
            raw = body.get("agreement_id", body.get(key))
            value = parse_int(raw) if raw not in (None, "") else None
            agreement = (
                ProjectAgreement.objects.filter(
                    pk=value, project_id=row.project_id
                ).first()
                if value
                else None
            )
            if not agreement:
                raise ValueError("Choose an agreement for this project")
            row.agreement = agreement
            continue
        if key not in body:
            continue
        raw = body.get(key)
        if field_type == "date":
            setattr(row, key, parse_date_value(raw) if raw not in (None, "") else None)
        elif field_type == "decimal":
            try:
                value = parse_decimal(raw)
                setattr(row, key, value)
            except (InvalidOperation, ValueError) as exc:
                raise ValueError(
                    f"Enter a valid amount for {key.replace('_', ' ')}"
                ) from exc
        elif field_type == "int":
            try:
                setattr(row, key, parse_int(raw))
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"Enter a valid number for {key.replace('_', ' ')}"
                ) from exc
        elif field_type == "fk":
            value = parse_int(raw)
            if key == "bill_id":
                bill = None
                if value:
                    bill = ProjectBill.objects.filter(
                        pk=value, project_id=row.project_id
                    ).first()
                    if not bill:
                        raise ValueError("Choose a bill from this project")
                row.bill = bill
                if bill and not (body.get("ra_bill_number") or row.ra_bill_number):
                    row.ra_bill_number = bill.ra_bill_number
            else:
                setattr(row, key, value)
        elif field_type == "choice" and key == "loa_issued":
            value = ("" if raw is None else str(raw)).strip()
            if value and value not in {"Yes", "No"}:
                raise ValueError("LoA issued must be Yes or No")
            row.loa_issued = value
        elif field_type == "choice" and key == "resolution_status":
            value = ("" if raw is None else str(raw)).strip()
            if value not in ProjectIssue.ResolutionStatus.values:
                raise ValueError("Choose a valid resolution status")
            row.resolution_status = value
        elif field_type == "choice" and key in CHOICE_OPTIONS:
            value = ("" if raw is None else str(raw)).strip()
            options, label = CHOICE_OPTIONS[key]
            # Legacy values already on the record may be kept; new ones must be listed.
            if value and value not in options and value != getattr(row, key):
                raise ValueError(f"Choose a valid {label}")
            setattr(row, key, value)
        elif field_type == "bool":
            setattr(row, key, parse_bool(raw, False))
        else:
            setattr(row, key, ("" if raw is None else str(raw)).strip())
    _validate_lifecycle_row(row, kind, body)


def delete_lifecycle_files(row, kind):
    spec = LIFECYCLE_MODULES[kind]
    for key, field_type in spec["fields"].items():
        if field_type != "file":
            continue
        field = getattr(row, key)
        if field:
            try:
                field.delete(save=False)
            except OSError:
                pass
    if kind == "physical-progress":
        for photo in row.photos.all():
            try:
                if photo.image:
                    photo.image.delete(save=False)
            except OSError:
                pass
    if kind == "project-events":
        for image in row.images.all():
            try:
                if image.image:
                    image.image.delete(save=False)
            except OSError:
                pass


def can_add_lifecycle(user) -> bool:
    return can_add(user)


# Matching project metadata fields only. Extra module/project fields are left alone.
PROJECT_FIELD_SYNC = {
    "administrative-approvals": (
        ("amount", "aa_amount"),
        ("remarks", "aa_amount_comments"),
    ),
    "administrative-revisions": (
        ("revised_amount", "revised_aa_amount"),
        ("letter_date", "aa_amount_revision_date"),
        ("remarks", "revised_aa_comments"),
    ),
    "tender-details": (
        ("nit_publish_date", "nit_publish_date"),
        ("nit_remarks", "nit_publish_comment"),
        ("technical_evaluation_completed", "tec_completed"),
        ("tender_evaluation_remarks", "tec_completed_comment"),
        ("financial_bid_completed", "financial_complete"),
        ("financial_bid_remarks", "financial_complete_comment"),
        ("loa_issue_date", "loa_issued"),
        ("loa_issued", "loa_issued_note"),
    ),
    "project-agreements": (
        ("agreement_amount", "agreement_amount"),
        ("agreement_date", "agreement_date"),
        ("work_order_date", "work_order_date"),
        ("start_date", "start_date"),
        ("duration_months", "duration_tentative"),
        ("completion_date", "completion_date"),
    ),
    "supplementary-details": (("expected_completion", "expected_completion"),),
}


def _lifecycle_display(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return serialize_date(value.date()) or ""
    if hasattr(value, "strftime") and not hasattr(value, "hour"):
        return serialize_date(value) or ""
    if hasattr(value, "isoformat"):
        return serialize_date(value) or ""
    return str(value)


def sync_project_from_lifecycle(project, kind, row):
    from .views import FieldEditError, apply_project_field

    for source, dest in PROJECT_FIELD_SYNC.get(kind, ()):
        try:
            value = getattr(row, source, None)
            if value is not None and source in RUPEE_AMOUNT_FIELDS.get(kind, set()):
                value /= CR_TO_RUPEES
            apply_project_field(
                project, dest, _lifecycle_display(value)
            )
        except FieldEditError:
            continue
    if kind not in {"tender-details", "project-agreements"}:
        return
    agency = getattr(row, "agency", None)
    if agency is not None:
        try:
            apply_project_field(project, "agency", agency.name)
        except FieldEditError:
            pass
    attachment = getattr(row, "loa_attachment", None)
    if not attachment:
        return
    display = (getattr(row, "loa_attachment_name", None) or Path(attachment.name).name)[
        :255
    ]
    try:
        project.loa_issued_file.save(display, attachment, save=False)
        project.loa_issued_file_name = display
        project.save(
            update_fields=["loa_issued_file", "loa_issued_file_name", "updated_date"]
        )
    except (OSError, ValueError):
        pass
