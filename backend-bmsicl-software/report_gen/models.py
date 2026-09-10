from pathlib import Path
from uuid import uuid4

from django.db import models
from django.db.models import Q

from utility.models import BaseModel


class AmountUnit(models.TextChoices):
    CR = "CR", "Crore"
    LAKH = "LAKH", "Lakh"
    RUPEE = "RUPEE", "Rupee"


class ProjectStatus(models.TextChoices):
    NOT_STARTED = "NOT_STARTED"
    IN_TENDER = "IN_TENDER"
    TENDER_FINALISED = "TENDER_FINALISED"
    LOA_ISSUED = "LOA_ISSUED"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    HANDED_OVER = "HANDED_OVER"
    TO_BE_DROPPED = "TO_BE_DROPPED"
    DROPPED = "DROPPED"
    ON_HOLD = "ON_HOLD"
    LAND_ISSUE = "LAND_ISSUE"


class Blocker(models.TextChoices):
    LAND_NOT_AVAILABLE = "LAND_NOT_AVAILABLE"
    NOC_AWAITED = "NOC_AWAITED"
    FUND_AWAITED = "FUND_AWAITED"
    DRAWING_REVISION = "DRAWING_REVISION"
    CONTRACTOR_STOPPED = "CONTRACTOR_STOPPED"
    CONTRACTOR_BLACKLISTED = "CONTRACTOR_BLACKLISTED"
    APPROVAL_PENDING = "APPROVAL_PENDING"
    UTILITY_SHIFTING = "UTILITY_SHIFTING"
    LEGAL = "LEGAL"
    OTHER = "OTHER"


class PctScale(models.TextChoices):
    AS_GIVEN = "AS_GIVEN"
    RESCALED_FROM_FRACTION = "RESCALED_FROM_FRACTION"
    AMBIGUOUS = "AMBIGUOUS"


class ImportBatchStatus(models.TextChoices):
    PENDING = "PENDING"
    APPLYING = "APPLYING"
    APPLIED = "APPLIED"
    FAILED = "FAILED"
    REJECTED = "REJECTED"


class IssueSeverity(models.TextChoices):
    BLOCKER = "BLOCKER"
    WARN = "WARN"
    INFO = "INFO"


class District(BaseModel):
    name_en = models.CharField(max_length=80, unique=True)
    name_hi = models.CharField(max_length=80, blank=True)
    division = models.CharField(max_length=40, blank=True)
    region = models.CharField(max_length=8, blank=True)

    class Meta:
        db_table = "rg_districts"
        ordering = ["name_en"]

    def __str__(self):
        return self.name_en


class Constituency(BaseModel):
    district = models.ForeignKey(
        District, on_delete=models.CASCADE, related_name="constituencies"
    )
    name_en = models.CharField(max_length=255)

    class Meta:
        db_table = "rg_constituencies"
        unique_together = [("district", "name_en")]

    def __str__(self):
        return self.name_en


class Block(BaseModel):
    district = models.ForeignKey(
        District, on_delete=models.CASCADE, related_name="blocks"
    )
    name_en = models.CharField(max_length=255)

    class Meta:
        db_table = "rg_blocks"
        unique_together = [("district", "name_en")]

    def __str__(self):
        return self.name_en


class Scheme(BaseModel):
    code = models.CharField(max_length=32, unique=True)
    name_en = models.CharField(max_length=120)
    name_hi = models.CharField(max_length=120, blank=True)
    funder = models.CharField(max_length=32, blank=True)
    report_code = models.CharField(
        max_length=8,
        blank=True,
        help_text="R2/R3/R4/R5 if this scheme has a dedicated extract",
    )

    class Meta:
        db_table = "rg_schemes"

    def __str__(self):
        return self.code


class FacilityType(BaseModel):
    code = models.CharField(max_length=40, unique=True)
    name_en = models.CharField(max_length=120)
    major_project_class = models.CharField(max_length=32, blank=True)
    name_aliases = models.JSONField(default=list, blank=True)

    class Meta:
        db_table = "rg_facility_types"

    def __str__(self):
        return self.code


class Agency(BaseModel):
    name = models.CharField(max_length=255, unique=True)
    is_jv = models.BooleanField(default=False)
    is_blacklisted = models.BooleanField(default=False)

    class Meta:
        db_table = "rg_agencies"

    def __str__(self):
        return self.name


