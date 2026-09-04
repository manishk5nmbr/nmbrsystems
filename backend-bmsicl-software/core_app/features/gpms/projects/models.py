from django.conf import settings
from django.contrib import admin
from django.db import models

from BMSICL.constants import DocumentType, ProjectStatus
from core_app.features.gpms.utils.mixins import UserAuditModel
from utility.models import BaseAdmin, BaseModel
from authentication.models import User


class Project(UserAuditModel):
    project_code = models.CharField(max_length=50, unique=True)
    district_work = models.ForeignKey(
        "core_app.DistrictWork",
        on_delete=models.PROTECT,
        related_name="projects",
    )
    work_name = models.ForeignKey(
        "core_app.WorkName",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="projects",
    )
    project_name = models.CharField(max_length=500)
    main_category = models.ForeignKey(
        "core_app.MainCategory",
        on_delete=models.PROTECT,
        related_name="projects",
    )
    ta_amount = models.DecimalField(max_digits=18, decimal_places=2)
    boq_amount = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    locality = models.CharField(max_length=255, null=True, blank=True)
    district = models.ForeignKey(
        "core_app.District",
        on_delete=models.PROTECT,
        related_name="projects",
    )
    assembly_segment = models.ForeignKey(
        "core_app.AssemblySegment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="projects",
    )
    block = models.ForeignKey(
        "core_app.Block",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="projects",
    )
    village_panchayat = models.TextField(null=True, blank=True)
    gps_address = models.TextField(null=True, blank=True)
    latitude = models.DecimalField(
        max_digits=10, decimal_places=7, null=True, blank=True
    )
    longitude = models.DecimalField(
        max_digits=10, decimal_places=7, null=True, blank=True
    )
    department = models.ForeignKey(
        "core_app.Department",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="projects",
    )
    users = models.ManyToManyField(
        User,
        related_name="projects",
        blank=True
    )
    current_status = models.CharField(
        max_length=50,
        choices=ProjectStatus.CHOICES,
        default=ProjectStatus.REGISTERED,
    )
    physical_progress_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=0
    )
    financial_progress_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=0
    )
    main_document_s3_key = models.CharField(max_length=500, null=True, blank=True)

    class Meta:
        db_table = "projects"
        ordering = ["-created_date"]

    def __str__(self):
        return f"{self.project_code} - {self.project_name}"

class ProjectImage(BaseModel):
    project = models.ForeignKey(
        "core_app.Project",
        on_delete=models.CASCADE,
        related_name="images",
    )
    s3_key = models.CharField(max_length=500)
    file_name = models.CharField(max_length=255, null=True, blank=True)
    file_size_bytes = models.BigIntegerField(null=True, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "project_images"
        ordering = ["uploaded_at"]

    def __str__(self):
        return f"{self.project.project_code} - {self.file_name or self.s3_key}"


class ProjectDocument(BaseModel):
    project = models.ForeignKey(
        "core_app.Project",
        on_delete=models.CASCADE,
        related_name="documents",
    )
    document_type = models.CharField(
        max_length=50,
        choices=DocumentType.CHOICES,
        default=DocumentType.OTHER,
    )
    title = models.CharField(max_length=255, null=True, blank=True)
    s3_key = models.CharField(max_length=500)
    file_name = models.CharField(max_length=255, null=True, blank=True)
    file_size_bytes = models.BigIntegerField(null=True, blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="uploaded_project_documents",
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "project_documents"
        ordering = ["-uploaded_at"]

    def __str__(self):
        return f"{self.project.project_code} - {self.title or self.document_type}"


class ProjectImageInline(admin.TabularInline):
    model = ProjectImage
    extra = 0


@admin.register(ProjectImage)
class ProjectImageAdmin(BaseAdmin):
    list_display = ["id", "project", "file_name", "uploaded_at"]
    list_filter = ["project"]
    search_fields = ["file_name", "s3_key"]


@admin.register(ProjectDocument)
class ProjectDocumentAdmin(BaseAdmin):
    list_display = ["id", "project", "document_type", "title", "uploaded_at"]
    list_filter = ["document_type"]
    search_fields = ["title", "file_name", "s3_key"]


@admin.register(Project)
class ProjectAdmin(BaseAdmin):
    list_display = [
        "project_code",
        "project_name",
        "district_work",
        "district",
        "ta_amount",
        "boq_amount",
        "current_status",
        "created_date",
        "updated_date",
    ]
    list_filter = ["current_status", "district", "district_work", "main_category"]
    search_fields = ["project_code", "project_name", "locality"]
    inlines = [ProjectImageInline]
