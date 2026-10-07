"""Project lifecycle tables from docs/Data Details.xlsx → ProposedDBStructure.

ProjectId is a foreign key to rg_projects.id. CreatedOn / UpdatedOn are timestamps;
amount columns are decimals; date columns are dates.
"""

from django.conf import settings
from django.db import models

from utility.file_storage import (administrative_approval_upload,
                                  administrative_revision_upload, bills_upload,
                                  boq_upload, dpr_drawing_upload, dpr_upload,
                                  physical_progress_upload,
                                  physical_progress_work_upload, planning_upload,
                                  project_consultant_upload,
                                  project_event_attachment_upload,
                                  project_event_image_upload,
                                  supplementary_agreement_upload,
                                  technical_approval_upload,
                                  technical_revision_request_upload,
                                  technical_revision_upload,
                                  technical_sanction_upload,
                                  tender_evaluation_upload, tender_nit_upload,
                                  tender_upload)


def schema_attachment_upload(instance, filename):
    """Kept for historical migrations. New uploads use MediaUploadTo paths."""
    from pathlib import Path
    from uuid import uuid4

    ext = Path(filename or "").suffix.lower()[:12]
    folder = instance._meta.model_name
    project_id = getattr(instance, "project_id", None) or "new"
    return f"report_gen/schema/{folder}/{project_id}/{uuid4().hex}{ext}"


def physical_progress_photo_upload(instance, filename):
    """Kept for historical migrations."""
    from pathlib import Path
    from uuid import uuid4

    ext = Path(filename or "").suffix.lower()[:12]
    progress = getattr(instance, "progress", None)
    project_id = getattr(progress, "project_id", None) or "new"
    progress_id = getattr(instance, "progress_id", None) or "new"
    return (
        f"report_gen/schema/physicalprogressphoto/"
        f"{project_id}/{progress_id}/{uuid4().hex}{ext}"
    )


class ProjectLinkedModel(models.Model):
    project = models.ForeignKey(
        "report_gen.Project",
        on_delete=models.CASCADE,
        db_column="project_id",
        related_name="%(class)s_rows",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        db_column="created_by",
    )
    created_on = models.DateTimeField(auto_now_add=True, db_column="created_on")
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        db_column="updated_by",
    )
    updated_on = models.DateTimeField(auto_now=True, db_column="updated_on")

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        from .audit import stamp_user_fields

        stamp_user_fields(self)
        super().save(*args, **kwargs)


class TechnicalApproval(ProjectLinkedModel):
    letter_no = models.CharField(max_length=120, blank=True)
    approval_date = models.DateField(null=True, blank=True)
    amount = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    attachment = models.FileField(upload_to=technical_approval_upload, blank=True)
    attachment_name = models.CharField(max_length=255, blank=True)
    estimate_attachment = models.FileField(upload_to=technical_approval_upload, blank=True)
    estimate_attachment_name = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "rg_technical_approvals"
        ordering = ["-approval_date", "-id"]


class AdministrativeApproval(ProjectLinkedModel):
    letter_no = models.CharField(max_length=120, blank=True)
    approval_date = models.DateField(null=True, blank=True)
    amount = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    remarks = models.TextField(blank=True)
    attachment = models.FileField(upload_to=administrative_approval_upload, blank=True)
    attachment_name = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "rg_administrative_approvals"
        ordering = ["-approval_date", "-id"]


class TechnicalSanction(ProjectLinkedModel):
    letter_no = models.CharField(max_length=120, blank=True)
    sanction_date = models.DateField(null=True, blank=True)
    amount = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    attachment = models.FileField(upload_to=technical_sanction_upload, blank=True)
    attachment_name = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "rg_technical_sanctions"
        ordering = ["-sanction_date", "-id"]


class BoqDetail(ProjectLinkedModel):
    amount = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    attachment = models.FileField(upload_to=boq_upload, blank=True)
    attachment_name = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "rg_boq_details"
        ordering = ["-id"]