def project_loa_upload(instance, filename):
    ext = Path(filename or "").suffix.lower()[:12]
    return f"report_gen/projects/{instance.pk or 'new'}/loa/{uuid4().hex}{ext}"


def financial_bill_proof_upload(instance, filename):
    ext = Path(filename or "").suffix.lower()[:12]
    pk = instance.pk or "new"
    return f"report_gen/financial/{pk}/proof/{uuid4().hex}{ext}"


class Project(BaseModel):
    natural_key = models.CharField(max_length=512, db_index=True)
    natural_key_collision_seq = models.PositiveIntegerField(default=0)
    facility_type = models.ForeignKey(
        FacilityType,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="projects",
    )
    scheme = models.ForeignKey(
        Scheme,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="projects",
    )
    district = models.ForeignKey(
        District,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="projects",
    )
    constituency = models.ForeignKey(
        Constituency,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="projects",
    )
    block = models.ForeignKey(
        Block, null=True, blank=True, on_delete=models.SET_NULL, related_name="projects"
    )
    location_text = models.CharField(max_length=500, blank=True)
    project_group_name = models.CharField(max_length=255, blank=True)
    project_name = models.CharField(max_length=500)
    description = models.TextField(blank=True)
    project_letter_num = models.CharField(
        max_length=80, unique=True, null=True, blank=True
    )
    major_project_class = models.CharField(max_length=32, blank=True)
    aa_amount_rupees = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    aa_unit_as_entered = models.CharField(
        max_length=8, choices=AmountUnit.choices, blank=True
    )
    aa_amount_raw = models.TextField(blank=True)
    aa_amount_comments = models.TextField(blank=True)
    revised_aa_amount_rupees = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    revised_aa_amount_raw = models.TextField(blank=True)
    aa_amount_revision_date = models.DateField(null=True, blank=True)
    revised_aa_comments = models.TextField(blank=True)
    nit_publish_date_raw = models.CharField(max_length=255, blank=True)
    nit_publish_comment = models.TextField(blank=True)
    tec_completed_raw = models.CharField(max_length=255, blank=True)
    tec_completed_comment = models.TextField(blank=True)
    financial_complete_raw = models.CharField(max_length=255, blank=True)
    financial_complete_comment = models.TextField(blank=True)
    loa_issued_raw = models.CharField(max_length=255, blank=True)
    loa_issued_file = models.FileField(upload_to=project_loa_upload, blank=True)
    loa_issued_file_name = models.CharField(max_length=255, blank=True)
    loa_issued_note = models.CharField(
        max_length=255,
        blank=True,
        help_text="Yes / No / comments",
    )
    duration_tentative_raw = models.CharField(max_length=80, blank=True)
    duration_actual_raw = models.CharField(max_length=80, blank=True)
    status = models.CharField(max_length=32, choices=ProjectStatus.choices, blank=True)
    blocker = models.CharField(max_length=40, choices=Blocker.choices, blank=True)
    expected_completion_date = models.DateField(null=True, blank=True)
    expected_completion_raw = models.CharField(max_length=255, blank=True)
    count_in_rollups = models.BooleanField(default=True)
    source_file = models.CharField(max_length=255, blank=True)
    source_sheet = models.CharField(max_length=80, blank=True)
    source_row = models.IntegerField(null=True, blank=True)

    class Meta:
        db_table = "rg_projects"
        unique_together = [("natural_key", "natural_key_collision_seq")]
        ordering = ["district__name_en", "id"]

    def __str__(self):
        return self.project_name


class Contract(BaseModel):
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="contracts"
    )
    agency = models.ForeignKey(
        Agency,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="contracts",
    )
    agency_notes = models.TextField(blank=True)
    agreement_amount_rupees = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    agreement_amount_raw = models.TextField(blank=True)
    agreement_amount_comments = models.TextField(blank=True)
    revised_amount_rupees = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    revised_amount_raw = models.TextField(blank=True)
    agreement_date_raw = models.CharField(max_length=255, blank=True)
    work_order_date_raw = models.CharField(max_length=255, blank=True)
    is_package = models.BooleanField(default=False)
    start_date = models.DateField(null=True, blank=True)
    start_date_raw = models.CharField(max_length=255, blank=True)
    scheduled_completion_date = models.DateField(null=True, blank=True)
    scheduled_completion_raw = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "rg_contracts"


