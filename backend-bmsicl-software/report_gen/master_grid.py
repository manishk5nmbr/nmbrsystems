"""Project-master register: one row per rg_projects row, latest lifecycle child."""

from copy import copy
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
from typing import NamedTuple

from django.db.models import Count, F, OuterRef, Q, Subquery, Value
from django.db.models.fields import DecimalField
from django.http import JsonResponse, QueryDict
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET

from authentication.access import apply_project_scope
from core_app.view_helpers import parse_date_value, parse_int

from .models import (AdministrativeApproval, AdministrativeRevision,
                     BoqDetail, ExtensionOfTime, FinancialProgress,
                     FinancialProjection, PhysicalProgress,
                     PhysicalProgressDetails, PreliminaryProjectDetail,
                     Project, ProjectAgreement, ProjectBill,
                     ProjectBillPayment, ProjectConsultant, ProjectDpr,
                     ProjectEvent, ProjectIssue, ProjectMilestone,
                     ProjectStatus, SupplementaryDetail, TechnicalApproval,
                     TechnicalRevision, TechnicalSanction, TenderDetail)

CR_TO_RUPEES = Decimal("10000000")

#: Query parameters that decide which rows the register lists.
REGISTER_VIEW_PARAMS = (
    "district",
    "q",
    "filters",
    "scheme_id",
    "status_key",
    "physical_band",
    "reported",
    "amount_band",
    "exclude_dropped",
)

# Fund-requirement columns for the current reporting window (Sep'26–Dec'26).
# Heading-driven for now; later this can become a shared scalable month map.
FUND_REQUIREMENT_MONTHS = {
    "fund_requirement_2026_09": date(2026, 9, 1),
    "fund_requirement_2026_10": date(2026, 10, 1),
    "fund_requirement_2026_11": date(2026, 11, 1),
    "fund_requirement_2026_12": date(2026, 12, 1),
}
FUND_REQUIREMENT_WINDOW_START = date(2026, 9, 1)
FUND_REQUIREMENT_WINDOW_END = date(2026, 12, 31)


class StageColumn(NamedTuple):
    """Read-only register column taken from the latest record of a project-form stage.

    ``model=None`` reuses an annotation that ``_annotate_latest_subset`` already builds
    (``field`` is then that annotation's name).
    """

    key: str
    label: str
    category: str
    model: type | None
    field: str
    order: tuple = ("-id",)
    kind: str = "text"  # text | note | amount | pct | int | date | yesno | issue_status
    date_field: str | None = None  # honour the report "as on" date on this field


_CONSULTANT = ("-date_of_appointment", "-id")
_REPORT = ("-report_date", "-id")
_APPROVAL = ("-approval_date", "-id")
_SANCTION = ("-sanction_date", "-id")
_LETTER = ("-letter_date", "-id")
_AS_ON = ("-as_on_date", "-id")
_AGREEMENT = ("-agreement_date", "-id")
_TENDER = ("-nit_publish_date", "-id")
_EOT = ("-expected_completion_date", "-id")
_EVENT = ("-event_date", "-id")
_BILL = ("-submitted_date", "-ra_bill_date", "-id")
_PAYMENT = ("-payment_date", "-id")
_ISSUE = ("-reported_on", "-id")

