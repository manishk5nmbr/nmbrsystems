from django.contrib import admin
from django.db import models

from core_app.features.gpms.utils.mixins import UserAuditModel
from utility.models import BaseAdmin


class FieldReport(UserAuditModel):
    project = models.ForeignKey(
        "core_app.Project",
        on_delete=models.CASCADE,
        related_name="field_reports",
    )
    reference_number = models.CharField(max_length=50, unique=True)
    status = models.CharField(max_length=50)
    physical_status = models.CharField(max_length=100, null=True, blank=True)
    description = models.TextField(null=True, blank=True)
    document_s3_key = models.CharField(max_length=500, null=True, blank=True)
    reported_at = models.DateTimeField()

    class Meta:
        db_table = "field_reports"
        ordering = ["-reported_at"]

    def __str__(self):
        return self.reference_number


class HindranceRegister(UserAuditModel):
    project = models.ForeignKey(
        "core_app.Project",
        on_delete=models.CASCADE,
        related_name="hindrance_registers",
    )
    reference_number = models.CharField(max_length=50, unique=True)
    nature_of_hindrance = models.CharField(max_length=255)
    date_of_occurrence = models.DateField()
    date_of_clearance = models.DateField(null=True, blank=True)
    days_applied_by_agency = models.IntegerField(null=True, blank=True)
    days_recommended_by_engineer = models.IntegerField(null=True, blank=True)
    overlapping_period = models.CharField(max_length=100, null=True, blank=True)
    remarks = models.TextField(null=True, blank=True)

    class Meta:
        db_table = "hindrance_registers"
        ordering = ["-date_of_occurrence"]

    def __str__(self):
        return self.reference_number


@admin.register(FieldReport)
class FieldReportAdmin(BaseAdmin):
    list_filter = ["status", "project"]
    search_fields = ["reference_number"]


@admin.register(HindranceRegister)
class HindranceRegisterAdmin(BaseAdmin):
    list_filter = ["project"]
    search_fields = ["reference_number", "nature_of_hindrance"]