class ProgressSnapshot(BaseModel):
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="snapshots"
    )
    as_on_date = models.DateField()
    physical_pct = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )
    financial_pct = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )
    pct_scale_inferred = models.CharField(
        max_length=32, choices=PctScale.choices, blank=True
    )
    current_status_text = models.TextField(blank=True)
    remarks_text = models.TextField(blank=True)
    status = models.CharField(max_length=32, choices=ProjectStatus.choices, blank=True)
    blocker = models.CharField(max_length=40, choices=Blocker.choices, blank=True)
    source_file = models.CharField(max_length=255, blank=True)
    source_sheet = models.CharField(max_length=80, blank=True)
    source_row = models.IntegerField(null=True, blank=True)

    class Meta:
        db_table = "rg_progress_snapshots"
        unique_together = [("project", "as_on_date")]
        ordering = ["-as_on_date"]


PROGRESSION_PHOTO_LIMIT = 6
PROGRESSION_FILE_LIMIT = 6


def _progression_upload(kind, instance, filename):
    ext = Path(filename or "").suffix.lower()[:12]
    return (
        f"report_gen/progressions/{instance.progression_id}/{kind}/{uuid4().hex}{ext}"
    )


def progression_photo_upload(instance, filename):
    return _progression_upload("photos", instance, filename)


def progression_file_upload(instance, filename):
    return _progression_upload("files", instance, filename)


class ProjectProgression(BaseModel):
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="progressions"
    )
    report_date = models.DateField()
    physical_pct = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )
    financial_pct = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )
    amount_spent_rupees = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    amount_spent_raw = models.TextField(blank=True)
    status = models.CharField(max_length=32, choices=ProjectStatus.choices, blank=True)
    status_text = models.TextField(blank=True)
    comments = models.TextField(blank=True)
    created_by = models.ForeignKey(
        "authentication.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rg_progressions",
    )

    class Meta:
        db_table = "rg_project_progressions"
        unique_together = [("project", "report_date")]
        ordering = ["-report_date", "-id"]

    def __str__(self):
        return f"{self.project_id} @ {self.report_date}"


class FinancialReport(BaseModel):
    project = models.ForeignKey(
        Project,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="financial_reports",
    )
    project_group_name = models.CharField(max_length=255, blank=True, db_index=True)
    bill_submitted_date = models.DateField()
    bill_date = models.DateField(null=True, blank=True)
    bill_reimbursed_date = models.DateField(null=True, blank=True)
    bill_amount_hq_rupees = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    bill_amount_hq_raw = models.TextField(blank=True)
    bill_proof = models.FileField(upload_to=financial_bill_proof_upload, blank=True)
    bill_proof_name = models.CharField(max_length=255, blank=True)
    remarks = models.TextField(blank=True)
    created_by = models.ForeignKey(
        "authentication.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rg_financial_reports",
    )

    class Meta:
        db_table = "rg_financial_reports"
        ordering = ["-bill_submitted_date", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(project__isnull=False) | ~Q(project_group_name=""),
                name="rg_finrep_project_or_group",
            )
        ]
        indexes = [
            models.Index(
                fields=["-bill_submitted_date", "-id"], name="rg_finrep_date_idx"
            ),
        ]

    def __str__(self):
        target = self.project_id or self.project_group_name or "?"
        return f"{target} @ {self.bill_submitted_date}"


class FinancialForecast(BaseModel):
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="financial_forecasts"
    )
    expenditure_as_of_month = models.DateField(null=True, blank=True)
    expenditure_rupees = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    expenditure_raw = models.TextField(blank=True)
    fund_required_month = models.DateField()
    fund_requirement_rupees = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    fund_requirement_raw = models.TextField(blank=True)
    remarks = models.TextField(blank=True)
    created_by = models.ForeignKey(
        "authentication.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rg_financial_forecasts",
    )

    class Meta:
        db_table = "rg_financial_forecasts"
        ordering = ["-fund_required_month", "-id"]
        unique_together = [("project", "fund_required_month")]
        indexes = [
            models.Index(
                fields=["-fund_required_month", "-id"], name="rg_finfcst_month_idx"
            ),
        ]

    def __str__(self):
        return f"{self.project_id} @ {self.fund_required_month}"