# Labels use the project-form field label; "(<Stage>)" is appended only where the label
# alone is ambiguous (repeated across stages / like an existing column). Amounts in crore.
STAGE_COLUMNS = [
    # Planning
    StageColumn("consultant_type", "Consultant type", "planning", ProjectConsultant, "consultant_type__name", _CONSULTANT),
    StageColumn("consultant_name", "Consultant", "planning", ProjectConsultant, "consultant__name", _CONSULTANT),
    StageColumn("consultant_appointed_on", "Date of appointment", "planning", ProjectConsultant, "date_of_appointment", _CONSULTANT, "date"),
    StageColumn("consultant_letter_no", "Appointment letter no.", "planning", ProjectConsultant, "appointment_letter_no", _CONSULTANT),
    StageColumn("ppr_date", "PPR date", "planning", PreliminaryProjectDetail, "report_date", _REPORT, "date"),
    StageColumn("ppr_amount", "PPR amount (Cr)", "planning", PreliminaryProjectDetail, "amount", _REPORT, "amount"),
    StageColumn("dpr_date", "DPR date", "planning", ProjectDpr, "report_date", _REPORT, "date"),
    StageColumn("dpr_amount", "DPR amount (Cr)", "planning", None, "dpr_amount", kind="amount"),
    StageColumn("boq_amount", "BOQ amount (Cr)", "planning", BoqDetail, "amount", kind="amount"),
    # Approvals & revisions
    StageColumn("ta_letter_no", "Letter no. (Technical Approval)", "approvals", TechnicalApproval, "letter_no", _APPROVAL),
    StageColumn("ta_date", "Approval date (Technical Approval)", "approvals", TechnicalApproval, "approval_date", _APPROVAL, "date"),
    StageColumn("ta_amount", "Approved amount (Cr) (Technical Approval)", "approvals", TechnicalApproval, "amount", _APPROVAL, "amount"),
    StageColumn("aa_letter_no", "Letter no. (Administrative Approval)", "approvals", AdministrativeApproval, "letter_no", _APPROVAL),
    StageColumn("aa_date", "Approval date (Administrative Approval)", "approvals", AdministrativeApproval, "approval_date", _APPROVAL, "date"),
    StageColumn("ts_letter_no", "Letter no. (Technical Sanction)", "approvals", TechnicalSanction, "letter_no", _SANCTION),
    StageColumn("ts_date", "Sanction date", "approvals", TechnicalSanction, "sanction_date", _SANCTION, "date"),
    StageColumn("ts_amount", "Sanction amount (Cr)", "approvals", TechnicalSanction, "amount", _SANCTION, "amount"),
    StageColumn("ar_letter_no", "Revised letter no. (Administrative Revision)", "approvals", AdministrativeRevision, "letter_no", _LETTER),
    StageColumn("aa_amount_revision_date", "Letter date (Administrative Revision)", "approvals", None, "lc_aa_amount_revision_date", kind="date"),
    StageColumn("revised_aa_comments", "Remarks (Administrative Revision)", "approvals", None, "lc_revised_aa_comments", kind="note"),
    StageColumn("tr_letter_no", "Revised letter no. (Technical Revision)", "approvals", TechnicalRevision, "letter_no", _LETTER),
    StageColumn("tr_letter_date", "Letter date (Technical Revision)", "approvals", TechnicalRevision, "letter_date", _LETTER, "date"),
    StageColumn("ms_as_on_date", "As on date (Project Milestones)", "approvals", ProjectMilestone, "as_on_date", _AS_ON, "date", "as_on_date"),
    StageColumn("ms_work_details", "Work to be completed", "approvals", ProjectMilestone, "work_details", _AS_ON, "note", "as_on_date"),
    StageColumn("ms_physical_pct", "Physical achievement % (Project Milestones)", "approvals", ProjectMilestone, "physical_pct", _AS_ON, "pct", "as_on_date"),
    StageColumn("ms_financial_pct", "Financial achievement % (Project Milestones)", "approvals", ProjectMilestone, "financial_pct", _AS_ON, "pct", "as_on_date"),
    # Tender & agreement
    StageColumn("nit_number", "NIT number", "tender", TenderDetail, "nit_number", _TENDER),
    StageColumn("nit_date", "NIT date (Tender Details)", "tender", TenderDetail, "nit_date", _TENDER, "date"),
    StageColumn("nit_group", "NIT group", "tender", TenderDetail, "nit_group", _TENDER),
    StageColumn("nit_publish_comment", "NIT remarks", "tender", None, "lc_nit_publish_comment", kind="note"),
    StageColumn("tec_completed_comment", "Tender evaluation remarks", "tender", None, "lc_tec_completed_comment", kind="note"),
    StageColumn("financial_complete_comment", "Financial bid remarks", "tender", None, "lc_financial_complete_comment", kind="note"),
    StageColumn("loa_date", "LoA date", "tender", None, "loa_issued", kind="date"),
    StageColumn("agency_registration_no", "Agency registration no.", "tender", ProjectAgreement, "agency__registration_number", _AGREEMENT),
    StageColumn("agency_registration_valid_to", "Registration maturity date", "tender", ProjectAgreement, "agency__registration_valid_to", _AGREEMENT, "date"),
    StageColumn("bid_check", "Bid check", "tender", ProjectAgreement, "bid_check", _AGREEMENT),
    StageColumn("bid_check_remarks", "Bid check remarks", "tender", ProjectAgreement, "bid_check_remarks", _AGREEMENT, "note"),
    StageColumn("security_deposit_amount", "Deposit amount (Cr)", "tender", ProjectAgreement, "security_deposit_amount", _AGREEMENT, "amount"),
    StageColumn("mode_of_deposit", "Mode of deposit", "tender", ProjectAgreement, "mode_of_deposit", _AGREEMENT),
    StageColumn("bg_maturity_date", "BG maturity date", "tender", ProjectAgreement, "bg_maturity_date", _AGREEMENT, "date"),
    StageColumn("security_deposit_doc_no", "Document no. (Project Agreements)", "tender", ProjectAgreement, "security_deposit_doc_no", _AGREEMENT),
    StageColumn("security_deposit_returned_on", "Returned on (Project Agreements)", "tender", ProjectAgreement, "security_deposit_returned_on", _AGREEMENT, "date"),
    StageColumn("work_order_no", "Work order no.", "tender", ProjectAgreement, "work_order_no", _AGREEMENT),
    StageColumn("supp_letter_no", "Letter no. (Supplementary Agreement)", "tender", SupplementaryDetail, "letter_no", _LETTER),
    StageColumn("supp_letter_date", "Letter date (Supplementary Agreement)", "tender", SupplementaryDetail, "letter_date", _LETTER, "date"),
    StageColumn("supp_extension_till", "Extension granted till", "tender", SupplementaryDetail, "extension_till", _LETTER, "date"),
    # Progress
    StageColumn("ppw_report_date", "Report date (Physical progress of work)", "progress", PhysicalProgressDetails, "report_date", _REPORT, "date", "report_date"),
    StageColumn("ppw_block_name", "Block/Building Name (Physical progress of work)", "progress", PhysicalProgressDetails, "block_name", _REPORT, "text", "report_date"),
    StageColumn("ppw_work_type", "Work type", "progress", PhysicalProgressDetails, "work_type__name", _REPORT, "text", "report_date"),
    StageColumn("ppw_progress_pct", "Progress % (Physical progress of work)", "progress", PhysicalProgressDetails, "progress_percent", _REPORT, "pct", "report_date"),
    StageColumn("physical_report_date", "Report date (Physical Progress)", "progress", None, "latest_physical_on", kind="date"),
    StageColumn("financial_report_date", "Report date (Financial Progress)", "progress", FinancialProgress, "report_date", _REPORT, "date", "report_date"),
    StageColumn("eot_granted", "Extension of time granted", "progress", ExtensionOfTime, "extension_granted", _EOT),
    StageColumn("eot_days", "Extension period (days)", "progress", ExtensionOfTime, "extension_days", _EOT, "int"),
    StageColumn("eot_expected_completion", "Expected date of completion (Extension of Time)", "progress", ExtensionOfTime, "expected_completion_date", _EOT, "date"),
    StageColumn("eot_reason", "Reason for extension", "progress", ExtensionOfTime, "reason", _EOT, "note"),
    StageColumn("ep_as_on_date", "As on date (Expenditure Projection)", "progress", FinancialProjection, "as_on_date", _AS_ON, "date", "as_on_date"),
    StageColumn("ep_assumed", "Assumed expenditure (Cr)", "progress", FinancialProjection, "assumed_expenditure_amount", _AS_ON, "amount", "as_on_date"),
    StageColumn("ep_actual", "Actual expenditure (Cr) (Expenditure Projection)", "progress", FinancialProjection, "actual_expenditure_amount", _AS_ON, "amount", "as_on_date"),
    StageColumn("ep_difference", "Required / difference (Cr)", "progress", FinancialProjection, "difference_amount", _AS_ON, "amount", "as_on_date"),
    StageColumn("event_type", "Event type", "progress", ProjectEvent, "event_type__name", _EVENT),
    StageColumn("event_completed", "Event completed", "progress", ProjectEvent, "event_completed", _EVENT, "yesno"),
    StageColumn("event_date", "Event date", "progress", ProjectEvent, "event_date", _EVENT, "date"),
    # Bills & payments
    StageColumn("ra_bill_number", "RA bill number", "bills", ProjectBill, "ra_bill_number", _BILL),
    StageColumn("ra_bill_date", "RA bill date", "bills", ProjectBill, "ra_bill_date", _BILL, "date"),
    StageColumn("bill_basic_amount", "Basic amount (Cr)", "bills", ProjectBill, "basic_amount", _BILL, "amount"),
    StageColumn("bill_gst_percent", "GST %", "bills", ProjectBill, "gst_percent", _BILL, "pct"),
    StageColumn("bill_gst_amount", "GST amount (Cr)", "bills", ProjectBill, "gst_amount", _BILL, "amount"),
    StageColumn("bill_amount_with_gst", "Bill amount with GST (Cr)", "bills", ProjectBill, "amount_with_gst", _BILL, "amount"),
    StageColumn("bill_remarks", "Remarks (Project Bills)", "bills", ProjectBill, "remarks", _BILL, "note"),
    StageColumn("pay_gross_amount", "Gross amount (Cr)", "bills", ProjectBillPayment, "gross_amount", _PAYMENT, "amount"),
    StageColumn("pay_it_tds_amount", "IT TDS amount (Cr)", "bills", ProjectBillPayment, "it_tds_amount", _PAYMENT, "amount"),
    StageColumn("pay_cgst_tds", "CGST TDS (Cr)", "bills", ProjectBillPayment, "cgst_tds_amount", _PAYMENT, "amount"),
    StageColumn("pay_sgst_tds", "SGST TDS (Cr)", "bills", ProjectBillPayment, "sgst_tds_amount", _PAYMENT, "amount"),
    StageColumn("pay_igst_tds", "IGST TDS (Cr)", "bills", ProjectBillPayment, "igst_tds_amount", _PAYMENT, "amount"),
    StageColumn("pay_royalty", "Royalty (Cr)", "bills", ProjectBillPayment, "royalty", _PAYMENT, "amount"),
    StageColumn("pay_seigniorage_fee", "Seigniorage fee (Cr)", "bills", ProjectBillPayment, "seigniorage_fee", _PAYMENT, "amount"),
    StageColumn("pay_escalation_bill", "Escalation bill (Cr)", "bills", ProjectBillPayment, "escalation_bill", _PAYMENT, "amount"),
    StageColumn("pay_penalty", "Penalty (Cr)", "bills", ProjectBillPayment, "penalty", _PAYMENT, "amount"),
    StageColumn("pay_total_centage", "Total centage (Cr)", "bills", ProjectBillPayment, "total_centage", _PAYMENT, "amount"),
    StageColumn("pay_amount_paid", "Amount paid (Cr)", "bills", ProjectBillPayment, "amount_paid", _PAYMENT, "amount"),
    StageColumn("pay_payment_date", "Payment date", "bills", ProjectBillPayment, "payment_date", _PAYMENT, "date"),
    StageColumn("pay_balance", "Balance (Cr) (Bill Payments)", "bills", ProjectBillPayment, "balance", _PAYMENT, "amount"),
    # Project issues
    StageColumn("issue_category", "Issue category", "issues", ProjectIssue, "issue_type__name", _ISSUE),
    StageColumn("issue_reported_on", "Reported on (Project Issues)", "issues", ProjectIssue, "reported_on", _ISSUE, "date"),
    StageColumn("issue_department", "Responsible department", "issues", ProjectIssue, "responsible_department", _ISSUE),
    StageColumn("issue_details", "Issue details", "issues", ProjectIssue, "issue_details", _ISSUE, "note"),
    StageColumn("issue_status", "Resolution status", "issues", ProjectIssue, "resolution_status", _ISSUE, "issue_status"),
    StageColumn("issue_resolved_on", "Resolved on (Project Issues)", "issues", ProjectIssue, "resolved_on", _ISSUE, "date"),
]


