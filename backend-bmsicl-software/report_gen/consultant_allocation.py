from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from .models import (
    ConsultantMaster,
    ConsultantType,
    Project,
    ProjectConsultantAllocation,
)


class ConsultantAllocationError(RuntimeError):
    pass


class ConsultantAllocationDecisionError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


@transaction.atomic
def allocate_next_design_consultant(
    project: Project,
    *,
    created_by=None,
) -> ProjectConsultantAllocation:
    if project.pk is None:
        raise ConsultantAllocationError(
            "Save the project before allocating a Design Consultant."
        )

    design_types = list(
        ConsultantType.objects.select_for_update()
        .filter(name__iexact="Design Consultant", is_active=True)
        .order_by("pk")
    )
    if not design_types:
        raise ConsultantAllocationError(
            "No active Design Consultant type is configured."
        )

    consultants = list(
        ConsultantMaster.objects.select_for_update()
        .filter(
            consultant_type__in=design_types,
            consultant_type__is_active=True,
            is_active=True,
            serial_number__isnull=False,
        )
        .order_by("serial_number", "pk")
    )
    if not consultants:
        raise ConsultantAllocationError(
            "No active Design Consultants have a serial number."
        )

    project_attempts = ProjectConsultantAllocation.objects.filter(project=project)
    latest_project_attempt = project_attempts.order_by(
        "-attempt_number", "-pk"
    ).first()
    if (
        latest_project_attempt is not None
        and latest_project_attempt.status
        != ProjectConsultantAllocation.Status.DENIED
    ):
        return latest_project_attempt

    attempted_consultant_ids = set(
        project_attempts.values_list("consultant_id", flat=True)
    )
    eligible_consultants = [
        consultant
        for consultant in consultants
        if consultant.pk not in attempted_consultant_ids
    ]
    if not eligible_consultants:
        raise ConsultantAllocationError(
            "Every active Design Consultant has already been tried for this project."
        )

    cursor = latest_project_attempt
    if cursor is None:
        cursor = ProjectConsultantAllocation.objects.order_by(
            "-assigned_at", "-pk"
        ).first()

    if cursor is None:
        consultant = eligible_consultants[0]
    else:
        cursor_key = (cursor.serial_number, cursor.consultant_id)
        consultant = next(
            (
                candidate
                for candidate in eligible_consultants
                if (candidate.serial_number, candidate.pk) > cursor_key
            ),
            eligible_consultants[0],
        )

    attempt_number = (
        latest_project_attempt.attempt_number + 1
        if latest_project_attempt is not None
        else 1
    )
    return ProjectConsultantAllocation.objects.create(
        project=project,
        consultant=consultant,
        serial_number=consultant.serial_number,
        attempt_number=attempt_number,
        reassigned_from=latest_project_attempt,
        created_by=created_by,
    )


def decide_consultant_allocation(
    project_id: int,
    allocation_id: int,
    decision: str,
    *,
    denial_reason: str = "",
    decided_by=None,
) -> tuple[ProjectConsultantAllocation, ProjectConsultantAllocation | None, str]:
    normalized_decision = (decision or "").strip().upper()
    if normalized_decision not in {
        ProjectConsultantAllocation.Status.ACCEPTED,
        ProjectConsultantAllocation.Status.DENIED,
    }:
        raise ConsultantAllocationDecisionError(
            "Decision must be ACCEPTED or DENIED."
        )

    reason = denial_reason.strip() if isinstance(denial_reason, str) else ""
    if normalized_decision == ProjectConsultantAllocation.Status.DENIED and not reason:
        raise ConsultantAllocationDecisionError(
            "A reason is required when denying a project."
        )

    with transaction.atomic():
        allocation = (
            ProjectConsultantAllocation.objects.select_for_update()
            .filter(project_id=project_id, pk=allocation_id)
            .first()
        )
        if allocation is None:
            raise ConsultantAllocationDecisionError(
                "Allocation not found for this project.", 404
            )
        if allocation.status != ProjectConsultantAllocation.Status.PENDING:
            raise ConsultantAllocationDecisionError(
                "This allocation has already been decided.", 409
            )

        allocation.status = normalized_decision
        allocation.denial_reason = (
            reason if normalized_decision == ProjectConsultantAllocation.Status.DENIED else ""
        )
        allocation.decided_at = timezone.now()
        allocation.decided_by = decided_by
        allocation.updated_by = decided_by
        allocation.save(
            update_fields=[
                "status",
                "denial_reason",
                "decided_at",
                "decided_by",
                "updated_by",
                "updated_on",
            ]
        )

    if normalized_decision == ProjectConsultantAllocation.Status.ACCEPTED:
        return allocation, None, ""

    try:
        reassignment = allocate_next_design_consultant(
            allocation.project,
            created_by=decided_by,
        )
    except ConsultantAllocationError as exc:
        return allocation, None, str(exc)
    return allocation, reassignment, ""
