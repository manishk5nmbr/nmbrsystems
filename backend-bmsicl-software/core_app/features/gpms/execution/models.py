from django.contrib import admin
from django.db import models

from BMSICL.constants import MilestoneStatus
from core_app.features.gpms.utils.mixins import SubmittableModel, UserAuditModel
from utility.models import BaseAdmin, BaseModel


class WorkStartDetail(UserAuditModel):
    project = models.OneToOneField(
        "core_app.Project",
        on_delete=models.CASCADE,
        related_name="work_start_detail",
    )
    agreement_amount = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    date_of_start = models.DateField()
    duration = models.IntegerField(null=True, blank=True)
    date_of_completion = models.DateField()
    dlp_start_date = models.DateField(null=True, blank=True)
    dlp_period_months = models.IntegerField(null=True, blank=True)
    dlp_end_date = models.DateField(null=True, blank=True)
    procurement_file_s3_key = models.CharField(max_length=500, null=True, blank=True)
    note_title = models.TextField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "work_start_details"

    def __str__(self):
        return f"Work Start - {self.project.project_code}"


class BOQItem(BaseModel):
    project = models.ForeignKey(
        "core_app.Project",
        on_delete=models.CASCADE,
        related_name="boq_items",
    )
    boq_item_number = models.CharField(max_length=50)
    description = models.TextField(null=True, blank=True)
    uom = models.CharField(max_length=50)
    rate = models.DecimalField(max_digits=18, decimal_places=4)
    approved_quantity = models.DecimalField(max_digits=18, decimal_places=4)
    approved_amount = models.DecimalField(max_digits=18, decimal_places=2)
    estimation_item = models.ForeignKey(
        "core_app.EstimationItem",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="boq_items",
    )

    class Meta:
        db_table = "boq_items"
        unique_together = [("project", "boq_item_number")]
        ordering = ["boq_item_number"]

    def __str__(self):
        return f"{self.project.project_code} - {self.boq_item_number}"


class ProgressUpdate(SubmittableModel):
    project = models.ForeignKey(
        "core_app.Project",
        on_delete=models.CASCADE,
        related_name="progress_updates",
    )
    boq_item = models.ForeignKey(
        "core_app.BOQItem",
        on_delete=models.PROTECT,
        related_name="progress_updates",
    )
    previous_physical_progress_percent = models.DecimalField(
        max_digits=5, decimal_places=2
    )
    entered_progress_percent = models.DecimalField(max_digits=5, decimal_places=2)
    current_executed_quantity = models.DecimalField(max_digits=18, decimal_places=4)
    generated_amount = models.DecimalField(max_digits=18, decimal_places=2)

    class Meta:
        db_table = "progress_updates"
        ordering = ["-created_date"]

    def __str__(self):
        return f"{self.project.project_code} - {self.boq_item.boq_item_number}"


class ProgressImage(BaseModel):
    progress_update = models.ForeignKey(
        "core_app.ProgressUpdate",
        on_delete=models.CASCADE,
        related_name="images",
    )
    s3_key = models.CharField(max_length=500)
    file_name = models.CharField(max_length=255, null=True, blank=True)
    file_size_bytes = models.BigIntegerField(null=True, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "progress_images"
        ordering = ["uploaded_at"]

    def __str__(self):
        return f"Progress image for update {self.progress_update_id}"


class ProjectMilestone(BaseModel):
    project = models.ForeignKey(
        "core_app.Project",
        on_delete=models.CASCADE,
        related_name="milestones",
    )
    title = models.CharField(max_length=255)
    description = models.TextField(null=True, blank=True)
    target_date = models.DateField(null=True, blank=True)
    completed_date = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=30,
        choices=MilestoneStatus.CHOICES,
        default=MilestoneStatus.PENDING,
    )

    class Meta:
        db_table = "project_milestones"
        ordering = ["target_date", "title"]

    def __str__(self):
        return f"{self.project.project_code} - {self.title}"


@admin.register(WorkStartDetail)
class WorkStartDetailAdmin(BaseAdmin):
    list_filter = ["project"]


@admin.register(BOQItem)
class BOQItemAdmin(BaseAdmin):
    list_filter = ["project"]
    search_fields = ["boq_item_number", "description"]


@admin.register(ProgressUpdate)
class ProgressUpdateAdmin(BaseAdmin):
    list_filter = ["status", "project"]


@admin.register(ProgressImage)
class ProgressImageAdmin(BaseAdmin):
    list_display = ["id", "progress_update", "file_name", "uploaded_at"]
    search_fields = ["file_name", "s3_key"]


@admin.register(ProjectMilestone)
class ProjectMilestoneAdmin(BaseAdmin):
    list_filter = ["status", "project"]