def stage_annotation_name(col: StageColumn) -> str:
    return col.field if col.model is None else f"sc_{col.key}"


def _order(*order):
    resolved = []
    for item in order:
        if isinstance(item, str) and item.startswith("-") and item != "-id":
            resolved.append(F(item[1:]).desc(nulls_last=True))
        else:
            resolved.append(item)
    return resolved


def _latest(model, field, *order, as_on_date=None, date_field=None, **filters):
    qs = model.objects.filter(project_id=OuterRef("pk"), **filters)
    if as_on_date and date_field:
        qs = qs.filter(**{f"{date_field}__lte": as_on_date})
    return Subquery(qs.order_by(*_order(*order)).values(field)[:1])


def _latest_nonblank(model, field, *order, as_on_date=None, date_field=None, **filters):
    """Like _latest, but skips rows where `field` is NULL or blank.

    Text-only: a newer record saved without this text (e.g. a photo-only update)
    must not hide the last real value. Never use for numeric/date fields.
    """
    qs = model.objects.filter(project_id=OuterRef("pk"), **filters)
    qs = qs.filter(**{f"{field}__isnull": False}).exclude(**{field: ""})
    if as_on_date and date_field:
        qs = qs.filter(**{f"{date_field}__lte": as_on_date})
    return Subquery(qs.order_by(*_order(*order)).values(field)[:1])