class PreliminaryProjectDetail(ProjectLinkedModel):
    amount = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    report_date = models.DateField(null=True, blank=True)
    attachment = models.FileField(upload_to=planning_upload, blank=True)
    attachment_name = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "rg_preliminary_project_details"
        ordering = ["-report_date", "-id"]


class ProjectDpr(ProjectLinkedModel):
    amount = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    report_date = models.DateField(null=True, blank=True)
    attachment = models.FileField(upload_to=dpr_upload, blank=True)
    attachment_name = models.CharField(max_length=255, blank=True)
    drawing_attachment = models.FileField(upload_to=dpr_drawing_upload, blank=True)
    drawing_attachment_name = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "rg_project_dpr"
        ordering = ["-report_date", "-id"]


class ProjectConsultant(ProjectLinkedModel):
    consultant_type = models.ForeignKey(
        "report_gen.ConsultantType",
        on_delete=models.PROTECT,
        related_name="project_consultants",
        db_column="consultant_type_id",
    )
    consultant = models.ForeignKey(
        "report_gen.ConsultantMaster",
        on_delete=models.PROTECT,
        related_name="project_assignments",
        db_column="consultant_id",
    )
    date_of_appointment = models.DateField(null=True, blank=True)
    appointment_letter_no = models.CharField(max_length=120, blank=True)
    appointment_letter_file = models.FileField(
        upload_to=project_consultant_upload, blank=True
    )
    appointment_letter_file_name = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "rg_project_consultants"
        ordering = ["-date_of_appointment", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "consultant"],
                name="rg_project_consultants_project_consultant_uniq",
            )
        ]


class ProjectConsultantAllocation(ProjectLinkedModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        ACCEPTED = "ACCEPTED", "Accepted"
        DENIED = "DENIED", "Denied"

    consultant = models.ForeignKey(
        "report_gen.ConsultantMaster",
        on_delete=models.PROTECT,
        related_name="allocation_attempts",
    )
    serial_number = models.PositiveIntegerField()
    attempt_number = models.PositiveIntegerField()
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.PENDING,
    )
    denial_reason = models.TextField(blank=True)
    assigned_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rg_consultant_allocation_decisions",
    )
    reassigned_from = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="reassignments",
    )

    class Meta:
        db_table = "rg_project_consultant_allocations"
        ordering = ["attempt_number", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "attempt_number"],
                name="rg_alloc_project_attempt_uniq",
            ),
            models.CheckConstraint(
                condition=models.Q(attempt_number__gt=0),
                name="rg_alloc_attempt_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(serial_number__gt=0),
                name="rg_alloc_serial_positive",
            ),
            models.CheckConstraint(
                condition=~models.Q(status="DENIED")
                | ~models.Q(denial_reason=""),
                name="rg_alloc_denial_reason_required",
            ),
        ]
        indexes = [
            models.Index(
                fields=["project", "status"],
                name="rg_alloc_project_status_idx",
            ),
        ]


class ProjectEvent(ProjectLinkedModel):
    # Event types (case-insensitive name) that also take a PDF attachment.
    PDF_EVENT_TYPES = ("utilization certificate",)

    event_type = models.ForeignKey(
        "report_gen.EventType",
        on_delete=models.PROTECT,
        related_name="project_events",
        db_column="event_type_id",
    )
    event_completed = models.BooleanField(default=False)
    event_date = models.DateField(null=True, blank=True)
    attachment = models.FileField(upload_to=project_event_attachment_upload, blank=True)
    attachment_name = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "rg_project_events"
        ordering = ["-event_date", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "event_type"],
                name="rg_project_events_project_event_type_uniq",
            )
        ]


