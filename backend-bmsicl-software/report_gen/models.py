from django.conf import settings
from django.db import models
from django.db.models import F, Q, Value
from django.db.models.functions import Coalesce
from utility.file_storage import agency_order_upload, import_upload, run_upload
from utility.models import BaseModel

from .audit import RecordAudit, RecordAuditAction
from .project_audit import ProjectAudit

from .schema_models import (
    AdministrativeApproval,
    AdministrativeRevision,
    BoqDetail,
    EventImage,
    ExtensionOfTime,
    FinancialProgress,
    FinancialProjection,
    PhysicalProgress,
    PhysicalProgressDetails,
    PhysicalProgressImage,
    PhysicalProgressPhoto,
    PreliminaryProjectDetail,
    ProjectAgreement,
    ProjectBill,
    ProjectBillPayment,
    ProjectConsultant,
    ProjectConsultantAllocation,
    ProjectDpr,
    ProjectEvent,
    ProjectIssue,
    ProjectKeyFact,
    ProjectMilestone,
    SupplementaryDetail,
    TechnicalApproval,
    TechnicalRevision,
    TechnicalSanction,
    TenderDetail,
)


def agency_status_order_upload(instance, filename):
    """Kept for historical migrations."""
    from pathlib import Path
    from uuid import uuid4

    ext = Path(filename or "").suffix.lower()[:12]
    agency_id = getattr(instance, "agency_id", None) or "new"
    return f"report_gen/agencies/{agency_id}/orders/{uuid4().hex}{ext}"


def project_loa_upload(instance, filename):
    """Kept for historical migrations."""
    from pathlib import Path
    from uuid import uuid4

    ext = Path(filename or "").suffix.lower()[:12]
    return f"report_gen/projects/{instance.pk or 'new'}/loa/{uuid4().hex}{ext}"


def financial_bill_proof_upload(instance, filename):
    """Kept for historical migrations."""
    from pathlib import Path
    from uuid import uuid4

    ext = Path(filename or "").suffix.lower()[:12]
    pk = instance.pk or "new"
    return f"report_gen/financial/{pk}/proof/{uuid4().hex}{ext}"


def _progression_upload(kind, instance, filename):
    from pathlib import Path
    from uuid import uuid4

    ext = Path(filename or "").suffix.lower()[:12]
    return (
        f"report_gen/progressions/{instance.progression_id}/{kind}/{uuid4().hex}{ext}"
    )


def progression_photo_upload(instance, filename):
    """Kept for historical migrations."""
    return _progression_upload("photos", instance, filename)


def progression_file_upload(instance, filename):
    """Kept for historical migrations."""
    return _progression_upload("files", instance, filename)


class ProjectStatus(models.TextChoices):
    COMPLETED = "COMPLETED", "Completed"
    DROPPED = "DROPPED", "Dropped"
    IN_PROGRESS = "IN_PROGRESS", "In-Progress"
    IN_TENDER = "IN_TENDER", "In-Tender"
    LOA_ISSUED = "LOA_ISSUED", "LoA/Agreement"
    OTHERS = "OTHERS", "Others"
    NOT_STARTED = "NOT_STARTED", "Work Not Started"
    LAND_ISSUE = "LAND_ISSUE", "Land Issue"


#: Retired status codes and labels -> the status they count as now. Old Excel
#: files may still carry them; the import maps them and flags RETIRED_STATUS.
RETIRED_STATUSES = {
    "HANDED_OVER": ("Handed over", ProjectStatus.COMPLETED),
    "TO_BE_DROPPED": ("To be dropped", ProjectStatus.DROPPED),
    "TENDER_FINALISED": ("Tender finalised", ProjectStatus.IN_TENDER),
    "ON_HOLD": ("On hold", ProjectStatus.OTHERS),
}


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


class AgencyStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Active"
    DEBARRED = "DEBARRED", "De-barred"
    BLACKLISTED = "BLACKLISTED", "Blacklisted"


#: Agencies default to India when no country is supplied.
DEFAULT_COUNTRY_CODE = "IN"
DEFAULT_AGENCY_TYPES = (
    ("PROPRIETORSHIP", "Proprietorship"),
    ("PRIVATE_LIMITED", "Private Limited Company"),
)
DEFAULT_CONSULTANT_TYPES = (
    "Design Consultant",
    "Supervision Consultant",
)
DEFAULT_EVENT_TYPES = (
    "Bhumi Pujan",
    "Foundation Stone Laying",
    "Inauguration",
    "Handed Over",
)
DEFAULT_FACT_TYPES = (
    "Number of Beds",
    "Number of Blocks",
    "Total Area",
    "Built-up Area",
    "Number of Floors",
)
DEFAULT_UNITS = (
    "Nos.",
    "Sqr. Ft.",
    "Sqr. Mtr.",
    "Acre",
    "Hectare",
    "Beds",
    "Blocks",
    "Floors",
)
DEFAULT_ISSUE_CATEGORIES = (
    "Land Issue",
    "Departmental Clearance",
    "Administrative Approvals",
)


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


