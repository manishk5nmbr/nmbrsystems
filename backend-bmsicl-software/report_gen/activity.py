from .models import ActivityEvent, ActivitySource

FIELD_LABELS = {
    "district": "District Name",
    "constituency": "Vidhan Sabha",
    "block": "Block",
    "location": "Location",
    "fund": "Source of Fund",
    "project_group_name": "Project Group",
    "project_name": "Name of Project",
    "description": "Description",
    "project_letter_num": "Project Letter No.",
    "aa_amount": "A. A Amount (Cr)",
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
    "agreement_amount": "Agreement Amount (Cr.)",
    "revised_amount": "Revised Amount (In Cr.)",
    "agreement_date": "Agreement Date",
    "work_order_date": "Work Order Date",
    "start_date": "Date of Start",
    "duration_tentative": "Tentative Duration (Months)",
    "duration_actual": "Actual Duration (Months)",
    "completion_date": "Date of Completion",
    "physical_pct": "Physical (%) Progress",
    "financial_pct": "Financial (%) Progress",
    "current_status": "Current Status",
    "remarks": "Remarks",
    "expected_completion": "Expected date of Completion",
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
        "field_label": (
            "Cleared register"
            if (event.meta or {}).get("action") == "clear"
            else (
                "Merged " + (event.meta or {}).get("column")
                if (event.meta or {}).get("action") == "merge"
                and (event.meta or {}).get("column")
                else (
                    "Created"
                    if (event.meta or {}).get("action") == "create"
                    else FIELD_LABELS.get(event.field, event.field or "Import")
                )
            )
        ),
        "old_value": event.old_value,
        "new_value": event.new_value,
        "meta": event.meta or {},
        "undone": undone,
        "can_undo": can_undo,
    }