class ProjectKeyFact(ProjectLinkedModel):
    fact_type = models.ForeignKey(
        "report_gen.FactType",
        on_delete=models.PROTECT,
        related_name="project_facts",
        db_column="fact_type_id",
    )
    value = models.DecimalField(
        max_digits=18, decimal_places=3, null=True, blank=True
    )
    unit = models.ForeignKey(
        "report_gen.UnitMaster",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="project_facts",
        db_column="unit_id",
    )

    class Meta:
        db_table = "rg_project_key_facts"
        ordering = ["fact_type__name", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "fact_type"],
                name="rg_project_key_facts_project_fact_type_uniq",
            )
        ]


class ProjectIssue(ProjectLinkedModel):
    class ResolutionStatus(models.TextChoices):
        OPEN = "OPEN", "Open"
        IN_PROGRESS = "IN_PROGRESS", "In Progress"
        RESOLVED = "RESOLVED", "Resolved"
        CLOSED = "CLOSED", "Closed"

    RESPONSIBLE_DEPARTMENTS = (
        "Forest Department",
        "Fire Department",
        "Environment Department",
        "Pollution Department",
        "Other",
    )

    issue_type = models.ForeignKey(
        "report_gen.IssueCategory",
        on_delete=models.PROTECT,
        related_name="project_issues",
        db_column="issue_type_id",
    )
    issue_details = models.TextField()
    reported_on = models.DateField()
    responsible_department = models.CharField(max_length=255, blank=True)
    resolution_status = models.CharField(
        max_length=20,
        choices=ResolutionStatus.choices,
        default=ResolutionStatus.OPEN,
    )
    resolution_remarks = models.TextField(blank=True)
    resolved_on = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "rg_project_issues"
        ordering = ["-reported_on", "-id"]


class EventImage(models.Model):
    event = models.ForeignKey(
        ProjectEvent,
        on_delete=models.CASCADE,
        related_name="images",
        db_column="event_id",
    )
    image = models.FileField(upload_to=project_event_image_upload)
    original_name = models.CharField(max_length=255, blank=True)
    created_on = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "rg_event_images"
        ordering = ["id"]


class AdministrativeRevision(ProjectLinkedModel):
    revised_amount = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    letter_no = models.CharField(max_length=120, blank=True)
    letter_date = models.DateField(null=True, blank=True)
    remarks = models.TextField(blank=True)
    attachment = models.FileField(upload_to=administrative_revision_upload, blank=True)
    attachment_name = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "rg_administrative_revisions"
        ordering = ["-letter_date", "-id"]


class TenderDetail(ProjectLinkedModel):
    nit_number = models.CharField(max_length=120, blank=True)
    nit_date = models.DateField(null=True, blank=True)
    nit_group = models.CharField(max_length=120, blank=True)
    nit_publish_date = models.DateField(null=True, blank=True)
    nit_remarks = models.TextField(blank=True)
    nit_iprd_attachment = models.FileField(upload_to=tender_nit_upload, blank=True)
    nit_iprd_attachment_name = models.CharField(max_length=255, blank=True)
    nit_newspaper_attachment = models.FileField(upload_to=tender_nit_upload, blank=True)
    nit_newspaper_attachment_name = models.CharField(max_length=255, blank=True)
    nit_cgm_attachment = models.FileField(upload_to=tender_nit_upload, blank=True)
    nit_cgm_attachment_name = models.CharField(max_length=255, blank=True)
    technical_evaluation_completed = models.DateField(null=True, blank=True)
    tender_evaluation_remarks = models.TextField(blank=True)
    financial_bid_completed = models.DateField(null=True, blank=True)
    financial_bid_remarks = models.TextField(blank=True)
    evaluation_attachment = models.FileField(
        upload_to=tender_evaluation_upload, blank=True
    )
    evaluation_attachment_name = models.CharField(max_length=255, blank=True)
    loa_issued = models.CharField(
        max_length=80,
        blank=True,
        choices=[("Yes", "Yes"), ("No", "No")],
    )
    loa_issue_date = models.DateField(null=True, blank=True)
    loa_attachment = models.FileField(upload_to=tender_upload, blank=True)
    loa_attachment_name = models.CharField(max_length=255, blank=True)
    agency = models.ForeignKey(
        "report_gen.Agency",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="tender_details",
        db_column="agency_id",
    )
    agreement_date = models.DateField(null=True, blank=True)
    agreement_amount = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    agreement_attachment = models.FileField(upload_to=tender_upload, blank=True)
    agreement_attachment_name = models.CharField(max_length=255, blank=True)
    security_deposit_amount = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    mode_of_deposit = models.CharField(max_length=40, blank=True)
    security_deposit_doc_no = models.CharField(max_length=120, blank=True)
    security_deposit_attachment = models.FileField(upload_to=tender_upload, blank=True)
    security_deposit_attachment_name = models.CharField(max_length=255, blank=True)
    security_deposit_returned_on = models.DateField(null=True, blank=True)
    work_order_no = models.CharField(max_length=120, blank=True)
    work_order_date = models.DateField(null=True, blank=True)
    work_order_attachment = models.FileField(upload_to=tender_upload, blank=True)
    work_order_attachment_name = models.CharField(max_length=255, blank=True)
    start_date = models.DateField(null=True, blank=True)
    duration_months = models.PositiveIntegerField(null=True, blank=True)
    completion_date = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "rg_tender_details"
        ordering = ["-nit_publish_date", "-id"]


