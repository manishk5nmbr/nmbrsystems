from django.conf import settings
from django.db import models
from django.db.models import Q

from utility.file_storage import (agency_order_upload, bills_upload,
                                  import_upload, physical_progress_upload,
                                  run_upload, tender_upload)
from utility.models import BaseModel

from .audit import RecordAudit, RecordAuditAction
from .schema_models import (AdministrativeApproval, AdministrativeRevision,
                            BoqDetail, EventImage, ExtensionOfTime,
                            FinancialProgress,
                            FinancialProjection, PhysicalProgress,
                            PhysicalProgressPhoto, PreliminaryProjectDetail,
                            ProjectAgreement, ProjectBill, ProjectBillPayment,
                            ProjectConsultant, ProjectDpr, ProjectEvent, ProjectKeyFact,
                            ProjectIssue, ProjectMilestone, SupplementaryDetail,
                            TechnicalApproval, TechnicalRevision,
                            TechnicalSanction, TenderDetail)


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
    loa_issued_file = models.FileField(upload_to=tender_upload, blank=True)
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


# Identity / geo / name columns on rg_projects, plus status. Copied into
# rg_project_master; rg_projects itself is left unchanged.
PROJECT_MASTER_COPY_ATTRS = (
    "natural_key",
    "natural_key_collision_seq",
    "facility_type_id",
    "scheme_id",
    "district_id",
    "constituency_id",
    "subdivision_id",
    "block_id",
    "panchayat_id",
    "ward_no",
    "location_text",
    "gps_location",
    "latitude",
    "longitude",
    "project_group_name",
    "project_name",
    "description",
    "project_letter_num",
    "major_project_class",
    "status",
    "count_in_rollups",
    "created_date",
    "updated_date",
)


def _copy_attrs_for_master(project_model, master_model):
    """Use only columns present on both historical models.

    0031 RunPython imports this helper against a ProjectMaster that does not
    yet have fields added later (count_in_rollups in 0034).
    """
    project_names = {field.attname for field in project_model._meta.fields}
    master_names = {field.attname for field in master_model._meta.fields}
    return [
        name
        for name in PROJECT_MASTER_COPY_ATTRS
        if name in project_names and name in master_names
    ]


def copy_projects_into_project_master(project_model, master_model):
    existing = set(master_model.objects.values_list("pk", flat=True))
    copy_attrs = _copy_attrs_for_master(project_model, master_model)
    batch = []
    for project in project_model.objects.all().iterator(chunk_size=500):
        if project.pk in existing:
            continue
        values = {name: getattr(project, name) for name in copy_attrs}
        batch.append(master_model(project_id=project.pk, **values))
        if len(batch) >= 500:
            master_model.objects.bulk_create(batch)
            batch.clear()
    if batch:
        master_model.objects.bulk_create(batch)


class ProjectMaster(BaseModel):
    """Snapshot of rg_projects identity columns (id … major_project_class) plus status."""

    project = models.OneToOneField(
        Project,
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="master",
        db_column="id",
    )
    natural_key = models.CharField(max_length=512, db_index=True)
    natural_key_collision_seq = models.PositiveIntegerField(default=0)
    facility_type = models.ForeignKey(
        FacilityType,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    scheme = models.ForeignKey(
        Scheme,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    district = models.ForeignKey(
        District,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    constituency = models.ForeignKey(
        Constituency,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    subdivision = models.ForeignKey(
        Subdivision,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    block = models.ForeignKey(
        Block, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    panchayat = models.ForeignKey(
        Panchayat,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    ward_no = models.TextField(blank=True)
    location_text = models.CharField(max_length=500, blank=True)
    gps_location = models.CharField(max_length=255, blank=True)
    latitude = models.CharField(max_length=40, blank=True)
    longitude = models.CharField(max_length=40, blank=True)
    project_group_name = models.CharField(max_length=255, blank=True)
    project_name = models.CharField(max_length=500)
    description = models.TextField(blank=True)
    project_letter_num = models.CharField(max_length=80, null=True, blank=True)
    project_letter_date = models.DateField(null=True, blank=True)
    major_project_class = models.CharField(max_length=32, blank=True)
    status = models.CharField(max_length=32, choices=ProjectStatus.choices, blank=True)
    count_in_rollups = models.BooleanField(default=True)

    class Meta:
        db_table = "rg_project_master"
        unique_together = [("natural_key", "natural_key_collision_seq")]
        ordering = ["district__name_en", "pk"]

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
        constraints = [
            models.CheckConstraint(
                condition=Q(physical_pct__isnull=True)
                | Q(physical_pct__gte=0, physical_pct__lte=100),
                name="rg_snapshots_physical_pct_0_100",
            ),
            models.CheckConstraint(
                condition=Q(financial_pct__isnull=True)
                | Q(financial_pct__gte=0, financial_pct__lte=100),
                name="rg_snapshots_financial_pct_0_100",
            ),
        ]


PROGRESSION_PHOTO_LIMIT = 6
PROGRESSION_FILE_LIMIT = 6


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
        constraints = [
            models.CheckConstraint(
                condition=Q(physical_pct__isnull=True)
                | Q(physical_pct__gte=0, physical_pct__lte=100),
                name="rg_progressions_physical_pct_0_100",
            ),
            models.CheckConstraint(
                condition=Q(financial_pct__isnull=True)
                | Q(financial_pct__gte=0, financial_pct__lte=100),
                name="rg_progressions_financial_pct_0_100",
            ),
            models.CheckConstraint(
                condition=Q(amount_spent_rupees__isnull=True)
                | Q(amount_spent_rupees__gte=0),
                name="rg_progressions_spent_nonnegative",
            ),
        ]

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
    bill_proof = models.FileField(upload_to=bills_upload, blank=True)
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
    image = models.ImageField(upload_to=physical_progress_upload)
    caption = models.CharField(max_length=255, blank=True)
    original_name = models.CharField(max_length=255, blank=True)
    latitude = models.DecimalField(
        max_digits=10, decimal_places=7, null=True, blank=True
    )
    longitude = models.DecimalField(
        max_digits=10, decimal_places=7, null=True, blank=True
    )
    address = models.CharField(max_length=500, blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "rg_progression_photos"
        ordering = ["sort_order", "id"]


class ProgressionFile(BaseModel):
    progression = models.ForeignKey(
        ProjectProgression, on_delete=models.CASCADE, related_name="files"
    )
    file = models.FileField(upload_to=physical_progress_upload)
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


class ReportColumnLayout(BaseModel):
    code = models.CharField(max_length=64, unique=True)
    column_keys = models.JSONField(default=list)
    hidden_keys = models.JSONField(default=list, blank=True)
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
