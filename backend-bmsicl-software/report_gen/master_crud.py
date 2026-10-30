"""Add / update / delete Project Master rows (rg_projects identity fields)."""

from uuid import uuid4

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models.fields.files import FileField
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from authentication.access import (
    can_access_district,
    can_add,
    can_delete,
    can_edit,
)
from core_app.view_helpers import parse_request_body
from .project_audit_service import project_audits_store

from .models import (
    ActivitySource,
    ArchivedProject,
    AdministrativeApproval,
    AdministrativeRevision,
    BoqDetail,
    EventImage,
    FinancialProgress,
    PhysicalProgress,
    PhysicalProgressImage,
    PhysicalProgressPhoto,
    PreliminaryProjectDetail,
    Project,
    ProjectAgreement,
    ProjectBill,
    ProjectBillPayment,
    ProjectConsultant,
    ProjectDpr,
    ProjectEvent,
    ProjectMilestone,
    ProjectStatus,
    SupplementaryDetail,
    TechnicalApproval,
    TechnicalRevision,
    TechnicalSanction,
    TenderDetail,
)

IDENTITY_FIELDS = (
    "district",
    "constituency",
    "subdivision",
    "block",
    "panchayat",
    "ward_no",
    "location",
    "gps_location",
    "latitude",
    "longitude",
    "fund",
    "project_group_name",
    "project_name",
    "description",
    "project_letter_num",
    "project_letter_date",
)

SCHEMA_FILE_MODELS = (
    ProjectConsultant,
    ProjectEvent,
    ProjectAgreement,
    TechnicalApproval,
    AdministrativeApproval,
    TechnicalSanction,
    BoqDetail,
    PreliminaryProjectDetail,
    ProjectDpr,
    AdministrativeRevision,
    TenderDetail,
    TechnicalRevision,
    SupplementaryDetail,
    ProjectMilestone,
    PhysicalProgress,
    FinancialProgress,
    ProjectBill,
    ProjectBillPayment,
)

def _parse_status(value: str) -> str:
    from .views import FieldEditError, _status_codes_matching_label

    text = (value or "").strip()
    if not text:
        return ""
    if text in ProjectStatus.values:
        return text
    codes = _status_codes_matching_label(text)
    if len(codes) == 1:
        return codes[0]
    raise FieldEditError("Enter a valid status")


def _apply_letter_date(project: Project, body: dict) -> None:
    from .views import FieldEditError, _parse_date

    if "project_letter_date" not in body:
        return
    raw = str(body.get("project_letter_date") or "").strip()
    if not raw:
        project.project_letter_date = None
    else:
        try:
            project.project_letter_date = _parse_date(raw)
        except (TypeError, ValueError):
            raise FieldEditError("Enter a valid project letter date")
    project.save(update_fields=["project_letter_date", "updated_date"])


def _apply_identity(project: Project, body: dict) -> None:
    from .classify import classify_facility
    from .models import FacilityType
    from .views import FieldEditError, _assign_natural_key, apply_project_field

    name = str(body.get("project_name") or project.project_name or "").strip()
    if not name:
        raise FieldEditError("Name of Project is required")
    district_name = str(body.get("district") or "").strip()
    if not project.pk or "district" in body:
        if not district_name and not project.district_id:
            raise FieldEditError("District Name is required")
    for field in IDENTITY_FIELDS:
        if field not in body:
            continue
        raw = body.get(field)
        text = "" if raw is None else str(raw)
        if field in {"project_letter_date"}:
            continue
        if field not in {"district", "project_name"} and not text.strip():
            if field == "project_letter_num":
                apply_project_field(project, field, "")
            elif field in {
                "constituency",
                "subdivision",
                "block",
                "panchayat",
                "ward_no",
                "fund",
                "location",
                "gps_location",
                "latitude",
                "longitude",
                "project_group_name",
                "description",
            }:
                apply_project_field(project, field, "")
            continue
        apply_project_field(project, field, text)
    if "status" in body:
        project.status = _parse_status(str(body.get("status") or ""))
        project.save(update_fields=["status", "updated_date"])
    project.refresh_from_db()    
    # Resolve the district first
    if not (project.project_name or "").strip():
        raise FieldEditError("Name of Project is required")
    if not project.district_id:
        raise FieldEditError("District Name is required")
    chosen = str(body.get("facility_type") or "").strip()
    facility = None
    major = ""
    if chosen:
        facility = (
            FacilityType.objects.filter(name_en__iexact=chosen).first()
            or FacilityType.objects.filter(code__iexact=chosen).first()
        )
        if not facility:
            raise FieldEditError("Select a valid facility type")
    else:
        facility_code, major = classify_facility(
            project.project_name, project.location_text or ""
        )
        facility = FacilityType.objects.filter(code=facility_code).first()
    project.facility_type = facility
    project.major_project_class = major or (
        facility.major_project_class if facility else ""
    )
    _assign_natural_key(project)
    project.save()


def _delete_row_files(rows) -> None:
    for row in rows:
        for field in row._meta.fields:
            if isinstance(field, FileField):
                stored = getattr(row, field.name, None)
                if stored:
                    try:
                        stored.delete(save=False)
                    except OSError:
                        pass


