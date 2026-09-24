from django.contrib import admin, messages

from utility.models import TimestampAdmin

from .audit import RecordAudit, restore_audit
from .models import (ActivityEvent, AdministrativeApproval,
                     AdministrativeRevision, Agency, AgencyStatusEvent,
                     AgencyType, Block, BoqDetail, Constituency,
                     ConsultantMaster, ConsultantType, Contract, Country,
                     District, EventImage, EventType, ExtensionOfTime,
                     FactType, FacilityType,
                     FinancialForecast, IssueCategory,
                     FinancialProgress, FinancialProjection, FinancialReport,
                     ImportBatch,
                     ImportIssue, InteractivePreset, Panchayat,
                     PresentationPreset,
                     PhysicalProgress, PhysicalProgressPhoto,
                     PreliminaryProjectDetail, ProgressionFile,
                     ProgressionPhoto, ProgressSnapshot, Project, ProjectBill,
                     ProjectAgreement, ProjectBillPayment, ProjectConsultant, ProjectDpr,
                     ProjectEvent, ProjectKeyFact, ProjectMaster,
                     ProjectIssue, ProjectMilestone, ProjectProgression,
                     ReportColumnLayout, ReportRun, Scheme, SoftwareSetting,
                     Subdivision, SupplementaryDetail, TechnicalApproval,
                     TechnicalRevision, TechnicalSanction, TenderDetail,
                     UnitMaster)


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


@admin.register(Subdivision)
class SubdivisionAdmin(TimestampAdmin):
    list_display = ["name_en", "district"]
    search_fields = ["name_en"]
    list_filter = ["district"]


@admin.register(Panchayat)
class PanchayatAdmin(TimestampAdmin):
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


@admin.register(Country)
class CountryAdmin(TimestampAdmin):
    list_display = ["code", "name", "is_active"]
    search_fields = ["code", "name"]
    list_filter = ["is_active"]


class AgencyStatusEventInline(admin.TabularInline):
    model = AgencyStatusEvent
    extra = 0
    readonly_fields = [
        "from_status",
        "to_status",
        "effected_from",
        "effected_to",
        "order_no",
        "order_date",
        "order_file",
        "remarks",
        "changed_by",
        "created_date",
    ]
    can_delete = False


@admin.register(AgencyType)
class AgencyTypeAdmin(TimestampAdmin):
    list_display = ["name", "code", "sort_order", "is_active"]
    search_fields = ["name", "code"]
    list_filter = ["is_active"]


@admin.register(Agency)
class AgencyAdmin(TimestampAdmin):
    list_display = [
        "name",
        "company_type",
        "current_status",
        "city",
        "country",
        "is_jv",
    ]
    search_fields = ["name", "registration_number", "email_id", "pan_no", "gst_no"]
    list_filter = ["company_type", "current_status", "country", "is_jv"]
    inlines = [AgencyStatusEventInline]


@admin.register(ConsultantType)
class ConsultantTypeAdmin(TimestampAdmin):
    list_display = ["name", "is_active"]
    search_fields = ["name"]


@admin.register(EventType)
class EventTypeAdmin(TimestampAdmin):
    list_display = ["id", "name", "is_active", "created_date", "updated_date"]
    list_filter = ["is_active"]
    search_fields = ["name"]


@admin.register(FactType)
class FactTypeAdmin(TimestampAdmin):
    list_display = ["id", "name", "is_active", "created_date", "updated_date"]
    list_filter = ["is_active"]
    search_fields = ["name"]


@admin.register(UnitMaster)
class UnitMasterAdmin(TimestampAdmin):
    list_display = ["id", "name", "is_active", "created_date", "updated_date"]
    list_filter = ["is_active"]
    search_fields = ["name"]


@admin.register(IssueCategory)
class IssueCategoryAdmin(TimestampAdmin):
    list_display = ["id", "name", "is_active", "created_date", "updated_date"]
    list_filter = ["is_active"]
    search_fields = ["name"]


@admin.register(ConsultantMaster)
class ConsultantMasterAdmin(TimestampAdmin):
    list_display = ["name", "consultant_type", "city", "country", "is_active"]
    search_fields = ["name", "pan_no", "gst_no", "cin_no"]
    list_filter = ["consultant_type", "is_active", "country"]


@admin.register(AgencyStatusEvent)
class AgencyStatusEventAdmin(TimestampAdmin):
    list_display = [
        "id",
        "agency",
        "from_status",
        "to_status",
        "changed_by",
        "order_no",
    ]
    list_filter = ["to_status", "from_status"]
    search_fields = ["agency__name", "order_no", "remarks"]