class Subdivision(BaseModel):
    district = models.ForeignKey(
        District, on_delete=models.CASCADE, related_name="subdivisions"
    )
    name_en = models.CharField(max_length=255)

    class Meta:
        db_table = "rg_subdivisions"
        unique_together = [("district", "name_en")]

    def __str__(self):
        return self.name_en


class Panchayat(BaseModel):
    district = models.ForeignKey(
        District, on_delete=models.CASCADE, related_name="panchayats"
    )
    name_en = models.CharField(max_length=255)

    class Meta:
        db_table = "rg_panchayats"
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


class Country(BaseModel):
    code = models.CharField(max_length=3, unique=True, help_text="ISO alpha-2, e.g. IN")
    name = models.CharField(max_length=80)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "rg_countries"
        ordering = ["name"]
        verbose_name_plural = "countries"

    def __str__(self):
        return self.code


class AgencyType(BaseModel):
    name = models.CharField(max_length=120, unique=True)
    code = models.CharField(max_length=40, unique=True)
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "rg_agency_types"
        ordering = ["sort_order", "name"]

    def __str__(self):
        return self.name


class ConsultantType(BaseModel):
    name = models.CharField(max_length=120, unique=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "rg_consultant_types"
        ordering = ["name"]

    def __str__(self):
        return self.name


class EventType(BaseModel):
    name = models.CharField(max_length=120, unique=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "rg_event_type_master"
        ordering = ["name"]

    def __str__(self):
        return self.name


class PhysicalWorkType(BaseModel):
    name = models.CharField(max_length=120, unique=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "rg_physical_work_types"
        ordering = ["name"]

    def __str__(self):
        return self.name


class FactType(BaseModel):
    name = models.CharField(max_length=120, unique=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "rg_fact_type_master"
        ordering = ["name"]

    def __str__(self):
        return self.name


class UnitMaster(BaseModel):
    name = models.CharField(max_length=80, unique=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "rg_unit_master"
        ordering = ["name"]

    def __str__(self):
        return self.name


class IssueCategory(BaseModel):
    name = models.CharField(max_length=120, unique=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "rg_issue_category_master"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Agency(BaseModel):
    name = models.CharField(max_length=255, unique=True)
    registration_number = models.CharField(max_length=80, blank=True)
    company_type = models.ForeignKey(
        AgencyType,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="agencies",
    )
    contact_no1 = models.CharField(max_length=32, blank=True)
    contact_no2 = models.CharField(max_length=32, blank=True)
    email_id = models.EmailField(max_length=254, blank=True)
    address = models.TextField(blank=True)
    city = models.CharField(max_length=120, blank=True)
    state = models.CharField(max_length=120, blank=True)
    pin_code = models.CharField(max_length=12, blank=True)
    country = models.ForeignKey(
        Country,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="agencies",
    )
    cin_no = models.CharField(max_length=32, blank=True)
    pan_no = models.CharField(max_length=16, blank=True)
    gst_no = models.CharField(max_length=20, blank=True)
    aadhar_no = models.CharField(max_length=16, blank=True)
    registration_valid_from = models.DateField(null=True, blank=True)
    registration_valid_to = models.DateField(null=True, blank=True)
    current_status = models.CharField(
        max_length=16,
        choices=AgencyStatus.choices,
        default=AgencyStatus.ACTIVE,
    )
    status_effected_from = models.DateField(null=True, blank=True)
    status_effected_to = models.DateField(null=True, blank=True)
    is_jv = models.BooleanField(default=False)

    #: Fields the status window is derived from, plus the window itself.
    STATUS_WINDOW_FIELDS = (
        "current_status",
        "registration_valid_from",
        "registration_valid_to",
        "status_effected_from",
        "status_effected_to",
    )

    class Meta:
        db_table = "rg_agencies"
        ordering = ["name"]
        verbose_name_plural = "agencies"
        constraints = [
            models.UniqueConstraint(
                fields=["registration_number"],
                condition=~Q(registration_number=""),
                name="rg_agencies_registration_number_uniq",
            ),
            models.UniqueConstraint(
                fields=["cin_no"],
                condition=~Q(cin_no=""),
                name="rg_agencies_cin_no_uniq",
            ),
            models.UniqueConstraint(
                fields=["pan_no"],
                condition=~Q(pan_no=""),
                name="rg_agencies_pan_no_uniq",
            ),
            models.UniqueConstraint(
                fields=["gst_no"],
                condition=~Q(gst_no=""),
                name="rg_agencies_gst_no_uniq",
            ),
            models.UniqueConstraint(
                fields=["aadhar_no"],
                condition=~Q(aadhar_no=""),
                name="rg_agencies_aadhar_no_uniq",
            ),
        ]

    def __str__(self):
        return self.name

    @property
    def is_blacklisted(self) -> bool:
        return self.current_status == AgencyStatus.BLACKLISTED

    @property
    def is_active_agency(self) -> bool:
        return self.current_status == AgencyStatus.ACTIVE

    def sync_status_dates(self) -> None:
        """An active agency's status window is exactly its registration window.

        De-barred and blacklisted windows are entered by hand, so they are left
        untouched here.
        """
        if self.current_status == AgencyStatus.ACTIVE:
            self.status_effected_from = self.registration_valid_from
            self.status_effected_to = self.registration_valid_to

    def save(self, *args, **kwargs):
        if self._state.adding and self.country_id is None:
            self.country = Country.objects.filter(code=DEFAULT_COUNTRY_CODE).first()
        self.sync_status_dates()
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            fields = set(update_fields)
            if fields.intersection(self.STATUS_WINDOW_FIELDS):
                fields.update(self.STATUS_WINDOW_FIELDS)
                kwargs["update_fields"] = sorted(fields)
        super().save(*args, **kwargs)


class AgencyStatusEvent(BaseModel):
    """One row per agency status change, kept forever.

    Answers "how many times has this agency been blacklisted, by whom, and on
    what authority", and equally "who lifted the blacklisting". Everything
    except the agency and the new status is optional, because the order paper
    is not always to hand when the change is recorded.
    """

    agency = models.ForeignKey(
        Agency, on_delete=models.CASCADE, related_name="status_events"
    )
    from_status = models.CharField(
        max_length=16, choices=AgencyStatus.choices, blank=True
    )
    to_status = models.CharField(max_length=16, choices=AgencyStatus.choices)
    effected_from = models.DateField(null=True, blank=True)
    effected_to = models.DateField(null=True, blank=True)
    order_no = models.CharField(max_length=120, blank=True)
    order_date = models.DateField(null=True, blank=True)
    order_file = models.FileField(upload_to=agency_order_upload, blank=True)
    order_file_name = models.CharField(max_length=255, blank=True)
    remarks = models.TextField(blank=True)
    changed_by = models.ForeignKey(
        "authentication.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rg_agency_status_events",
    )

    class Meta:
        db_table = "rg_agency_status_events"
        ordering = ["-created_date", "-id"]
        indexes = [
            models.Index(
                fields=["agency", "-created_date"], name="rg_agencystat_agency_idx"
            ),
            models.Index(
                fields=["to_status", "-created_date"], name="rg_agencystat_to_idx"
            ),
        ]

    def __str__(self):
        return f"{self.agency_id}: {self.from_status or '-'} -> {self.to_status}"


class ConsultantMaster(BaseModel):
    name = models.CharField(max_length=255, unique=True)
    consultant_type = models.ForeignKey(
        ConsultantType,
        on_delete=models.PROTECT,
        related_name="consultants",
    )
    serial_number = models.PositiveIntegerField(null=True, blank=True)
    contact_no1 = models.CharField(max_length=32, blank=True)
    contact_no2 = models.CharField(max_length=32, blank=True)
    city = models.CharField(max_length=120, blank=True)
    state = models.CharField(max_length=120, blank=True)
    pin_code = models.CharField(max_length=12, blank=True)
    country = models.ForeignKey(
        Country,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="consultants",
    )
    cin_no = models.CharField(max_length=32, blank=True)
    pan_no = models.CharField(max_length=16, blank=True)
    gst_no = models.CharField(max_length=20, blank=True)
    aadhar_no = models.CharField(max_length=16, blank=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        db_table = "rg_consultant_master"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["consultant_type", "serial_number"],
                name="rg_cons_type_serial_uniq",
            ),
            models.CheckConstraint(
                condition=Q(serial_number__gt=0) | Q(serial_number__isnull=True),
                name="rg_cons_serial_positive",
            ),
            models.UniqueConstraint(
                fields=["cin_no"],
                condition=~Q(cin_no=""),
                name="rg_consultant_master_cin_no_uniq",
            ),
            models.UniqueConstraint(
                fields=["pan_no"],
                condition=~Q(pan_no=""),
                name="rg_consultant_master_pan_no_uniq",
            ),
            models.UniqueConstraint(
                fields=["gst_no"],
                condition=~Q(gst_no=""),
                name="rg_consultant_master_gst_no_uniq",
            ),
            models.UniqueConstraint(
                fields=["aadhar_no"],
                condition=~Q(aadhar_no=""),
                name="rg_consultant_master_aadhar_no_uniq",
            ),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if self._state.adding and self.country_id is None:
            self.country = Country.objects.filter(code=DEFAULT_COUNTRY_CODE).first()
        super().save(*args, **kwargs)


PROJECT_CODE_PREFIX = "PRJ-"


def project_code_for(pk: int) -> str:
    """Stable Excel round-trip key, e.g. PRJ-000123. Never reused or edited."""
    return f"{PROJECT_CODE_PREFIX}{int(pk):06d}"


def assign_missing_project_codes() -> int:
    """Fill project_code for rows created without one (e.g. bulk_create)."""
    missing = list(
        Project.objects.filter(project_code__isnull=True).values_list("pk", flat=True)
    )
    for pk in missing:
        Project.objects.filter(pk=pk, project_code__isnull=True).update(
            project_code=project_code_for(pk)
        )
    return len(missing)


class Project(BaseModel):
    project_code = models.CharField(
        max_length=20,
        unique=True,
        null=True,
        blank=True,
        editable=False,
        help_text="System key for Excel download/update (PRJ-000123)",
    )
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
    subdivision = models.ForeignKey(
        Subdivision,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="projects",
    )
    block = models.ForeignKey(
        Block, null=True, blank=True, on_delete=models.SET_NULL, related_name="projects"
    )
    panchayat = models.ForeignKey(
        Panchayat,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="projects",
    )
    ward_no = models.TextField(blank=True)
    location_text = models.CharField(max_length=500, blank=True)
    gps_location = models.CharField(max_length=255, blank=True)
    latitude = models.CharField(max_length=40, blank=True)
    longitude = models.CharField(max_length=40, blank=True)
    project_group_name = models.CharField(max_length=255, blank=True)
    project_name = models.CharField(max_length=500)
    description = models.TextField(blank=True)
    project_letter_num = models.CharField(
        max_length=80, unique=True, null=True, blank=True
    )
    project_letter_date = models.DateField(null=True, blank=True)
    major_project_class = models.CharField(max_length=32, blank=True)
    status = models.CharField(max_length=32, choices=ProjectStatus.choices, blank=True)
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

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.pk and not self.project_code:
            self.project_code = project_code_for(self.pk)
            Project.objects.filter(pk=self.pk).update(project_code=self.project_code)


class ArchivedProject(BaseModel):
    original_project_id = models.PositiveIntegerField(unique=True)
    project_name = models.CharField(max_length=500)
    delete_reason = models.TextField()
    archived_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    snapshot = models.JSONField(default=dict)

    class Meta:
        db_table = "rg_archived_projects"
        ordering = ["-created_date"]


class SchemeStatusSnapshot(BaseModel):
    """Project status counts per scheme and district for one month (Scheme Wise Dashboard trend).

    The row for the running month is replaced on every capture, so once a month ends its
    rows hold the counts as they were at the last capture of that month. A blank scheme
    holds projects without a scheme, so "All" schemes adds up to the whole register.
    """

    month = models.DateField(help_text="First day of the month")
    scheme = models.ForeignKey(
        Scheme,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="status_snapshots",
    )
    district = models.ForeignKey(
        District,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="scheme_status_snapshots",
    )
    completed = models.PositiveIntegerField(default=0)
    in_progress = models.PositiveIntegerField(default=0)
    tender = models.PositiveIntegerField(default=0)
    loa = models.PositiveIntegerField(default=0)
    not_started = models.PositiveIntegerField(default=0)
    dropped = models.PositiveIntegerField(default=0)
    land_issue = models.PositiveIntegerField(default=0)
    others = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "rg_scheme_status_snapshots"
        ordering = ["month", "scheme_id", "district_id"]
        constraints = [
            # Coalesce so a blank scheme or district still counts as one key.
            models.UniqueConstraint(
                F("month"),
                Coalesce("scheme", Value(0)),
                Coalesce("district", Value(0)),
                name="rg_scheme_snap_month_uniq",
            ),
        ]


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
    upload = models.FileField(upload_to=import_upload, blank=True)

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
    output_file = models.FileField(upload_to=run_upload, blank=True)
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
    # Global reports are listed for every user; private ones only for the owner (and admins).
    is_global = models.BooleanField(default=False)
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


class PresentationPreset(BaseModel):
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    template = models.CharField(max_length=64)
    deck_title = models.CharField(max_length=200, blank=True)
    setup_filters = models.JSONField(default=dict, blank=True)
    settings = models.JSONField(default=dict, blank=True)
    is_global = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        "authentication.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rg_presentation_presets",
    )

    class Meta:
        db_table = "rg_presentation_presets"
        ordering = ["-updated_date", "-id"]

    def __str__(self):
        return self.title


class ReportDownload(BaseModel):
    """One row per Excel / PPT report file a user downloaded.

    Written by report_gen.downloads.track_download; read by the Configuration ->
    Report Downloads statistics page. Names are copied onto the row so history
    survives a preset being renamed or deleted.
    """

    KIND_EXCEL = "excel"
    KIND_PPT = "ppt"
    KIND_CHOICES = [(KIND_EXCEL, "Excel"), (KIND_PPT, "PPT")]

    user = models.ForeignKey(
        "authentication.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rg_report_downloads",
    )
    user_name = models.CharField(max_length=200, blank=True)
    kind = models.CharField(max_length=8, choices=KIND_CHOICES)
    # Stable id of the report: "report:R1", "ipreset:12", "ppreset:3", "ppt:<template>"...
    report_key = models.CharField(max_length=80, db_index=True)
    report_name = models.CharField(max_length=200)
    file_name = models.CharField(max_length=255, blank=True)
    filters_text = models.CharField(max_length=500, blank=True)
    filters = models.JSONField(default=dict, blank=True)
    # Global when the download happened (a shared preset or a built-in report);
    # Personal for private presets and unsaved Interactive / PPT views.
    is_global = models.BooleanField(default=False)

    class Meta:
        db_table = "rg_report_downloads"
        ordering = ["-id"]
        indexes = [
            models.Index(fields=["-created_date"], name="rg_dl_created_idx"),
            models.Index(fields=["kind", "-created_date"], name="rg_dl_kind_idx"),
            models.Index(fields=["user", "-created_date"], name="rg_dl_user_idx"),
            models.Index(
                fields=["is_global", "-created_date"], name="rg_dl_scope_idx"
            ),
        ]


class ActivitySource(models.TextChoices):
    CELL = "cell", "Cell"
    IMPORT = "import", "Import"
    UNDO = "undo", "Undo"
    TEMPLATE = "template", "Template"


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


class ReportColumnLayout(BaseModel):
    """Column layout (and saved view) for a report.

    A row with ``user`` set is that login's personal configuration. The single row
    with ``user`` NULL for a ``code`` is the global default that logins fall back to.
    """

    code = models.CharField(max_length=64)
    user = models.ForeignKey(
        "authentication.User",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="rg_login_column_layouts",
    )
    column_keys = models.JSONField(default=list)
    hidden_keys = models.JSONField(default=list, blank=True)
    # Saved Project View preferences (filters, sort, district); empty for other reports.
    filters = models.JSONField(default=dict, blank=True)
    updated_by = models.ForeignKey(
        "authentication.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rg_column_layouts",
    )

    class Meta:
        db_table = "rg_report_column_layouts"
        ordering = ["code"]
        constraints = [
            # One personal configuration per login per report.
            models.UniqueConstraint(
                fields=["user", "code"], name="rg_column_layout_user_code_uniq"
            ),
            # NULLs are distinct in the constraint above, so guard the global default.
            models.UniqueConstraint(
                fields=["code"],
                condition=models.Q(user__isnull=True),
                name="rg_column_layout_default_code_uniq",
            ),
        ]

    def __str__(self):
        return self.code


class SoftwareSetting(BaseModel):
    key = models.CharField(max_length=64, unique=True)
    value = models.JSONField(default=list)
    updated_by = models.ForeignKey(
        "authentication.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rg_software_settings",
    )

    class Meta:
        db_table = "rg_software_settings"
        ordering = ["key"]

    def __str__(self):
        return self.key

class UserDistrictAccess(models.Model):

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="district_access"
    )

    district = models.ForeignKey(
        District,
        on_delete=models.CASCADE,
        related_name="user_access"
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "user_district_access"
        unique_together = ("user", "district")

    def __str__(self):
        return f"{self.user} - {self.district}"