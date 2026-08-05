from django.contrib import admin
from django.db import models

from BMSICL.constants import WorkflowDocumentStatus
from core_app.features.gpms.utils.mixins import SubmittableModel, UserAuditModel
from utility.models import BaseAdmin, BaseModel


class Estimation(SubmittableModel):
    project = models.OneToOneField(
        "core_app.Project",
        on_delete=models.CASCADE,
        related_name="estimation",
    )
    boq_file_s3_key = models.CharField(max_length=500, null=True, blank=True)
    total_boq_value = models.DecimalField(max_digits=18, decimal_places=2)
    supporting_document_s3_key = models.CharField(
        max_length=500, null=True, blank=True
    )

    class Meta:
        db_table = "estimations"

    def __str__(self):
        return f"Estimation for {self.project.project_code}"


class EstimationItem(BaseModel):
    estimation = models.ForeignKey(
        "core_app.Estimation",
        on_delete=models.CASCADE,
        related_name="items",
    )
    serial_number = models.IntegerField()
    item_type = models.CharField(max_length=100, null=True, blank=True)
    sor_code = models.CharField(max_length=100, null=True, blank=True)
    description = models.TextField()
    quantity = models.DecimalField(max_digits=18, decimal_places=4)
    rate = models.DecimalField(max_digits=18, decimal_places=4)
    uom = models.CharField(max_length=50)
    amount = models.DecimalField(max_digits=18, decimal_places=2)

    class Meta:
        db_table = "estimation_items"
        ordering = ["serial_number"]

    def __str__(self):
        return f"{self.estimation.project.project_code} - Item {self.serial_number}"


class AdministrativeApproval(SubmittableModel):
    project = models.ForeignKey(
        "core_app.Project",
        on_delete=models.CASCADE,
        related_name="administrative_approvals",
    )
    approval_number = models.CharField(max_length=100)
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    approval_date = models.DateField()
    document_s3_key = models.CharField(max_length=500, null=True, blank=True)

    class Meta:
        db_table = "administrative_approvals"
        ordering = ["-approval_date"]

    def __str__(self):
        return f"{self.project.project_code} - {self.approval_number}"


class DPRDetail(SubmittableModel):
    project = models.ForeignKey(
        "core_app.Project",
        on_delete=models.CASCADE,
        related_name="dpr_details",
    )
    dpr_amount = models.DecimalField(max_digits=18, decimal_places=2)
    dpr_date = models.DateField()
    document_s3_key = models.CharField(max_length=500, null=True, blank=True)

    class Meta:
        db_table = "dpr_details"
        ordering = ["-dpr_date"]

    def __str__(self):
        return f"DPR for {self.project.project_code}"


class NITDetail(UserAuditModel):
    project = models.ForeignKey(
        "core_app.Project",
        on_delete=models.CASCADE,
        related_name="nit_details",
    )
    nit_number = models.CharField(max_length=100)
    boq_amount = models.DecimalField(max_digits=18, decimal_places=2)
    nit_date = models.DateField()
    document_s3_key = models.CharField(max_length=500, null=True, blank=True)
    status = models.CharField(
        max_length=30,
        choices=WorkflowDocumentStatus.STAGE_CHOICES,
        default=WorkflowDocumentStatus.DRAFT,
    )

    class Meta:
        db_table = "nit_details"
        ordering = ["-nit_date"]

    def __str__(self):
        return f"{self.project.project_code} - {self.nit_number}"


class LOADetail(SubmittableModel):
    project = models.ForeignKey(
        "core_app.Project",
        on_delete=models.CASCADE,
        related_name="loa_details",
    )
    contractor = models.ForeignKey(
        "core_app.Contractor",
        on_delete=models.PROTECT,
        related_name="loa_details",
    )
    loa_date = models.DateField()
    document_s3_key = models.CharField(max_length=500, null=True, blank=True)

    class Meta:
        db_table = "loa_details"
        ordering = ["-loa_date"]

    def __str__(self):
        return f"LOA for {self.project.project_code}"


class AgreementDetail(SubmittableModel):
    project = models.ForeignKey(
        "core_app.Project",
        on_delete=models.CASCADE,
        related_name="agreement_details",
    )
    agreement_amount = models.DecimalField(max_digits=18, decimal_places=2)
    agreement_date = models.DateField()
    document_s3_key = models.CharField(max_length=500, null=True, blank=True)

    class Meta:
        db_table = "agreement_details"
        ordering = ["-agreement_date"]

    def __str__(self):
        return f"Agreement for {self.project.project_code}"


class TechnicalSanction(SubmittableModel):
    project = models.ForeignKey(
        "core_app.Project",
        on_delete=models.CASCADE,
        related_name="technical_sanctions",
    )
    ts_amount = models.DecimalField(max_digits=18, decimal_places=2)
    ts_date = models.DateField()
    document_s3_key = models.CharField(max_length=500, null=True, blank=True)

    class Meta:
        db_table = "technical_sanctions"
        ordering = ["-ts_date"]

    def __str__(self):
        return f"TS for {self.project.project_code}"


class WorkOrder(SubmittableModel):
    project = models.ForeignKey(
        "core_app.Project",
        on_delete=models.CASCADE,
        related_name="work_orders",
    )
    work_order_number = models.CharField(max_length=100)
    work_order_date = models.DateField()
    is_land_available = models.BooleanField()
    document_s3_key = models.CharField(max_length=500, null=True, blank=True)

    class Meta:
        db_table = "work_orders"
        ordering = ["-work_order_date"]

    def __str__(self):
        return f"{self.project.project_code} - {self.work_order_number}"


@admin.register(Estimation)
class EstimationAdmin(BaseAdmin):
    list_filter = ["status", "project"]


@admin.register(EstimationItem)
class EstimationItemAdmin(BaseAdmin):
    list_filter = ["estimation"]


@admin.register(AdministrativeApproval)
class AdministrativeApprovalAdmin(BaseAdmin):
    list_filter = ["status", "project"]


@admin.register(DPRDetail)
class DPRDetailAdmin(BaseAdmin):
    list_filter = ["status", "project"]


@admin.register(NITDetail)
class NITDetailAdmin(BaseAdmin):
    list_filter = ["status", "project"]


@admin.register(LOADetail)
class LOADetailAdmin(BaseAdmin):
    list_filter = ["status", "project", "contractor"]


@admin.register(AgreementDetail)
class AgreementDetailAdmin(BaseAdmin):
    list_filter = ["status", "project"]


@admin.register(TechnicalSanction)
class TechnicalSanctionAdmin(BaseAdmin):
    list_filter = ["status", "project"]


@admin.register(WorkOrder)
class WorkOrderAdmin(BaseAdmin):
    list_filter = ["status", "project", "is_land_available"]
