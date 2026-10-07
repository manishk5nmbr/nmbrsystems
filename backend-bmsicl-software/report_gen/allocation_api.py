from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from authentication.access import can_access_district, can_view
from authentication.models import User
from core_app.view_helpers import parse_request_body

from .consultant_allocation import (
    ConsultantAllocationDecisionError,
    decide_consultant_allocation,
)
from .models import Project, ProjectConsultantAllocation


def _serialize_allocation(allocation):
    return {
        "id": allocation.id,
        "project_id": allocation.project_id,
        "consultant_id": allocation.consultant_id,
        "consultant_name": allocation.consultant.name,
        "serial_number": allocation.serial_number,
        "attempt_number": allocation.attempt_number,
        "status": allocation.status,
        "denial_reason": allocation.denial_reason,
        "assigned_at": allocation.assigned_at.isoformat(),
        "decided_at": allocation.decided_at.isoformat() if allocation.decided_at else None,
        "decided_by_id": allocation.decided_by_id,
        "reassigned_from_id": allocation.reassigned_from_id,
    }


def _can_decide_allocation(user) -> bool:
    return (
        getattr(user, "role", None)
        in {User.Role.ADMIN, User.Role.SU, User.Role.EDITOR}
        or getattr(user, "is_superuser", False)
    )


@login_required
@require_GET
def project_consultant_allocation_list(request, project_id: int):
    project = Project.objects.filter(pk=project_id).first()
    if project is None:
        return JsonResponse({"error": "Project not found."}, status=404)
    if not can_view(request.user) or not can_access_district(
        request.user, project.district_id
    ):
        return JsonResponse(
            {"error": "This project is outside your access."},
            status=403,
        )
    allocations = (
        ProjectConsultantAllocation.objects.filter(project_id=project_id)
        .select_related("consultant", "decided_by")
        .order_by("attempt_number", "pk")
    )
    items = []
    for allocation in allocations:
        item = _serialize_allocation(allocation)
        item["decided_by_name"] = (
            allocation.decided_by.get_full_name() or allocation.decided_by.username
            if allocation.decided_by_id
            else None
        )
        items.append(item)
    return JsonResponse({"items": items, "can_decide": _can_decide_allocation(request.user)})


@login_required
@csrf_exempt
@require_POST
def project_consultant_allocation_decision(request, project_id: int, allocation_id: int):
    user = request.user
    if not _can_decide_allocation(user):
        return JsonResponse(
            {"error": "Admin, Super User or Editor access is required."},
            status=403,
        )

    project = Project.objects.filter(pk=project_id).first()
    if project is None:
        return JsonResponse({"error": "Project not found."}, status=404)
    if not can_access_district(user, project.district_id):
        return JsonResponse(
            {"error": "This project is outside your district access."},
            status=403,
        )

    body = parse_request_body(request)
    if not isinstance(body, dict):
        return JsonResponse({"error": "Submit a valid JSON object."}, status=400)

    reason = body.get("denial_reason", body.get("reason", ""))
    if not isinstance(reason, str):
        return JsonResponse(
            {"error": "Denial reason must be text."},
            status=400,
        )

    try:
        allocation, reassignment, reassignment_error = decide_consultant_allocation(
            project_id,
            allocation_id,
            str(body.get("decision") or ""),
            denial_reason=reason,
            decided_by=user,
        )
    except ConsultantAllocationDecisionError as exc:
        return JsonResponse({"error": str(exc)}, status=exc.status)

    response = {
        "allocation": _serialize_allocation(allocation),
        "reassignment": (
            _serialize_allocation(reassignment) if reassignment is not None else None
        ),
    }
    if reassignment_error:
        response["reassignment_error"] = reassignment_error
    return JsonResponse(response)
