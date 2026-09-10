from django.contrib import admin

from utility.models import TimestampAdmin

from .models import (ActivityEvent, Agency, Block, Constituency, Contract,
                     District, FacilityType, FinancialForecast,
                     FinancialReport, ImportBatch, ImportIssue,
                     InteractivePreset, ProgressionFile, ProgressionPhoto,
                     ProgressSnapshot, Project, ProjectProgression, ReportRun,
                     Scheme)


@admin.register(District)
class DistrictAdmin(TimestampAdmin):
    list_display = ["name_en", "division", "region"]
    search_fields = ["name_en"]
    list_filter = ["region", "division"]


@admin.register(Constituency)
class ConstituencyAdmin(TimestampAdmin):
    list_display = ["name_en", "district"]
    search_fields = ["name_en"]
    list_filter = ["district"]


@admin.register(Block)
class BlockAdmin(TimestampAdmin):
    list_display = ["name_en", "district"]
    search_fields = ["name_en"]
    list_filter = ["district"]


@admin.register(Scheme)
class SchemeAdmin(TimestampAdmin):
    list_display = ["code", "name_en", "funder", "report_code"]
    search_fields = ["code", "name_en"]


@admin.register(FacilityType)
class FacilityTypeAdmin(TimestampAdmin):
    list_display = ["code", "name_en", "major_project_class"]
    search_fields = ["code", "name_en"]


@admin.register(Agency)
class AgencyAdmin(TimestampAdmin):
    list_display = ["name", "is_jv", "is_blacklisted"]
    search_fields = ["name"]


@admin.register(Project)
class ProjectAdmin(TimestampAdmin):
    list_display = ["id", "project_name", "district", "status", "source_sheet"]
    search_fields = ["project_name", "natural_key", "location_text"]
    list_filter = ["status", "district", "scheme"]


@admin.register(Contract)
class ContractAdmin(TimestampAdmin):
    list_display = ["id", "project", "agency", "is_active"]
    list_filter = ["is_active"]
    search_fields = ["project__project_name", "agency__name"]


@admin.register(ProgressSnapshot)
class ProgressSnapshotAdmin(TimestampAdmin):
    list_display = ["id", "project", "as_on_date", "status"]
    list_filter = ["as_on_date", "status"]
    search_fields = ["project__project_name"]


class ProgressionPhotoInline(admin.TabularInline):
    model = ProgressionPhoto
    extra = 0


class ProgressionFileInline(admin.TabularInline):
    model = ProgressionFile
    extra = 0


@admin.register(ProjectProgression)
class ProjectProgressionAdmin(TimestampAdmin):
    list_display = [
        "id",
        "project",
        "report_date",
        "physical_pct",
        "financial_pct",
        "status",
    ]
    list_filter = ["report_date", "status"]
    search_fields = ["project__project_name", "comments", "status_text"]
    inlines = [ProgressionPhotoInline, ProgressionFileInline]


@admin.register(FinancialReport)
class FinancialReportAdmin(TimestampAdmin):
    list_display = [
        "id",
        "project",
        "project_group_name",
        "bill_submitted_date",
        "bill_date",
        "bill_amount_hq_raw",
    ]
    list_filter = ["bill_submitted_date"]
    search_fields = ["project__project_name", "project_group_name", "remarks"]


@admin.register(FinancialForecast)
class FinancialForecastAdmin(TimestampAdmin):
    list_display = [
        "id",
        "project",
        "fund_required_month",
        "expenditure_as_of_month",
        "fund_requirement_raw",
    ]
    list_filter = ["fund_required_month"]
    search_fields = ["project__project_name", "remarks"]


@admin.register(ImportBatch)
class ImportBatchAdmin(TimestampAdmin):
    list_display = ["id", "source_filename", "as_on_date", "status", "row_count"]
    list_filter = ["status", "as_on_date"]
    search_fields = ["source_filename"]


@admin.register(ImportIssue)
class ImportIssueAdmin(TimestampAdmin):
    list_display = ["id", "batch", "source_sheet", "column_name", "severity"]
    list_filter = ["severity", "issue_type"]
    search_fields = ["column_name", "raw_value"]


@admin.register(ReportRun)
class ReportRunAdmin(TimestampAdmin):
    list_display = ["id", "code", "as_on_date", "row_count"]
    list_filter = ["code", "as_on_date"]


@admin.register(InteractivePreset)
class InteractivePresetAdmin(TimestampAdmin):
    list_display = ["id", "title", "sheet_by", "created_by"]
    search_fields = ["title", "description"]
    list_filter = ["sheet_by"]


@admin.register(ActivityEvent)
class ActivityEventAdmin(TimestampAdmin):
    list_display = ["id", "source", "entity_type", "field", "actor"]
    list_filter = ["source", "entity_type"]
    search_fields = ["entity_label", "field"]
