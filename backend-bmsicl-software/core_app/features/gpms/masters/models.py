from django.contrib import admin
from django.db import models

from core_app.features.gpms.utils.mixins import ActiveModel
from utility.models import BaseAdmin


class DistrictWork(ActiveModel):
    code = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=255)

    class Meta:
        db_table = "district_works"
        ordering = ["name"]

    def __str__(self):
        return self.name


class District(ActiveModel):
    name = models.CharField(max_length=255, unique=True)

    class Meta:
        db_table = "districts"
        ordering = ["name"]

    def __str__(self):
        return self.name


class AssemblySegment(ActiveModel):
    district = models.ForeignKey(
        "core_app.District",
        on_delete=models.PROTECT,
        related_name="assembly_segments",
    )
    name = models.CharField(max_length=255)

    class Meta:
        db_table = "assembly_segments"
        ordering = ["name"]
        unique_together = [("district", "name")]

    def __str__(self):
        return f"{self.name} ({self.district.name})"


class Block(ActiveModel):
    district = models.ForeignKey(
        "core_app.District",
        on_delete=models.PROTECT,
        related_name="blocks",
    )
    name = models.CharField(max_length=255)

    class Meta:
        db_table = "blocks"
        ordering = ["name"]
        unique_together = [("district", "name")]

    def __str__(self):
        return f"{self.name} ({self.district.name})"


class MainCategory(ActiveModel):
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        db_table = "main_categories"
        ordering = ["name"]
        verbose_name_plural = "main categories"

    def __str__(self):
        return self.name


class WorkName(ActiveModel):
    district_work = models.ForeignKey(
        "core_app.DistrictWork",
        on_delete=models.PROTECT,
        related_name="work_names",
    )
    name = models.CharField(max_length=500)

    class Meta:
        db_table = "work_names"
        ordering = ["name"]
        unique_together = [("district_work", "name")]

    def __str__(self):
        return self.name


class Contractor(ActiveModel):
    code = models.CharField(max_length=50, unique=True, null=True, blank=True)
    name = models.CharField(max_length=255)

    class Meta:
        db_table = "contractors"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Department(ActiveModel):
    name = models.CharField(max_length=255, unique=True)
    district = models.ForeignKey(
        "core_app.District",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="departments",
    )

    class Meta:
        db_table = "departments"
        ordering = ["name"]

    def __str__(self):
        return self.name


@admin.register(DistrictWork)
class DistrictWorkAdmin(BaseAdmin):
    list_filter = ["is_active"]


@admin.register(District)
class DistrictAdmin(BaseAdmin):
    list_filter = ["is_active"]


@admin.register(AssemblySegment)
class AssemblySegmentAdmin(BaseAdmin):
    list_filter = ["is_active", "district"]


@admin.register(Block)
class BlockAdmin(BaseAdmin):
    list_filter = ["is_active", "district"]


@admin.register(MainCategory)
class MainCategoryAdmin(BaseAdmin):
    list_filter = ["is_active"]


@admin.register(WorkName)
class WorkNameAdmin(BaseAdmin):
    list_filter = ["is_active", "district_work"]


@admin.register(Contractor)
class ContractorAdmin(BaseAdmin):
    list_filter = ["is_active"]


@admin.register(Department)
class DepartmentAdmin(BaseAdmin):
    list_filter = ["is_active", "district"]