class ProjectAgreement(ProjectLinkedModel):
    DEPOSIT_MODES = ("Online", "BG")
    BID_CHECK_OPTIONS = ("SBD", "Others")

    source = models.CharField(max_length=20, default="manual")
    agency = models.ForeignKey(
        "report_gen.Agency",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="project_agreements",
        db_column="agency_id",
    )
    agreement_date = models.DateField(null=True, blank=True)
    agreement_amount = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    agreement_attachment = models.FileField(upload_to=tender_upload, blank=True)
    agreement_attachment_name = models.CharField(max_length=255, blank=True)
    agreement_amount_comments = models.TextField(blank=True)
    agency_notes = models.TextField(blank=True)
    bid_check = models.CharField(max_length=20, blank=True)
    bid_check_remarks = models.TextField(blank=True)
    start_date = models.DateField(null=True, blank=True)
    duration_months = models.PositiveIntegerField(null=True, blank=True)
    completion_date = models.DateField(null=True, blank=True)
    actual_completion_date = models.DateField(null=True, blank=True)
    security_deposit_amount = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    mode_of_deposit = models.CharField(max_length=40, blank=True)
    security_deposit_doc_no = models.CharField(max_length=120, blank=True)
    security_deposit_attachment = models.FileField(upload_to=tender_upload, blank=True)
    security_deposit_attachment_name = models.CharField(max_length=255, blank=True)
    security_deposit_returned_on = models.DateField(null=True, blank=True)
    bg_maturity_date = models.DateField(null=True, blank=True)
    work_order_no = models.CharField(max_length=120, blank=True)
    work_order_date = models.DateField(null=True, blank=True)
    work_order_attachment = models.FileField(upload_to=tender_upload, blank=True)
    work_order_attachment_name = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "rg_project_agreements"
        ordering = ["-agreement_date", "-id"]


class TechnicalRevision(ProjectLinkedModel):
    revised_amount = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    letter_no = models.CharField(max_length=120, blank=True)
    letter_date = models.DateField(null=True, blank=True)
    # Letter requested from BMSICL.
    request_attachment = models.FileField(
        upload_to=technical_revision_request_upload, blank=True
    )
    request_attachment_name = models.CharField(max_length=255, blank=True)
    # Letter provided by the department.
    attachment = models.FileField(upload_to=technical_revision_upload, blank=True)
    attachment_name = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "rg_technical_revisions"
        ordering = ["-letter_date", "-id"]