@admin.register(Project)
class ProjectAdmin(TimestampAdmin):
    list_display = ["id", "project_name", "district", "status", "source_sheet"]
    search_fields = ["project_name", "natural_key", "location_text"]
    list_filter = ["status", "district", "scheme"]


@admin.register(ProjectMaster)
class ProjectMasterAdmin(TimestampAdmin):
    list_display = [
        "pk",
        "project_name",
        "district",
        "project_letter_num",
        "project_letter_date",
        "major_project_class",
        "status",
    ]
    search_fields = [
        "project_name",
        "natural_key",
        "location_text",
        "project_letter_num",
    ]
    list_filter = ["status", "district", "scheme", "major_project_class"]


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


@admin.register(ReportColumnLayout)
class ReportColumnLayoutAdmin(TimestampAdmin):
    list_display = ["code", "updated_by", "updated_date"]
    search_fields = ["code"]


@admin.register(SoftwareSetting)
class SoftwareSettingAdmin(TimestampAdmin):
    list_display = ["key", "updated_by", "updated_date"]
    search_fields = ["key"]


@admin.register(InteractivePreset)
class InteractivePresetAdmin(TimestampAdmin):
    list_display = ["id", "title", "sheet_by", "created_by"]
    search_fields = ["title", "description"]
    list_filter = ["sheet_by"]


@admin.register(PresentationPreset)
class PresentationPresetAdmin(TimestampAdmin):
    list_display = ["id", "title", "template", "created_by"]
    search_fields = ["title", "description", "deck_title"]
    list_filter = ["template"]


@admin.register(ActivityEvent)
class ActivityEventAdmin(TimestampAdmin):
    list_display = ["id", "source", "entity_type", "field", "actor"]
    list_filter = ["source", "entity_type"]
    search_fields = ["entity_label", "field"]


class ProjectLinkedAdmin(admin.ModelAdmin):
    list_display = ["id", "project", "created_on", "updated_on"]
    search_fields = ["project__project_name"]
    list_filter = ["created_on"]
    raw_id_fields = ["project", "created_by", "updated_by"]
    readonly_fields = ["created_on", "updated_on"]


@admin.register(TechnicalApproval)
class TechnicalApprovalAdmin(ProjectLinkedAdmin):
    list_display = ["id", "project", "letter_no", "approval_date", "amount"]


@admin.register(AdministrativeApproval)
class AdministrativeApprovalAdmin(ProjectLinkedAdmin):
    list_display = ["id", "project", "letter_no", "approval_date", "amount", "remarks"]


@admin.register(TechnicalSanction)
class TechnicalSanctionAdmin(ProjectLinkedAdmin):
    list_display = ["id", "project", "letter_no", "sanction_date", "amount"]


@admin.register(BoqDetail)
class BoqDetailAdmin(ProjectLinkedAdmin):
    list_display = ["id", "project", "amount"]


@admin.register(PreliminaryProjectDetail)
class PreliminaryProjectDetailAdmin(ProjectLinkedAdmin):
    list_display = ["id", "project", "amount", "report_date"]


@admin.register(ProjectDpr)
class ProjectDprAdmin(ProjectLinkedAdmin):
    list_display = ["id", "project", "amount", "report_date"]


@admin.register(ProjectConsultant)
class ProjectConsultantAdmin(ProjectLinkedAdmin):
    list_display = [
        "id",
        "project",
        "consultant_type",
        "consultant",
        "date_of_appointment",
        "appointment_letter_no",
        "appointment_letter_file",
    ]
    list_filter = ["consultant_type", "created_on"]
    raw_id_fields = [
        "project",
        "consultant",
        "consultant_type",
        "created_by",
        "updated_by",
    ]


@admin.register(ProjectEvent)
class ProjectEventAdmin(ProjectLinkedAdmin):
    list_display = [
        "id",
        "project",
        "event_type",
        "event_completed",
        "event_date",
    ]
    list_filter = ["event_type", "event_completed", "event_date"]
    raw_id_fields = ["project", "event_type", "created_by", "updated_by"]


@admin.register(ProjectKeyFact)
class ProjectKeyFactAdmin(ProjectLinkedAdmin):
    list_display = ["id", "project", "fact_type", "value", "unit"]
    list_filter = ["fact_type", "unit"]
    raw_id_fields = ["project", "fact_type", "unit", "created_by", "updated_by"]


