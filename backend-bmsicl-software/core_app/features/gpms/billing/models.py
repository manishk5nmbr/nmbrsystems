from django.contrib import admin
from django.db import models

from BMSICL.constants import BillType
from core_app.features.gpms.utils.mixins import SubmittableModel
from utility.models import BaseAdmin, BaseModel


class Bill(SubmittableModel):
    project = models.ForeignKey(
        "core_app.Project",
        on_delete=models.CASCADE,
        related_name="bills",
    )
    bill_number = models.CharField(max_length=50, unique=True)
    bill_type = models.CharField(max_length=20, choices=BillType.CHOICES)
    ra_bill_no = models.IntegerField(null=True, blank=True)
    submitted_date = models.DateField(null=True, blank=True)
    amount_to_finance_date = models.DateField(null=True, blank=True)
    payment_date = models.DateField(null=True, blank=True)
    gross_value = models.DecimalField(max_digits=18, decimal_places=2)
    cheque_value = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    paid_amount = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    sum_of_additions = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    sum_of_deductions = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    net_payable_amount = models.DecimalField(max_digits=18, decimal_places=2)
    forwarded_to_finance_date = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "bills"
        ordering = ["-created_date"]

    def __str__(self):
        return self.bill_number


class BillAddition(BaseModel):
    bill = models.ForeignKey(
        "core_app.Bill",
        on_delete=models.CASCADE,
        related_name="additions",
    )
    description = models.CharField(max_length=255, null=True, blank=True)
    amount = models.DecimalField(max_digits=18, decimal_places=2)

    class Meta:
        db_table = "bill_additions"
        ordering = ["created_date"]

    def __str__(self):
        return f"{self.bill.bill_number} + {self.amount}"


class BillDeduction(BaseModel):
    bill = models.ForeignKey(
        "core_app.Bill",
        on_delete=models.CASCADE,
        related_name="deductions",
    )
    description = models.CharField(max_length=255, null=True, blank=True)
    amount = models.DecimalField(max_digits=18, decimal_places=2)

    class Meta:
        db_table = "bill_deductions"
        ordering = ["created_date"]

    def __str__(self):
        return f"{self.bill.bill_number} - {self.amount}"


class BillProgressUpdate(BaseModel):
    bill = models.ForeignKey(
        "core_app.Bill",
        on_delete=models.CASCADE,
        related_name="linked_progress_updates",
    )
    progress_update = models.ForeignKey(
        "core_app.ProgressUpdate",
        on_delete=models.CASCADE,
        related_name="linked_bills",
    )

    class Meta:
        db_table = "bill_progress_updates"
        unique_together = [("bill", "progress_update")]

    def __str__(self):
        return f"{self.bill.bill_number} ↔ progress {self.progress_update_id}"


@admin.register(Bill)
class BillAdmin(BaseAdmin):
    list_filter = ["status", "bill_type", "project"]
    search_fields = ["bill_number"]


@admin.register(BillAddition)
class BillAdditionAdmin(BaseAdmin):
    list_display = ["id", "bill", "description", "amount"]
    list_filter = ["bill"]


@admin.register(BillDeduction)
class BillDeductionAdmin(BaseAdmin):
    list_display = ["id", "bill", "description", "amount"]
    list_filter = ["bill"]


@admin.register(BillProgressUpdate)
class BillProgressUpdateAdmin(BaseAdmin):
    list_display = ["id", "bill", "progress_update"]
    list_filter = ["bill"]
