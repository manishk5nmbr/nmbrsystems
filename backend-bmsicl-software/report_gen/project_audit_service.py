from django.utils import timezone
from .models import (Block, Constituency,
                     ConsultantMaster, Country, District, 
                     FacilityType, Panchayat,Scheme, Subdivision,
                     Agency,ProjectAudit)            
                     
from django.http import JsonResponse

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
            "project_id": project.id,
            "updated_by": updated_by,
            "updated_on": now,
            "action": "update",
            "columns": ", ".join(changed_fields),
            "old_columns_val": ", ".join(
                str(changes[field]["old"]) for field in changed_fields
            ),
            "new_columns_val": ", ".join(
                str(changes[field]["new"]) for field in changed_fields
            ),
        }

    elif tag == "delete":
        data = {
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