class ProgressionPhoto(BaseModel):
    progression = models.ForeignKey(
        ProjectProgression, on_delete=models.CASCADE, related_name="photos"
    )
    image = models.ImageField(upload_to=progression_photo_upload)
    caption = models.CharField(max_length=255, blank=True)
    original_name = models.CharField(max_length=255, blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "rg_progression_photos"
        ordering = ["sort_order", "id"]


class ProgressionFile(BaseModel):
    progression = models.ForeignKey(
        ProjectProgression, on_delete=models.CASCADE, related_name="files"
    )
    file = models.FileField(upload_to=progression_file_upload)
    original_name = models.CharField(max_length=255, blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "rg_progression_files"
        ordering = ["sort_order", "id"]


class ImportBatch(BaseModel):
    source_filename = models.CharField(max_length=255)
    file_sha256 = models.CharField(max_length=64, db_index=True)
    as_on_date = models.DateField()
    imported_by = models.ForeignKey(
        "authentication.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rg_import_batches",
    )
    row_count = models.IntegerField(default=0)
    warning_count = models.IntegerField(default=0)
    processed_count = models.IntegerField(default=0)
    created_count = models.IntegerField(default=0)
    updated_count = models.IntegerField(default=0)
    snapshot_count = models.IntegerField(default=0)
    skipped_count = models.IntegerField(default=0)
    status = models.CharField(
        max_length=16,
        choices=ImportBatchStatus.choices,
        default=ImportBatchStatus.PENDING,
    )
    error_message = models.TextField(blank=True)
    parsed_rows = models.JSONField(default=list, blank=True)
    column_map = models.JSONField(default=dict, blank=True)
    mapping_confirmed = models.BooleanField(default=False)
    upload = models.FileField(upload_to="report_gen/imports/", blank=True)

    class Meta:
        db_table = "rg_import_batches"
        ordering = ["-id"]


class ImportIssue(BaseModel):
    batch = models.ForeignKey(
        ImportBatch, on_delete=models.CASCADE, related_name="issues"
    )
    source_sheet = models.CharField(max_length=80, blank=True)
    source_row = models.IntegerField(null=True, blank=True)
    column_name = models.CharField(max_length=80, blank=True)
    raw_value = models.TextField(blank=True)
    issue_type = models.CharField(max_length=40)
    severity = models.CharField(
        max_length=12, choices=IssueSeverity.choices, default=IssueSeverity.WARN
    )
    suggested_value = models.CharField(max_length=255, blank=True)
    resolved_value = models.CharField(max_length=255, blank=True)
    resolved_by = models.ForeignKey(
        "authentication.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rg_resolved_issues",
    )

    class Meta:
        db_table = "rg_import_issues"


class ReportRun(BaseModel):
    code = models.CharField(max_length=8)
    as_on_date = models.DateField()
    generated_by = models.ForeignKey(
        "authentication.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rg_report_runs",
    )
    params = models.JSONField(default=dict, blank=True)
    output_file = models.FileField(upload_to="report_gen/runs/", blank=True)
    row_count = models.IntegerField(default=0)

    class Meta:
        db_table = "rg_report_runs"
        ordering = ["-id"]


class InteractivePreset(BaseModel):
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    sheet_by = models.CharField(max_length=64, blank=True)
    columns = models.JSONField(default=list)
    setup_filters = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(
        "authentication.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rg_interactive_presets",
    )

    class Meta:
        db_table = "rg_interactive_presets"
        ordering = ["-updated_date", "-id"]

    def __str__(self):
        return self.title


class ActivitySource(models.TextChoices):
    CELL = "cell", "Cell"
    IMPORT = "import", "Import"
    UNDO = "undo", "Undo"


class ActivityEvent(BaseModel):
    actor = models.ForeignKey(
        "authentication.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rg_activity_events",
    )
    source = models.CharField(max_length=16, choices=ActivitySource.choices)
    entity_type = models.CharField(max_length=32, db_index=True)
    entity_id = models.PositiveIntegerField(db_index=True)
    entity_label = models.CharField(max_length=500, blank=True)
    field = models.CharField(max_length=40, blank=True)
    old_value = models.TextField(blank=True)
    new_value = models.TextField(blank=True)
    meta = models.JSONField(default=dict, blank=True)
    parent_event = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="reversals",
    )

    class Meta:
        db_table = "rg_activity_events"
        ordering = ["-id"]
        indexes = [
            models.Index(fields=["-id"], name="rg_activity_id_idx"),
            models.Index(
                fields=["entity_type", "entity_id", "-id"],
                name="rg_activity_entity_idx",
            ),
            models.Index(fields=["actor", "-id"], name="rg_activity_actor_idx"),
            models.Index(fields=["field", "-id"], name="rg_activity_field_idx"),
        ]