def _nth_latest(model, field, index, *order, as_on_date=None, date_field=None):
    """index=0 latest, index=1 previous, etc."""
    qs = model.objects.filter(project_id=OuterRef("pk"))
    if as_on_date and date_field:
        qs = qs.filter(**{f"{date_field}__lte": as_on_date})
    return Subquery(
        qs.order_by(*_order(*order)).values(field)[index : index + 1]
    )


def _projection_fund(month: date):
    """Match Financial Projection rows by column heading month (any day in that month)."""
    return Subquery(
        FinancialProjection.objects.filter(
            project_id=OuterRef("pk"),
            as_on_date__year=month.year,
            as_on_date__month=month.month,
            as_on_date__gte=FUND_REQUIREMENT_WINDOW_START,
            as_on_date__lte=FUND_REQUIREMENT_WINDOW_END,
        )
        .order_by("-as_on_date", "-id")
        .values("assumed_expenditure_amount")[:1]
    )


def _forecast_fund(month: date):
    """Heading-driven: financial projection for that month; blank when none."""
    return _projection_fund(month)


def _annotate_latest_subset(qs, as_on_date=None, only=None, stage_columns=True):
    aa = ("-approval_date", "-id")
    rev = ("-letter_date", "-id")
    tender = ("-nit_publish_date", "-id")
    agreement = ("-agreement_date", "-id")
    tech_rev = ("-letter_date", "-id")
    dpr = ("-report_date", "-id")
    supp = ("-letter_date", "-id")
    phys = ("-report_date", "-id")
    fin = ("-report_date", "-id")
    milestone = ("-as_on_date", "-id")
    bill = ("-submitted_date", "-ra_bill_date", "-id")
    issue = ("-reported_on", "-id")
    annotations = {
        "aa_amount": _latest(AdministrativeApproval, "amount", *aa),
        "lc_aa_amount_comments": _latest(AdministrativeApproval, "remarks", *aa),
        "revised_aa_amount": _latest(AdministrativeRevision, "revised_amount", *rev),
        "lc_aa_amount_revision_date": _latest(AdministrativeRevision, "letter_date", *rev),
        "lc_revised_aa_comments": _latest(AdministrativeRevision, "remarks", *rev),
        "dpr_amount": _latest(ProjectDpr, "amount", *dpr),
        "nit_publish_date": _latest(TenderDetail, "nit_publish_date", *tender),
        "lc_nit_publish_comment": _latest(TenderDetail, "nit_remarks", *tender),
        "tec_completed": _latest(TenderDetail, "technical_evaluation_completed", *tender),
        "lc_tec_completed_comment": _latest(
            TenderDetail, "tender_evaluation_remarks", *tender
        ),
        "financial_complete": _latest(TenderDetail, "financial_bid_completed", *tender),
        "lc_financial_complete_comment": _latest(
            TenderDetail, "financial_bid_remarks", *tender
        ),
        "loa_issued": _latest(TenderDetail, "loa_issue_date", *tender),
        "lc_loa_issued_file": _latest(TenderDetail, "loa_attachment", *tender),
        "lc_loa_issued_file_name": _latest(TenderDetail, "loa_attachment_name", *tender),
        "loa_tender_id": _latest(TenderDetail, "id", *tender),
        "lc_loa_issued_note": _latest(TenderDetail, "loa_issued", *tender),
        "agency_name": _latest(ProjectAgreement, "agency__name", *agreement),
        "agency_notes": _latest(ProjectAgreement, "agency_notes", *agreement),
        "agreement_amount": _latest(ProjectAgreement, "agreement_amount", *agreement),
        "agreement_amount_comments": _latest(
            ProjectAgreement, "agreement_amount_comments", *agreement
        ),
        "agreement_date": _latest(ProjectAgreement, "agreement_date", *agreement),
        "work_order_date": _latest(ProjectAgreement, "work_order_date", *agreement),
        "start_date": _latest(ProjectAgreement, "start_date", *agreement),
        "duration_months": _latest(ProjectAgreement, "duration_months", *agreement),
        "completion_date": _latest(ProjectAgreement, "completion_date", *agreement),
        "actual_completion_date": _latest(
            ProjectAgreement, "actual_completion_date", *agreement
        ),
        "revised_amount": _latest(TechnicalRevision, "revised_amount", *tech_rev),
        "expected_completion": _latest(SupplementaryDetail, "expected_completion", *supp),
        "latest_physical": _latest(
            PhysicalProgress,
            "physical_pct",
            *phys,
            as_on_date=as_on_date,
            date_field="report_date",
        ),
        "previous_physical": _nth_latest(
            PhysicalProgress,
            "physical_pct",
            1,
            *phys,
            as_on_date=as_on_date,
            date_field="report_date",
        ),
        "latest_physical_remarks": _latest_nonblank(
            PhysicalProgress,
            "remarks",
            *phys,
            as_on_date=as_on_date,
            date_field="report_date",
        ),
        "latest_physical_update": _latest_nonblank(
            PhysicalProgress,
            "update_remarks",
            *phys,
            as_on_date=as_on_date,
            date_field="report_date",
        ),
        "latest_physical_on": _latest(
            PhysicalProgress,
            "report_date",
            *phys,
            as_on_date=as_on_date,
            date_field="report_date",
        ),
        "latest_financial": _latest(
            FinancialProgress,
            "financial_pct",
            *fin,
            as_on_date=as_on_date,
            date_field="report_date",
        ),
        "previous_financial": _nth_latest(
            FinancialProgress,
            "financial_pct",
            1,
            *fin,
            as_on_date=as_on_date,
            date_field="report_date",
        ),
        "latest_work": _latest(
            ProjectMilestone,
            "work_details",
            *milestone,
            as_on_date=as_on_date,
            date_field="as_on_date",
        ),
        "latest_expenditure": _latest(
            ProjectMilestone,
            "expenditure_amount",
            *milestone,
            as_on_date=as_on_date,
            date_field="as_on_date",
        ),
        "bill_amount_hq": _latest(ProjectBill, "amount_submitted_hq", *bill),
        "bill_submitted_date": _latest(ProjectBill, "submitted_date", *bill),
        "land_issue_details": _latest(
            ProjectIssue,
            "issue_details",
            *issue,
            issue_type__name__iexact="Land Issue",
        ),
    }
    today = timezone.localdate()
    current_month = date(today.year, today.month, 1)
    if FUND_REQUIREMENT_WINDOW_START <= current_month <= FUND_REQUIREMENT_WINDOW_END:
        annotations["fund_requirement"] = _projection_fund(current_month)
    else:
        annotations["fund_requirement"] = Value(
            None, output_field=DecimalField(max_digits=18, decimal_places=2)
        )
    for key, month in FUND_REQUIREMENT_MONTHS.items():
        annotations[key] = _forecast_fund(month)
    if stage_columns:
        for col in STAGE_COLUMNS:
            if col.model is None:
                continue
            annotations[stage_annotation_name(col)] = _latest(
                col.model,
                col.field,
                *col.order,
                as_on_date=as_on_date if col.date_field else None,
                date_field=col.date_field,
            )
    if only is not None:
        # Only the lifecycle subqueries the caller needs (filters/sort/facets).
        annotations = {
            name: expr for name, expr in annotations.items() if name in only
        }
    return qs.annotate(**annotations)