class SupplementaryDetail(ProjectLinkedModel):
    letter_no = models.CharField(max_length=120, blank=True)
    letter_date = models.DateField(null=True, blank=True)
    attachment = models.FileField(upload_to=supplementary_agreement_upload, blank=True)
    attachment_name = models.CharField(max_length=255, blank=True)
    expected_completion = models.DateField(null=True, blank=True)
    extension_till = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "rg_supplementary_details"
        ordering = ["-letter_date", "-id"]


class ExtensionOfTime(ProjectLinkedModel):
    extension_granted = models.CharField(max_length=3, blank=True)  # "Yes" / "No"
    reason = models.TextField(blank=True)
    extension_days = models.PositiveIntegerField(null=True, blank=True)
    expected_completion_date = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "rg_extensions_of_time"
        ordering = ["-expected_completion_date", "-id"]


class FinancialProjection(ProjectLinkedModel):
    agreement = models.ForeignKey(
        ProjectAgreement,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="financial_projections",
        db_column="agreement_id",
    )
    as_on_date = models.DateField()
    assumed_expenditure_amount = models.DecimalField(max_digits=18, decimal_places=2)
    actual_expenditure_amount = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    difference_amount = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )

    class Meta:
        db_table = "rg_financial_projections"
        ordering = ["as_on_date", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "as_on_date"],
                name="rg_financial_projection_project_date_uniq",
            )
        ]


class ProjectMilestone(ProjectLinkedModel):
    work_details = models.TextField(blank=True)
    as_on_date = models.DateField(null=True, blank=True)
    physical_pct = models.DecimalField(
        max_digits=8, decimal_places=3, null=True, blank=True
    )
    expenditure_amount = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    financial_pct = models.DecimalField(
        max_digits=8, decimal_places=3, null=True, blank=True
    )

    class Meta:
        db_table = "rg_project_milestones"
        ordering = ["-as_on_date", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(physical_pct__isnull=True)
                | models.Q(physical_pct__gte=0, physical_pct__lte=100),
                name="rg_milestones_physical_pct_0_100",
            ),
            models.CheckConstraint(
                condition=models.Q(financial_pct__isnull=True)
                | models.Q(financial_pct__gte=0, financial_pct__lte=100),
                name="rg_milestones_financial_pct_0_100",
            ),
            models.CheckConstraint(
                condition=models.Q(expenditure_amount__isnull=True)
                | models.Q(expenditure_amount__gte=0),
                name="rg_milestones_expenditure_nonnegative",
            ),
        ]


class PhysicalProgress(ProjectLinkedModel):
    report_date = models.DateField(null=True, blank=True)
    physical_pct = models.DecimalField(
        max_digits=8, decimal_places=3, null=True, blank=True
    )
    remarks = models.TextField(blank=True)
    photo = models.FileField(upload_to=physical_progress_upload, blank=True)
    photo_name = models.CharField(max_length=255, blank=True)
    latitude = models.DecimalField(
        max_digits=10, decimal_places=7, null=True, blank=True
    )
    longitude = models.DecimalField(
        max_digits=10, decimal_places=7, null=True, blank=True
    )
    address = models.CharField(max_length=500, blank=True)
    update_remarks = models.TextField(blank=True)

    class Meta:
        db_table = "rg_physical_progress"
        ordering = ["-report_date", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(physical_pct__isnull=True)
                | models.Q(physical_pct__gte=0, physical_pct__lte=100),
                name="rg_physical_progress_pct_0_100",
            )
        ]


