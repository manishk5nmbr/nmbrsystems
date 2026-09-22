from calendar import monthrange
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import re

from django.db import transaction
from django.utils import timezone

from .models import (
    FinancialProjection,
    ProjectAgreement,
    Contract,
    Project,
    ProjectMilestone,
    SupplementaryDetail,
)

MONEY_STEP = Decimal("0.01")


def add_months(value: date, months: int) -> date:
    month_index = value.month - 1 + months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    day = min(value.day, monthrange(year, month)[1])
    return date(year, month, day)


def projection_dates(agreement: ProjectAgreement) -> list[date]:
    """Month-end projection schedule from project start date through duration/completion."""
    if (
        not agreement.start_date
        or not agreement.duration_months
        or agreement.duration_months < 1
    ):
        return []
    duration_end = add_months(agreement.start_date, agreement.duration_months)
    effective_end = max(
        [value for value in (duration_end, agreement.completion_date) if value]
    )
    extension = (
        SupplementaryDetail.objects.filter(project_id=agreement.project_id)
        .order_by("-extension_till", "-expected_completion", "-id")
        .values_list("extension_till", "expected_completion")
        .first()
    )
    if extension:
        revised_end = extension[0] or extension[1]
        if revised_end:
            effective_end = max(effective_end, revised_end)

    dates: list[date] = []
    month = 1
    while True:
        as_on = add_months(agreement.start_date, month)
        if as_on > effective_end:
            break
        dates.append(as_on)
        month += 1
    if not dates or dates[-1] < effective_end:
        dates.append(effective_end)
    return dates


def _monthly_actuals(project_id: int, dates: list[date]) -> dict[date, Decimal]:
    reports = list(
        ProjectMilestone.objects.filter(
            project_id=project_id,
            as_on_date__lte=dates[-1],
            expenditure_amount__isnull=False,
        ).order_by("as_on_date", "id")
    )
    actuals: dict[date, Decimal] = {}
    previous_cumulative = Decimal("0")
    report_index = 0
    latest_cumulative = Decimal("0")
    today = timezone.localdate()
    for as_on in dates:
        if as_on > today:
            continue
        while (
            report_index < len(reports) and reports[report_index].as_on_date <= as_on
        ):
            latest_cumulative = reports[report_index].expenditure_amount
            report_index += 1
        actuals[as_on] = max(latest_cumulative - previous_cumulative, Decimal("0"))
        previous_cumulative = latest_cumulative
    return actuals


@transaction.atomic
def recalculate_agreement_projection(agreement_id: int) -> int:
    agreement = (
        ProjectAgreement.objects.select_for_update().filter(pk=agreement_id).first()
    )
    if not agreement:
        return 0
    dates = projection_dates(agreement)
    if not dates or agreement.agreement_amount is None:
        FinancialProjection.objects.filter(project_id=agreement.project_id).delete()
        return 0

    actuals = _monthly_actuals(agreement.project_id, dates)
    remaining = max(agreement.agreement_amount, Decimal("0"))
    remaining_months = len(dates)
    values = []
    for as_on in dates:
        assumed = (
            (remaining / remaining_months).quantize(MONEY_STEP, ROUND_HALF_UP)
            if remaining_months
            else Decimal("0")
        )
        actual = actuals.get(as_on)
        difference = (assumed - actual) if actual is not None else None
        values.append((as_on, assumed, actual, difference))
        remaining = max(
            remaining - (actual if actual is not None else assumed),
            Decimal("0"),
        )
        remaining_months -= 1

    existing = {
        row.as_on_date: row
        for row in FinancialProjection.objects.filter(
            project_id=agreement.project_id, as_on_date__in=dates
        )
    }
    creates = []
    updates = []
    for as_on, assumed, actual, difference in values:
        row = existing.get(as_on)
        if row:
            row.agreement = agreement
            row.assumed_expenditure_amount = assumed
            row.actual_expenditure_amount = actual
            row.difference_amount = difference
            updates.append(row)
        else:
            creates.append(
                FinancialProjection(
                    project_id=agreement.project_id,
                    agreement=agreement,
                    as_on_date=as_on,
                    assumed_expenditure_amount=assumed,
                    actual_expenditure_amount=actual,
                    difference_amount=difference,
                )
            )
    FinancialProjection.objects.bulk_create(creates)
    if updates:
        FinancialProjection.objects.bulk_update(
            updates,
            [
                "agreement",
                "assumed_expenditure_amount",
                "actual_expenditure_amount",
                "difference_amount",
                "updated_on",
            ],
        )
    # Schedule is derived from start date; drop any months that no longer belong.
    FinancialProjection.objects.filter(project_id=agreement.project_id).exclude(
        as_on_date__in=dates
    ).delete()
    return len(values)


def recalculate_project_projections(project_id: int) -> int:
    return sum(
        recalculate_agreement_projection(agreement_id)
        for agreement_id in ProjectAgreement.objects.filter(
            project_id=project_id
        ).values_list("id", flat=True)
    )


def _parse_contract_date(raw) -> date | None:
    from core_app.view_helpers import parse_date_value

    if not raw:
        return None
    try:
        return parse_date_value(raw)
    except ValueError:
        return None


def sync_import_agreement(project_id: int) -> ProjectAgreement | None:
    project = Project.objects.filter(pk=project_id).first()
    contract = (
        Contract.objects.filter(project_id=project_id, is_active=True)
        .order_by("-id")
        .first()
    )
    if not project or not contract:
        return None

    agreement_date = _parse_contract_date(contract.agreement_date_raw)
    start_date = contract.start_date or _parse_contract_date(
        getattr(contract, "start_date_raw", None)
    )
    duration_match = re.search(r"\d+", project.duration_tentative_raw or "")
    duration = int(duration_match.group()) if duration_match else None
    amount = contract.agreement_amount_rupees
    agreement = (
        ProjectAgreement.objects.filter(
            project_id=project_id, source__in=["import", "tender_migration"]
        )
        .order_by("-id")
        .first()
    )
    if not agreement:
        agreement = ProjectAgreement(project_id=project_id, source="import")
    agreement.agency_id = contract.agency_id
    agreement.agreement_date = agreement_date
    agreement.agreement_amount = amount
    agreement.start_date = start_date
    agreement.duration_months = duration
    agreement.completion_date = (
        contract.scheduled_completion_date or project.expected_completion_date
    )
    agreement.save()
    # Schedule is driven by start date + duration; recalculate whenever agreement syncs.
    recalculate_agreement_projection(agreement.id)
    return agreement