SORT_FIELDS = {
    "district": "district__name_en",
    "constituency": "constituency__name_en",
    "subdivision": "subdivision__name_en",
    "block": "block__name_en",
    "panchayat": "panchayat__name_en",
    "ward_no": "ward_no",
    "location": "location_text",
    "gps_location": "gps_location",
    "latitude": "latitude",
    "longitude": "longitude",
    "project_name": "project_name",
    "description": "description",
    "fund": "scheme__code",
    "project_group_name": "project_group_name",
    "project_letter_num": "project_letter_num",
    "project_letter_date": "project_letter_date",
    "facility_type": "facility_type__name_en",
    "major_project_class": "major_project_class",
    "region": "district__region",
    "aa_amount": "aa_amount",
    "aa_amount_comments": "lc_aa_amount_comments",
    "revised_aa_amount": "revised_aa_amount",
    "aa_amount_revision_date": "lc_aa_amount_revision_date",
    "revised_aa_comments": "lc_revised_aa_comments",
    "nit_publish_date": "nit_publish_date",
    "nit_publish_comment": "lc_nit_publish_comment",
    "tec_completed": "tec_completed",
    "tec_completed_comment": "lc_tec_completed_comment",
    "financial_complete": "financial_complete",
    "financial_complete_comment": "lc_financial_complete_comment",
    "loa_issued": "loa_issued",
    "loa_issued_note": "lc_loa_issued_note",
    "agency": "agency_name",
    "agency_notes": "agency_notes",
    "agreement_amount": "agreement_amount",
    "agreement_amount_comments": "agreement_amount_comments",
    "revised_amount": "revised_amount",
    "agreement_date": "agreement_date",
    "work_order_date": "work_order_date",
    "start_date": "start_date",
    "duration_tentative": "duration_months",
    "completion_date": "completion_date",
    "actual_completion_date": "actual_completion_date",
    "physical_pct": "latest_physical",
    "financial_pct": "latest_financial",
    "previous_physical_pct": "previous_physical",
    "previous_financial_pct": "previous_financial",
    "status_label": "status",
    "current_status": "latest_physical_remarks",
    "remarks": "latest_physical_update",
    "expected_completion": "expected_completion",
    "land_issue_details": "land_issue_details",
    "bill_amount_hq": "bill_amount_hq",
    "bill_submitted_date": "bill_submitted_date",
    "expenditure": "latest_expenditure",
    "fund_requirement": "fund_requirement",
    "created_date": "created_date",
    "updated_date": "updated_date",
}
SORT_FIELDS.update({key: key for key in FUND_REQUIREMENT_MONTHS})
SORT_FIELDS.update({col.key: stage_annotation_name(col) for col in STAGE_COLUMNS})

