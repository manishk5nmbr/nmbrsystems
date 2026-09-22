from .models import ActivityEvent, ActivitySource

FIELD_LABELS = {
    "district": "District Name",
    "constituency": "Vidhan Sabha",
    "subdivision": "Sub Division",
    "block": "Block",
    "panchayat": "Panchayat",
    "ward_no": "Ward No.",
    "location": "Location",
    "gps_location": "GPS Location",
    "latitude": "Latitude",
    "longitude": "Longitude",
    "fund": "Source of Fund",
    "project_group_name": "Project Group",
    "project_name": "Name of Project",
    "description": "Description",
    "project_letter_num": "Project Letter No.",
    "project_letter_date": "Project Letter Date",
    "aa_amount": "A. A Amount (Cr)",
    "aa_amount_comments": "A.A. Amount Comments",
    "revised_aa_amount": "Revised A.A. Amount (In Cr.)",
    "aa_amount_revision_date": "Revised A.A. Date",
    "revised_aa_comments": "Revised A.A. Comments",
    "nit_publish_date": "NIT Publish Date",
    "nit_publish_comment": "NIT Comments",
    "tec_completed": "TEC Completed",
    "tec_completed_comment": "TEC Comments",
    "financial_complete": "Financial Complete",
    "financial_complete_comment": "Financial Complete Comments",
    "loa_issued": "LoA Issued",
    "loa_issued_file": "LoA File",
    "loa_issued_note": "LoA (Yes / No / comments)",
    "agency": "Name of Agency",
    "agency_notes": "Agency Notes",
    "registration_number": "Registration number",
    "company_type": "Company type",
    "email_id": "Email id",
    "current_status": "Agency status",
    "country": "Country",
    "is_active": "Active",
    "max_image_mb": "Maximum image size",
    "max_pdf_mb": "Maximum PDF size",
    "code": "Code",
    "agreement_amount": "Agreement Amount (Cr.)",
    "agreement_amount_comments": "Agreement Amount Comments",
    "revised_amount": "Revised Amount (In Cr.)",
    "agreement_date": "Agreement Date",
    "work_order_date": "Work Order Date",
    "start_date": "Date of Start",
    "duration_tentative": "Tentative Duration (Months)",
    "duration_actual": "Actual Duration (Months)",
    "completion_date": "Date of Completion",
    "actual_completion_date": "Actual Date of Completion",
    "physical_pct": "Physical (%) Progress",
    "financial_pct": "Financial (%) Progress",
    "current_status": "Current Status",
    "remarks": "Remarks",
    "expected_completion": "Expected date of Completion",
    "bill_submitted_date": "Bill submitted date",
    "bill_date": "Bill date",
    "bill_reimbursed_date": "Bill reimbursed date",
    "bill_amount_hq": "Bill Amount Submitted in (HQ)",
    "bill_remarks": "Bill remarks",
    "expenditure": "Total expenditure incurred (In Cr.)",
    "expenditure_as_of_month": "Expenditure as of month",
    "fund_requirement": "Fund requirement (In Cr.)",
    "fund_required_month": "Fund required month",
    "forecast_remarks": "Forecast remarks",
    "name": "Name",
}


def record_activity(
    *,
    actor=None,
    source,
    entity_type,
    entity_id,
    entity_label="",
    field="",
    old_value="",
    new_value="",
    meta=None,
    parent_event=None,
):
    old_value = "" if old_value is None else str(old_value)
    new_value = "" if new_value is None else str(new_value)
    if source == ActivitySource.CELL and old_value == new_value:
        return None
    return ActivityEvent.objects.create(
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        source=source,
        entity_type=entity_type,
        entity_id=entity_id,
        entity_label=(entity_label or "")[:500],
        field=field or "",
        old_value=old_value,
        new_value=new_value,
        meta=meta or {},
        parent_event=parent_event,
    )


def serialize_activity_event(event: ActivityEvent, *, undone=False, can_undo=False):
    actor = event.actor
    return {
        "id": event.id,
        "created_date": event.created_date.isoformat() if event.created_date else None,
        "actor_id": event.actor_id,
        "actor_name": (actor.get_full_name() or actor.username) if actor else "",
        "source": event.source,
        "entity_type": event.entity_type,
        "entity_id": event.entity_id,
        "entity_label": event.entity_label,
        "field": event.field,
        "field_label": _activity_field_label(event),
        "old_value": event.old_value,
        "new_value": event.new_value,
        "meta": event.meta or {},
        "undone": undone,
        "can_undo": can_undo,
    }


def _activity_field_label(event: ActivityEvent):
    action = (event.meta or {}).get("action")
    if action == "clear":
        return "Cleared register"
    if action == "merge" and (event.meta or {}).get("column"):
        return "Merged " + (event.meta or {}).get("column")
    if action == "create":
        return "Created"
    if action == "delete":
        return "Deleted"
    return FIELD_LABELS.get(event.field, event.field or "Import")
