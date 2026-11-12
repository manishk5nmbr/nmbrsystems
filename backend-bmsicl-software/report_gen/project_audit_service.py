from django.utils import timezone
from .models import (Block, Constituency,
                     ConsultantMaster, Country, District, 
                     FacilityType, Panchayat,Scheme, Subdivision,
                     Agency,ProjectAudit)            
                     
from django.http import JsonResponse
import json
from django.utils import timezone
from .models import ProjectAudit
from django.db import models
from django.db import DatabaseError


FK_FIELDS = {
    "district": (District, "name_en"),
    "agencies": (Agency, "name"),
    "consultants": (ConsultantMaster, "name"),
    "countries": (Country, "name"),
    "schemes": (Scheme, "name_en"),
    "constituency": (Constituency, "name_en"),
    "block": (Block, "name_en"),
    "facility_type": (FacilityType, "name_en"),
    "fund": (Scheme, "name_en"),
    "subdivisions": (Subdivision, "name_en"),
    "panchayats": (Panchayat, "name_en"),
    "facilities": (FacilityType, "name_en"),
}

def project_audits_store(request, project, body, tag):
    updated_by = request.user
    now = timezone.now()

    old_data = {
        field.name: field.value_from_object(project)
        for field in project._meta.concrete_fields
    }    
    
    # 4. Compare old vs new
    changes = get_changed_fields(old_data, body)

    if tag == "create":
        data = {
            "label":  project._meta.verbose_name.title(),
            "updated_by": updated_by,
            "updated_on": now,
            "project_id": project.id,
            "action":"create",
            "columns": "All columns created",
            "new_columns_val": "All columns values created",
            "old_columns_val": "",
        }

    elif tag == "update":
        changed_fields = list(changes.keys())

        data = {
            "label":  project._meta.verbose_name.title(),
            "project_id": project.id,
            "updated_by": updated_by,
            "updated_on": now,
            "action": "update",
            "columns": ", ".join(changed_fields),
            "old_columns_val": json.dumps([
                "" if changes[field]["old"] is None
                else str(changes[field]["old"])
                for field in changed_fields
            ]),

            "new_columns_val": json.dumps([
                "" if changes[field]["new"] is None
                else str(changes[field]["new"])
                for field in changed_fields
            ]),
        }

    elif tag == "delete":
        data = {
            "label":  project._meta.verbose_name.title(), 
            "project_id": project.id,
            "updated_by": updated_by,
            "updated_on": now,
            "action":"delete",
            "columns": "All deleted columns",
            "old_columns_val": "All existing columns values",
            "new_columns_val": "All deleted columns  values",
        }

    else:
        return JsonResponse(
            {"error": "Invalid tag"},
            status=400,
        )
    
    ProjectAudit.objects.create(**data)

    return JsonResponse({
        "success": True,
        "changes": list(changes.keys()),
    })

def get_changed_fields(old_data, body):
    changes = {}

    for field, new_value in body.items():
        if field not in old_data:
            continue

        old_value = old_data[field]

        if field in FK_FIELDS:
            model, lookup_field = FK_FIELDS[field]

            new_id = None
            if new_value not in (None, ""):
                new_id = (
                    model.objects
                    .filter(**{lookup_field: new_value})
                    .values_list("id", flat=True)
                    .first()
                )

            if old_value == new_id:
                continue

        else:
            old_normalized = (
                str(old_value).strip() if old_value is not None else ""
            )
            new_normalized = (
                str(new_value).strip() if new_value is not None else ""
            )

            if old_normalized == new_normalized:
                continue

        changes[field] = {
            "old": old_value,
            "new": new_value,
        }
    
    return changes

def project_child_audits_store(
    request, project, row, kind, action, old_data=None
):
    from .lifecycle import lifecycle_spec
    print(kind)
    spec = lifecycle_spec(kind)
    if not spec:
        raise ValueError(f"Unknown audit module: {kind}")

    action = action.lower()

    if action not in {"create", "update", "delete"}:
        raise ValueError("Invalid audit action")

    if action == "create":
        old_data = {}
        new_data = lifecycle_audit_snapshot(row)

    elif action == "update":
        old_data = old_data or {}
        new_data = lifecycle_audit_snapshot(row)

    else:
        old_data = old_data or lifecycle_audit_snapshot(row)
        new_data = {}
    
    changed_fields = [
        field for field in old_data.keys() | new_data.keys()
        if old_data.get(field) != new_data.get(field)
    ]

    data = {
        "label": kind.replace("-", " ").title(),
        "project_id": project.id,
        "updated_by": request.user,
        "updated_on": timezone.now(),
        "action": action,
        "columns": ", ".join(changed_fields),
        "old_columns_val": json.dumps(
            [old_data.get(field) or "" for field in changed_fields],
            default=str
        ),
        "new_columns_val": json.dumps(
            [new_data.get(field) or "" for field in changed_fields],
            default=str
        ),    
    }
    
    try:
        return ProjectAudit.objects.create(**data)
    except DatabaseError as e:
        cause = e.__cause__

        raise            
    

def lifecycle_audit_snapshot(row):
    """Capture the actual child-model values before/after mutation."""
    data = {}

    excluded = {
        "id",
        "project",
        "created_by",
        "created_on",
        "updated_on",
    }

    for field in row._meta.concrete_fields:
        if field.name in excluded or field.primary_key:
            continue

        value = getattr(row, field.attname, None)

        if hasattr(value, "name"):  # FileField
            value = value.name or ""
        elif value is not None:
            value = str(value)

        data[field.name] = value

    return data