# Grid columns built from more than one lifecycle annotation.
_COLUMN_ANNOTATIONS = {
    "loa_issued": ("loa_issued", "lc_loa_issued_note"),
    "current_status": ("latest_physical_remarks", "latest_work"),
    "difference_physical_pct": ("latest_physical", "previous_physical"),
    "difference_financial_pct": ("latest_financial", "previous_financial"),
}
FILTER_KEYS = set(SORT_FIELDS) | set(_COLUMN_ANNOTATIONS)


def _needed_annotations(keys):
    """Annotation names required to serialize the given grid columns."""
    names = set()
    for key in keys:
        if key:
            names.update(_COLUMN_ANNOTATIONS.get(key, (SORT_FIELDS.get(key, key),)))
    return names


def _parse_filters(request):
    try:
        filters = json.loads(request.GET.get("filters") or "{}")
    except (TypeError, ValueError):
        return {}
    if not isinstance(filters, dict):
        return {}
    return {
        key: {str(value) for value in values}
        for key, values in filters.items()
        if key in FILTER_KEYS and isinstance(values, list) and values
    }


def _matches(row, filters):
    return all(str(row.get(key, "")) in values for key, values in filters.items())


def _amount(value):
    """Display lifecycle rupee amounts as crore for report/grid columns."""
    if value is None:
        return ""
    number = Decimal(value) / CR_TO_RUPEES
    if number == number.to_integral_value():
        return str(int(number))
    return format(number.normalize(), "f")


def _pct_diff(current, previous):
    if current is None or previous is None:
        return ""
    try:
        diff = Decimal(current) - Decimal(previous)
    except Exception:
        return ""
    from .views import _fmt_pct

    return _fmt_pct(diff)


def _file_url(request, instance, field_name):
    from .stored_files import stored_file_url_for

    if not instance or not field_name:
        return ""
    return stored_file_url_for(request, instance, field_name)


def _serialize_master(row, sl_no=None, request=None):
    from .views import FUND_LABELS, _fmt_dt, _fmt_pct, _iso_date, _status_label

    district = row.district
    scheme = row.scheme
    loa_name = (
        getattr(row, "lc_loa_issued_file_name", None)
        or Path(getattr(row, "lc_loa_issued_file", None) or "").name
    )
    loa_url = ""
    if loa_name and row.pk:
        from django.urls import reverse

        loa_url = reverse("report_gen:project_loa_file", args=[row.pk])
    loa_note = getattr(row, "lc_loa_issued_note", None) or ""
    loa_date = _iso_date(getattr(row, "loa_issued", None))
    expenditure = getattr(row, "latest_expenditure", None)
    payload = {
        "id": row.pk,
        "sl_no": sl_no,
        "district": district.name_en if district else "",
        "constituency": row.constituency.name_en if row.constituency else "",
        "subdivision": row.subdivision.name_en if row.subdivision else "",
        "block": row.block.name_en if row.block else "",
        "panchayat": row.panchayat.name_en if row.panchayat else "",
        "ward_no": row.ward_no or "",
        "location": row.location_text or "",
        "gps_location": row.gps_location or "",
        "latitude": row.latitude or "",
        "longitude": row.longitude or "",
        "fund": (
            FUND_LABELS.get(scheme.code, scheme.name_en or scheme.code)
            if scheme
            else ""
        ),
        "project_group_name": row.project_group_name or "",
        "project_name": row.project_name,
        "description": row.description or "",
        "project_letter_num": row.project_letter_num or "",
        "project_letter_date": _iso_date(row.project_letter_date),
        "facility_type": row.facility_type.name_en if row.facility_type else "",
        "major_project_class": row.major_project_class or "",
        "aa_amount": _amount(getattr(row, "aa_amount", None)),
        "aa_amount_comments": getattr(row, "lc_aa_amount_comments", None) or "",
        "revised_aa_amount": _amount(getattr(row, "revised_aa_amount", None)),
        "aa_amount_revision_date": _iso_date(
            getattr(row, "lc_aa_amount_revision_date", None)
        ),
        "revised_aa_comments": getattr(row, "lc_revised_aa_comments", None) or "",
        "nit_publish_date": _iso_date(getattr(row, "nit_publish_date", None)),
        "nit_publish_comment": getattr(row, "lc_nit_publish_comment", None) or "",
        "tec_completed": _iso_date(getattr(row, "tec_completed", None)),
        "tec_completed_comment": getattr(row, "lc_tec_completed_comment", None) or "",
        "financial_complete": _iso_date(getattr(row, "financial_complete", None)),
        "financial_complete_comment": getattr(row, "lc_financial_complete_comment", None)
        or "",
        "loa_issued": loa_note or loa_date,
        "loa_issued_file": loa_name,
        "loa_issued_file_url": loa_url,
        "loa_issued_note": loa_note,
        "agency": getattr(row, "agency_name", None) or "",
        "agency_notes": getattr(row, "agency_notes", None) or "",
        "agreement_amount": _amount(getattr(row, "agreement_amount", None)),
        "agreement_amount_comments": getattr(row, "agreement_amount_comments", None)
        or "",
        "revised_amount": _amount(getattr(row, "revised_amount", None)),
        "agreement_date": _iso_date(getattr(row, "agreement_date", None)),
        "work_order_date": _iso_date(getattr(row, "work_order_date", None)),
        "start_date": _iso_date(getattr(row, "start_date", None)),
        "duration_tentative": (
            ""
            if getattr(row, "duration_months", None) is None
            else str(row.duration_months)
        ),
        "duration_actual": "",
        "completion_date": _iso_date(getattr(row, "completion_date", None)),
        "actual_completion_date": _iso_date(
            getattr(row, "actual_completion_date", None)
        ),
        "physical_pct": _fmt_pct(getattr(row, "latest_physical", None)),
        "financial_pct": _fmt_pct(getattr(row, "latest_financial", None)),
        "previous_physical_pct": _fmt_pct(getattr(row, "previous_physical", None)),
        "previous_financial_pct": _fmt_pct(getattr(row, "previous_financial", None)),
        "difference_physical_pct": _pct_diff(
            getattr(row, "latest_physical", None),
            getattr(row, "previous_physical", None),
        ),
        "difference_financial_pct": _pct_diff(
            getattr(row, "latest_financial", None),
            getattr(row, "previous_financial", None),
        ),
        "current_status": getattr(row, "latest_physical_remarks", None)
        or getattr(row, "latest_work", None)
        or "",
        "remarks": getattr(row, "latest_physical_update", None) or "",
        "expected_completion": _iso_date(getattr(row, "expected_completion", None)),
        "land_issue_details": getattr(row, "land_issue_details", None) or "",
        "bill_amount_hq": _amount(getattr(row, "bill_amount_hq", None)),
        "bill_submitted_date": _iso_date(getattr(row, "bill_submitted_date", None)),
        "expenditure": _amount(expenditure),
        "fund_requirement": _amount(getattr(row, "fund_requirement", None)),
        "region": district.region if district else "",
        "scheme": scheme.code if scheme else "",
        "status": row.status,
        "status_label": _status_label(row.status),
        "as_on_date": _iso_date(getattr(row, "latest_physical_on", None)),
        "created_date": _fmt_dt(row.created_date),
        "updated_date": _fmt_dt(row.updated_date),
    }
    for key in FUND_REQUIREMENT_MONTHS:
        payload[key] = _amount(getattr(row, key, None))
    for col in STAGE_COLUMNS:
        payload[col.key] = _stage_value(
            col.kind, getattr(row, stage_annotation_name(col), None)
        )
    return payload