def delete_project_files(project_id=None) -> None:
    """Delete stored files of lifecycle rows (one project, or all when None)."""
    scope = {} if project_id is None else {"project_id": project_id}
    for model in SCHEMA_FILE_MODELS:
        _delete_row_files(model.objects.filter(**scope))
    photo_scope = {} if project_id is None else {"progress__project_id": project_id}
    _delete_row_files(PhysicalProgressPhoto.objects.filter(**photo_scope))
    _delete_row_files(PhysicalProgressImage.objects.filter(**photo_scope))
    image_scope = {} if project_id is None else {"event__project_id": project_id}
    _delete_row_files(EventImage.objects.filter(**image_scope))


def _payload(project: Project, request):
    from .master_grid import serialize_master_row
    return serialize_master_row(project.pk, request=request)

@login_required
@csrf_exempt
@require_POST
def project_master_create(request):
    from .activity import record_activity
    from .consultant_allocation import (
        ConsultantAllocationError,
        allocate_next_design_consultant,
    )
    from .views import FieldEditError
    if not can_add(request.user):
        return JsonResponse({"error": "Add access required"}, status=403)
    body = parse_request_body(request) or {}
    project_name = str(body.get("project_name") or "").strip()
    district_name = str(body.get("district") or "").strip()
    if not project_name:
        return JsonResponse({"error": "Name of Project is required"}, status=400)
    if not district_name:
        return JsonResponse({"error": "District Name is required"}, status=400)
    try:
        with transaction.atomic():
            project = Project.objects.create(
                project_name=project_name[:500],
                natural_key=f"master|{uuid4().hex}",
                source_file="project-master",
                source_sheet="Project Master",
            )
            project_audits_store(request,project,body,"create")
            _apply_identity(project, body)
            project.refresh_from_db()
            if not can_access_district(request.user, project.district_id):
                raise FieldEditError("This district is outside your access", 403)
            _apply_letter_date(project, body)
            allocate_next_design_consultant(project, created_by=request.user)
            record_activity(
                actor=request.user,
                source=ActivitySource.CELL,
                entity_type="project-master",
                entity_id=project.id,
                entity_label=project.project_name,
                field="project_name",
                old_value="",
                new_value=project.project_name,
                meta={
                    "action": "create",
                    "district": project.district.name_en if project.district else "",
                },
            )
    except FieldEditError as exc:
        return JsonResponse({"error": exc.message}, status=exc.status)
    except ConsultantAllocationError as exc:
        return JsonResponse({"error": str(exc)}, status=409)
    return JsonResponse({"project": _payload(project, request)}, status=201)    

@login_required
@csrf_exempt
@require_POST
def project_master_update(request, project_id):
    from .activity import record_activity
    from .views import FieldEditError

    if not can_edit(request.user):
        return JsonResponse({"error": "Edit access required"}, status=403)
    body = parse_request_body(request) or {}
    project = Project.objects.filter(pk=project_id).select_related("district").first()
    if not project:
        return JsonResponse({"error": "Project not found"}, status=404)
    if not can_access_district(request.user, project.district_id):
        return JsonResponse(
            {"error": "This district is outside your access"}, status=403
        )
    old_name = project.project_name
    try:
        with transaction.atomic():
            project_audits_store(request,project,body,"update")
            _apply_identity(project, body)
            
            project.refresh_from_db()
            if not can_access_district(request.user, project.district_id):
                raise FieldEditError("This district is outside your access", 403)
            _apply_letter_date(project, body)
            
            record_activity(
                actor=request.user,
                source=ActivitySource.CELL,
                entity_type="project-master",
                entity_id=project.id,
                entity_label=project.project_name,
                field="project_name",
                old_value=old_name,
                new_value=project.project_name,
                meta={
                    "action": "update",
                    "district": project.district.name_en if project.district else "",
                },
            )
    except FieldEditError as exc:
        return JsonResponse({"error": exc.message}, status=exc.status)
    return JsonResponse({"project": _payload(project, request)})

@login_required
@csrf_exempt
@require_POST
def project_master_delete(request, project_id):
    from .activity import record_activity

    if not (request.user.is_superuser or getattr(request.user, "role", None) == "SU"):
        return JsonResponse({"error": "Super user access required"}, status=403)
    body = parse_request_body(request) or {}
    if str(body.get("confirm") or "").strip().upper() != "DELETE":
        return JsonResponse(
            {"error": "Type DELETE to confirm removing this project"}, status=400
        )
    reason = str(body.get("reason") or "").strip()
    if not reason:
        return JsonResponse({"error": "A reason for deletion is required"}, status=400)
    project = Project.objects.filter(pk=project_id).select_related("district").first()
    if not project:
        return JsonResponse({"error": "Project not found"}, status=404)
    if not can_access_district(request.user, project.district_id):
        return JsonResponse(
            {"error": "This district is outside your access"}, status=403
        )
    label = project.project_name
    district = project.district.name_en if project.district else ""
    with transaction.atomic():
        snapshot = {
            field.name: str(getattr(project, field.name) or "")
            for field in project._meta.fields
            if field.name not in {"id"}
        }
        ArchivedProject.objects.create(
            original_project_id=project.pk,
            project_name=label,
            delete_reason=reason,
            archived_by=request.user,
            snapshot=snapshot,
        )
        delete_project_files(project.pk)
        project.delete()
        record_activity(
            actor=request.user,
            source=ActivitySource.CELL,
            entity_type="project-master",
            entity_id=project_id,
            entity_label=label,
            field="",
            old_value=label,
            new_value="",
            meta={"action": "delete", "district": district, "reason": reason},
        )
    return JsonResponse({"message": f"Removed {label}", "id": project_id})