class PhysicalProgressDetails(ProjectLinkedModel):
    report_date = models.DateField(null=True, blank=True)
    block_name = models.CharField(max_length=255, blank=True)
    work_type = models.ForeignKey(
        "report_gen.PhysicalWorkType",
        on_delete=models.PROTECT,
        related_name="progress_details",
        db_column="work_type_id",
    )
    progress_percent = models.DecimalField(
        max_digits=8, decimal_places=3, null=True, blank=True
    )
    progress_remarks = models.TextField(blank=True)

    class Meta:
        db_table = "rg_physical_progress_details"
        ordering = ["-report_date", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(progress_percent__isnull=True)
                | models.Q(progress_percent__gte=0, progress_percent__lte=100),
                name="rg_physical_progress_details_pct_0_100",
            )
        ]


class PhysicalProgressImage(models.Model):
    progress = models.ForeignKey(
        PhysicalProgressDetails,
        on_delete=models.CASCADE,
        related_name="photos",
        db_column="progress_id",
    )
    image = models.FileField(upload_to=physical_progress_work_upload)
    original_name = models.CharField(max_length=255, blank=True)
    created_on = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "rg_physical_progress_images"
        ordering = ["id"]


class PhysicalProgressPhoto(models.Model):
    progress = models.ForeignKey(
        PhysicalProgress,
        on_delete=models.CASCADE,
        related_name="photos",
    )
    image = models.FileField(upload_to=physical_progress_upload)
    original_name = models.CharField(max_length=255, blank=True)
    caption = models.CharField(max_length=255, blank=True)
    latitude = models.DecimalField(
        max_digits=10, decimal_places=7, null=True, blank=True
    )
    longitude = models.DecimalField(
        max_digits=10, decimal_places=7, null=True, blank=True
    )
    address = models.CharField(max_length=500, blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)
    created_on = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "rg_physical_progress_photos"
        ordering = ["sort_order", "id"]


class FinancialProgress(ProjectLinkedModel):
    report_date = models.DateField(null=True, blank=True)
    financial_pct = models.DecimalField(
        max_digits=8, decimal_places=3, null=True, blank=True
    )
    remarks = models.TextField(blank=True)
    update_remarks = models.TextField(blank=True)

    class Meta:
        db_table = "rg_financial_progress"
        ordering = ["-report_date", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(financial_pct__isnull=True)
                | models.Q(financial_pct__gte=0, financial_pct__lte=100),
                name="rg_financial_progress_pct_0_100",
            )
        ]


class ProjectBill(ProjectLinkedModel):
    amount_submitted_hq = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    ra_bill_number = models.CharField(max_length=80, blank=True)
    ra_bill_date = models.DateField(null=True, blank=True)
    submitted_date = models.DateField(null=True, blank=True)
    attachment = models.FileField(upload_to=bills_upload, blank=True)
    attachment_name = models.CharField(max_length=255, blank=True)
    basic_amount = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    gst_percent = models.DecimalField(
        max_digits=8, decimal_places=3, null=True, blank=True
    )
    gst_amount = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    amount_with_gst = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    remarks = models.TextField(blank=True)

    class Meta:
        db_table = "rg_project_bills"
        ordering = ["-ra_bill_date", "-id"]


class ProjectBillPayment(ProjectLinkedModel):
    bill = models.ForeignKey(
        ProjectBill,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="payments",
    )
    ra_bill_number = models.CharField(max_length=80, blank=True)
    gross_amount = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    it_tds_percent = models.DecimalField(
        max_digits=8, decimal_places=3, null=True, blank=True
    )
    it_tds_amount = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    gst_tds_percent = models.DecimalField(
        max_digits=8, decimal_places=3, null=True, blank=True
    )
    cgst_tds_amount = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    sgst_tds_amount = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    igst_tds_amount = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    royalty = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    seigniorage_fee = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    escalation_bill = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    penalty = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    milestone = models.CharField(max_length=255, blank=True)
    centage = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    cgst_on_centage = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    sgst_on_centage = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    total_centage = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    amount_paid = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    payment_date = models.DateField(null=True, blank=True)
    allotted_fund = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    balance = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )

    class Meta:
        db_table = "rg_project_bill_payments"
        ordering = ["-payment_date", "-id"]