_ISSUE_STATUS_LABELS = dict(ProjectIssue.ResolutionStatus.choices)


def _stage_value(kind, value):
    from .views import _fmt_pct, _iso_date

    if value is None or value == "":
        return ""
    if kind == "amount":
        return _amount(value)
    if kind == "pct":
        return _fmt_pct(value)
    if kind == "date":
        return _iso_date(value)
    if kind == "yesno":
        return "Yes" if value else "No"
    if kind == "issue_status":
        return _ISSUE_STATUS_LABELS.get(value, str(value))
    return str(value).strip()


def _search_master(qs, request):
    from .views import _status_label

    q = (request.GET.get("q") or "").strip()
    if not q:
        return qs
    combined = (
        Q(project_name__icontains=q)
        | Q(project_letter_num__icontains=q)
        | Q(project_group_name__icontains=q)
        | Q(description__icontains=q)
        | Q(location_text__icontains=q)
        | Q(gps_location__icontains=q)
        | Q(latitude__icontains=q)
        | Q(longitude__icontains=q)
        | Q(district__name_en__icontains=q)
        | Q(constituency__name_en__icontains=q)
        | Q(subdivision__name_en__icontains=q)
        | Q(block__name_en__icontains=q)
        | Q(panchayat__name_en__icontains=q)
        | Q(ward_no__icontains=q)
        | Q(scheme__name_en__icontains=q)
        | Q(scheme__code__icontains=q)
        | Q(status__icontains=q)
    )
    try:
        parsed = parse_date_value(q)
        if parsed:
            combined |= Q(project_letter_date=parsed)
    except (TypeError, ValueError):
        pass
    if q.isdigit() and len(q) == 4:
        combined |= Q(project_letter_date__year=int(q))
    status_codes = [
        code
        for code in ProjectStatus.values
        if q.lower() in _status_label(code).lower()
    ]
    if status_codes:
        combined |= Q(status__in=status_codes)
    return qs.filter(combined)


def master_base_qs():
    return Project.objects.select_related(
        "district",
        "subdivision",
        "block",
        "panchayat",
        "scheme",
        "facility_type",
        "constituency",
    )


def master_report_qs(
    request=None,
    as_on_date=None,
    rollups_only=False,
    extra_filter=None,
    stage_columns=False,
):
    """``stage_columns`` adds the project-form stage columns (register / interactive only)."""
    from .abstract import order_by_status_priority

    qs = master_base_qs()
    if request is not None:
        qs = apply_project_scope(qs, request)
    if rollups_only:
        qs = qs.filter(count_in_rollups=True)
    if extra_filter is not None:
        qs = qs.filter(extra_filter)
    return order_by_status_priority(
        _annotate_latest_subset(
            qs, as_on_date=as_on_date, stage_columns=stage_columns
        )
    )