@admin.register(ProjectIssue)
class ProjectIssueAdmin(ProjectLinkedAdmin):
    list_display = [
        "id",
        "project",
        "issue_type",
        "reported_on",
        "responsible_department",
        "resolution_status",
        "resolved_on",
    ]
    list_filter = ["issue_type", "resolution_status", "reported_on"]
    raw_id_fields = ["project", "issue_type", "created_by", "updated_by"]


@admin.register(EventImage)
class EventImageAdmin(admin.ModelAdmin):
    list_display = ["id", "event", "original_name", "created_on"]
    raw_id_fields = ["event"]


@admin.register(AdministrativeRevision)
class AdministrativeRevisionAdmin(ProjectLinkedAdmin):
    list_display = [
        "id",
        "project",
        "letter_no",
        "letter_date",
        "revised_amount",
        "remarks",
    ]


@admin.register(TenderDetail)
class TenderDetailAdmin(ProjectLinkedAdmin):
    list_display = [
        "id",
        "project",
        "nit_number",
        "agency",
        "loa_issued",
        "agreement_amount",
    ]


@admin.register(ProjectAgreement)
class ProjectAgreementAdmin(ProjectLinkedAdmin):
    list_display = [
        "id",
        "project",
        "agency",
        "agreement_date",
        "agreement_amount",
        "duration_months",
        "completion_date",
        "actual_completion_date",
    ]
    list_filter = ["agreement_date", "agency"]
    raw_id_fields = ["project", "agency", "created_by", "updated_by"]


@admin.register(FinancialProjection)
class FinancialProjectionAdmin(ProjectLinkedAdmin):
    list_display = [
        "id",
        "project",
        "agreement",
        "as_on_date",
        "assumed_expenditure_amount",
        "actual_expenditure_amount",
        "difference_amount",
    ]
    list_filter = ["as_on_date"]
    raw_id_fields = ["project", "agreement", "created_by", "updated_by"]


@admin.register(TechnicalRevision)
class TechnicalRevisionAdmin(ProjectLinkedAdmin):
    list_display = ["id", "project", "letter_no", "letter_date", "revised_amount"]


@admin.register(SupplementaryDetail)
class SupplementaryDetailAdmin(ProjectLinkedAdmin):
    list_display = ["id", "project", "letter_no", "letter_date"]


@admin.register(ExtensionOfTime)
class ExtensionOfTimeAdmin(ProjectLinkedAdmin):
    list_display = [
        "id",
        "project",
        "extension_granted",
        "extension_days",
        "expected_completion_date",
    ]


@admin.register(ProjectMilestone)
class ProjectMilestoneAdmin(ProjectLinkedAdmin):
    list_display = ["id", "project", "as_on_date", "physical_pct", "financial_pct"]


class PhysicalProgressPhotoInline(admin.TabularInline):
    model = PhysicalProgressPhoto
    extra = 0


@admin.register(PhysicalProgress)
class PhysicalProgressAdmin(ProjectLinkedAdmin):
    list_display = [
        "id",
        "project",
        "report_date",
        "physical_pct",
        "latitude",
        "longitude",
    ]
    inlines = [PhysicalProgressPhotoInline]


@admin.register(FinancialProgress)
class FinancialProgressAdmin(ProjectLinkedAdmin):
    list_display = ["id", "project", "report_date", "financial_pct"]


@admin.register(ProjectBill)
class ProjectBillAdmin(ProjectLinkedAdmin):
    list_display = ["id", "project", "ra_bill_number", "amount_submitted_hq"]


@admin.register(ProjectBillPayment)
class ProjectBillPaymentAdmin(ProjectLinkedAdmin):
    list_display = ["id", "project", "ra_bill_number", "amount_paid", "payment_date"]
    raw_id_fields = ["project", "bill", "created_by", "updated_by"]


@admin.register(RecordAudit)
class RecordAuditAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "table_name",
        "record_id",
        "action",
        "actor",
        "created_on",
        "restored_on",
    ]
    list_filter = ["action", "table_name"]
    search_fields = ["table_name", "model_label"]
    readonly_fields = [
        "table_name",
        "model_label",
        "record_id",
        "action",
        "snapshot",
        "actor",
        "created_on",
        "restored_on",
        "restored_by",
    ]
    actions = ["restore_selected"]

    @admin.action(description="Restore selected snapshots")
    def restore_selected(self, request, queryset):
        if not (
            request.user.is_superuser
            or getattr(request.user, "role", None) in {"SU", "ADMIN"}
        ):
            self.message_user(
                request,
                "Only Admin or Super User can restore.",
                level=messages.ERROR,
            )
            return
        count = 0
        for audit in queryset:
            restore_audit(audit, request.user)
            count += 1
        self.message_user(request, f"Restored {count} snapshot(s).")