def serialize_master_row(project_id, request=None):
    row = _annotate_latest_subset(master_base_qs().filter(pk=project_id)).first()
    if not row:
        return None
    return _serialize_master(row, sl_no=1, request=request)


def _sort_master(qs, request):
    from .abstract import STATUS_PRIORITY_SORT_KEY, order_by_status_priority

    field = SORT_FIELDS.get(request.GET.get("sort") or "")
    direction = (request.GET.get("dir") or "asc").lower()
    sort_key = (request.GET.get("sort") or "").strip()
    if not field or sort_key == STATUS_PRIORITY_SORT_KEY:
        # Callers may annotate only the columns they show; the order needs A.A.
        if "aa_amount" not in qs.query.annotations:
            qs = _annotate_latest_subset(qs, only={"aa_amount"})
        return order_by_status_priority(qs)
    prefix = "-" if direction == "desc" else ""
    return qs.order_by(f"{prefix}{field}", "pk")


def _register_querysets(request):
    """(rows behind the district chips, rows of the list), before any column filter."""
    from .scheme_dashboard import apply_dashboard_filters
    from .views import _apply_district_filter

    qs = apply_project_scope(master_base_qs(), request)
    project_id = (request.GET.get("id") or "").strip()
    if project_id:
        try:
            qs = qs.filter(pk=int(project_id))
        except (TypeError, ValueError):
            qs = qs.none()
    # Before the chips, so their counts describe the projects opened from the dashboard.
    qs = apply_dashboard_filters(qs, request)
    chip_qs = qs
    district = (request.GET.get("district") or "").strip()
    if district:
        qs = _apply_district_filter(qs, district)
    return chip_qs, _search_master(qs, request)


def _matched_rows(qs, filters, request):
    """(sl_no, pk) of the rows whose serialized values pass the column filters."""
    # Match on serialized values (same as before), but only annotate the
    # columns the filters/sort need; full rows are built for one page only.
    needed = _needed_annotations([*filters, request.GET.get("sort") or ""])
    scan = _sort_master(_annotate_latest_subset(qs, only=needed), request)
    return [
        (index + 1, row.pk)
        for index, row in enumerate(scan)
        if _matches(_serialize_master(row, request=request), filters)
    ]


def register_view_filter(request, view):
    """Q for the rows the register lists under ``view``, its own query parameters."""
    params = QueryDict(mutable=True)
    for key in REGISTER_VIEW_PARAMS:
        if view.get(key):
            params[key] = str(view[key])
    register = copy(request)
    register.GET = params
    _chip_qs, qs = _register_querysets(register)
    filters = _parse_filters(register)
    if filters:
        return Q(pk__in=[pk for _, pk in _matched_rows(qs, filters, register)])
    return Q(pk__in=qs.values("pk"))


@csrf_exempt
@require_GET
def project_master_list(request):
    from .scheme_dashboard import dashboard_filter_labels, dashboard_summary

    chip_qs, qs = _register_querysets(request)
    filters = _parse_filters(request)

    facet = (request.GET.get("facet") or "").strip()
    if facet:
        if facet not in FILTER_KEYS:
            return JsonResponse({"error": "Unknown filter column."}, status=400)
        # Excel-style: options respect every other column filter, not this one.
        others = {key: values for key, values in filters.items() if key != facet}
        scan = _annotate_latest_subset(
            qs, only=_needed_annotations([*others, facet])
        )
        values = set()
        for row in scan:
            data = _serialize_master(row, request=request)
            if _matches(data, others):
                values.add(str(data.get(facet, "")))
        return JsonResponse({"facet": facet, "values": sorted(values, key=str.lower)})

    try:
        limit = parse_int(request.GET.get("limit")) or 50
    except (TypeError, ValueError):
        limit = 50
    try:
        offset = parse_int(request.GET.get("offset")) or 0
    except (TypeError, ValueError):
        offset = 0
    limit = min(max(limit, 1), 200)
    offset = max(offset, 0)
    summary_qs = qs
    if filters:
        matched = _matched_rows(qs, filters, request)
        total = len(matched)
        summary_qs = qs.filter(pk__in=[pk for _, pk in matched])
        page_ids = matched[offset : offset + limit]
        by_id = {
            row.pk: row
            for row in _annotate_latest_subset(
                qs.filter(pk__in=[pk for _, pk in page_ids])
            )
        }
        page = [
            _serialize_master(by_id[pk], sl_no=sl_no, request=request)
            for sl_no, pk in page_ids
            if pk in by_id
        ]
    else:
        total = qs.count()
        page_rows = _sort_master(_annotate_latest_subset(qs), request)[
            offset : offset + limit
        ]
        page = [
            _serialize_master(row, sl_no=offset + index + 1, request=request)
            for index, row in enumerate(page_rows)
        ]
    districts = [
        {"name": row["district__name_en"] or "Unassigned", "count": row["count"]}
        for row in chip_qs.values("district__name_en")
        .annotate(count=Count("pk"))
        .order_by("district__name_en")
    ]
    dashboard_filters = dashboard_filter_labels(request)
    return JsonResponse(
        {
            "count": total,
            "limit": limit,
            "offset": offset,
            "districts": districts,
            "dashboard_filters": dashboard_filters,
            "dashboard_summary": (
                dashboard_summary(summary_qs) if dashboard_filters else None
            ),
            "projects": page,
        }
    )
