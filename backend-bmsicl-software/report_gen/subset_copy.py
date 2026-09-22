"""Copy rg_projects (and grid-related child tables) into lifecycle subset tables.

Each subset row uses project_id = rg_projects.id. Existing subset rows are left
alone so a re-run does not duplicate. Tables with no source columns on the
register (PPR, DPR, BOQ, technical approval/sanction/revision) are skipped.
"""

from decimal import Decimal

from .parser import parse_date, parse_number
from .services import CR_TO_RUPEES

BATCH = 500

_MODEL_NAMES = (
    "Project",
    "Contract",
    "ProjectProgression",
    "ProgressSnapshot",
    "ProgressionPhoto",
    "FinancialReport",
    "AdministrativeApproval",
    "AdministrativeRevision",
    "TenderDetail",
    "ProjectAgreement",
    "SupplementaryDetail",
    "PhysicalProgress",
    "FinancialProgress",
    "ProjectMilestone",
    "ProjectBill",
    "ProjectBillPayment",
)


def _models(apps=None):
    if apps is None:
        from report_gen import models as module

        return {name: getattr(module, name) for name in _MODEL_NAMES}
    found = {}
    for name in _MODEL_NAMES:
        try:
            found[name] = apps.get_model("report_gen", name)
        except LookupError:
            # Historical migration state (0032) runs this before later
            # models such as ProjectAgreement (0049) exist.
            continue
    return found


def _text(value):
    return (value or "").strip()


def _file_name(field):
    return getattr(field, "name", "") or ""


def _rupees(rupees, raw):
    if rupees is not None:
        return Decimal(rupees)
    amount, _ = parse_number(raw or "")
    return amount * CR_TO_RUPEES if amount is not None else None


def _months(raw):
    amount, _ = parse_number(raw or "")
    if amount is None:
        return None
    return int(amount)


def _loa_choice(note):
    text = _text(note).lower()
    if text in {"yes", "y"}:
        return "Yes"
    if text in {"no", "n"}:
        return "No"
    return ""


def _flush(model, batch):
    if not batch:
        return
    model.objects.bulk_create(batch)
    batch.clear()


def _add(model, batch, obj):
    batch.append(obj)
    if len(batch) >= BATCH:
        _flush(model, batch)


def _project_ids(model):
    return set(model.objects.values_list("project_id", flat=True))


def fill_lifecycle_subset_tables(apps=None):
    m = _models(apps)
    Project = m["Project"]
    counts = {
        "administrative_approvals": 0,
        "administrative_revisions": 0,
        "tender_details": 0,
        "project_agreements": 0,
        "supplementary_details": 0,
        "physical_progress": 0,
        "financial_progress": 0,
        "project_milestones": 0,
        "project_bills": 0,
        "project_bill_payments": 0,
    }

    Agreement = m.get("ProjectAgreement")
    have_aa = _project_ids(m["AdministrativeApproval"])
    have_rev = _project_ids(m["AdministrativeRevision"])
    have_tender = _project_ids(m["TenderDetail"])
    have_agreement = _project_ids(Agreement) if Agreement else set()
    have_supp = _project_ids(m["SupplementaryDetail"])
    have_phys = _project_ids(m["PhysicalProgress"])
    have_fin = _project_ids(m["FinancialProgress"])
    have_ms = _project_ids(m["ProjectMilestone"])
    have_bill = _project_ids(m["ProjectBill"])

    contracts = {}
    for row in (
        m["Contract"].objects.filter(is_active=True).order_by("-is_active", "id")
    ):
        contracts.setdefault(row.project_id, row)

    aa_batch, rev_batch, tender_batch, agreement_batch, supp_batch = (
        [],
        [],
        [],
        [],
        [],
    )
    for project in Project.objects.all().iterator(chunk_size=BATCH):
        pid = project.pk
        contract = contracts.get(pid)

        if pid not in have_aa:
            amount = _rupees(project.aa_amount_rupees, project.aa_amount_raw)
            remarks = _text(project.aa_amount_comments)
            if amount is not None or remarks or _text(project.aa_amount_raw):
                _add(
                    m["AdministrativeApproval"],
                    aa_batch,
                    m["AdministrativeApproval"](
                        project_id=pid,
                        amount=amount,
                        remarks=remarks,
                    ),
                )
                counts["administrative_approvals"] += 1
                have_aa.add(pid)

        if pid not in have_rev:
            amount = _rupees(
                project.revised_aa_amount_rupees, project.revised_aa_amount_raw
            )
            remarks = _text(project.revised_aa_comments)
            letter_date = project.aa_amount_revision_date
            if (
                amount is not None
                or remarks
                or letter_date
                or _text(project.revised_aa_amount_raw)
            ):
                _add(
                    m["AdministrativeRevision"],
                    rev_batch,
                    m["AdministrativeRevision"](
                        project_id=pid,
                        revised_amount=amount,
                        letter_date=letter_date,
                        remarks=remarks,
                    ),
                )
                counts["administrative_revisions"] += 1
                have_rev.add(pid)

        if pid not in have_tender:
            tender = _tender_from_project(
                m, project, contract, include_agreement=Agreement is None
            )
            if tender is not None:
                _add(m["TenderDetail"], tender_batch, tender)
                counts["tender_details"] += 1
                have_tender.add(pid)

        if Agreement is not None and pid not in have_agreement:
            agreement = _agreement_from_project(m, project, contract)
            if agreement is not None:
                _add(Agreement, agreement_batch, agreement)
                counts["project_agreements"] += 1
                have_agreement.add(pid)

        if pid not in have_supp:
            expected = project.expected_completion_date or parse_date(
                project.expected_completion_raw
            )
            if expected is not None or _text(project.expected_completion_raw):
                _add(
                    m["SupplementaryDetail"],
                    supp_batch,
                    m["SupplementaryDetail"](
                        project_id=pid, expected_completion=expected
                    ),
                )
                counts["supplementary_details"] += 1
                have_supp.add(pid)

    _flush(m["AdministrativeApproval"], aa_batch)
    _flush(m["AdministrativeRevision"], rev_batch)
    _flush(m["TenderDetail"], tender_batch)
    if Agreement is not None:
        _flush(Agreement, agreement_batch)
    _flush(m["SupplementaryDetail"], supp_batch)

    photos = {}
    for photo in m["ProgressionPhoto"].objects.order_by("sort_order", "id"):
        photos.setdefault(photo.progression_id, _file_name(photo.image))

    skip_phys, skip_fin, skip_ms = have_phys, have_fin, have_ms
    phys_batch, fin_batch, ms_batch = [], [], []
    progressed = set()
    for row in m["ProjectProgression"].objects.order_by(
        "project_id", "-report_date", "-id"
    ).iterator(chunk_size=BATCH):
        progressed.add(row.project_id)
        added = _add_progress_rows(
            m,
            phys_batch,
            fin_batch,
            ms_batch,
            project_id=row.project_id,
            report_date=row.report_date,
            physical_pct=row.physical_pct,
            financial_pct=row.financial_pct,
            remarks=_text(row.status_text) or _text(row.comments),
            update_remarks=_text(row.comments),
            work_details=_text(row.status_text),
            expenditure=row.amount_spent_rupees,
            photo_name=photos.get(row.id, ""),
            skip_phys=skip_phys,
            skip_fin=skip_fin,
            skip_ms=skip_ms,
        )
        counts["physical_progress"] += added["physical_progress"]
        counts["financial_progress"] += added["financial_progress"]
        counts["project_milestones"] += added["project_milestones"]

    for row in m["ProgressSnapshot"].objects.order_by(
        "project_id", "-as_on_date", "-id"
    ).iterator(chunk_size=BATCH):
        if row.project_id in progressed:
            continue
        added = _add_progress_rows(
            m,
            phys_batch,
            fin_batch,
            ms_batch,
            project_id=row.project_id,
            report_date=row.as_on_date,
            physical_pct=row.physical_pct,
            financial_pct=row.financial_pct,
            remarks=_text(row.current_status_text) or _text(row.remarks_text),
            update_remarks=_text(row.remarks_text),
            work_details=_text(row.current_status_text),
            expenditure=None,
            photo_name="",
            skip_phys=skip_phys,
            skip_fin=skip_fin,
            skip_ms=skip_ms,
        )
        counts["physical_progress"] += added["physical_progress"]
        counts["financial_progress"] += added["financial_progress"]
        counts["project_milestones"] += added["project_milestones"]

    _flush(m["PhysicalProgress"], phys_batch)
    _flush(m["FinancialProgress"], fin_batch)
    _flush(m["ProjectMilestone"], ms_batch)

    skip_bill = have_bill
    bill_batch = []
    created_bills = []
    for row in (
        m["FinancialReport"].objects.exclude(project_id=None).order_by("id")
    ):
        if row.project_id in skip_bill:
            continue
        bill = m["ProjectBill"](
            project_id=row.project_id,
            amount_submitted_hq=row.bill_amount_hq_rupees,
            ra_bill_date=row.bill_date,
            submitted_date=row.bill_submitted_date,
            attachment=_file_name(row.bill_proof),
        )
        bill_batch.append((bill, row))
        if len(bill_batch) >= BATCH:
            created_bills.extend(_flush_bills(m, bill_batch))
    created_bills.extend(_flush_bills(m, bill_batch))
    counts["project_bills"] = len(created_bills)

    pay_batch = []
    for bill, report in created_bills:
        if not report.bill_reimbursed_date and report.bill_amount_hq_rupees is None:
            continue
        if not report.bill_reimbursed_date:
            continue
        _add(
            m["ProjectBillPayment"],
            pay_batch,
            m["ProjectBillPayment"](
                project_id=bill.project_id,
                bill_id=bill.id,
                amount_paid=report.bill_amount_hq_rupees,
                payment_date=report.bill_reimbursed_date,
            ),
        )
        counts["project_bill_payments"] += 1
    _flush(m["ProjectBillPayment"], pay_batch)
    return counts


def _flush_bills(m, batch):
    if not batch:
        return []
    bills = [item[0] for item in batch]
    reports = [item[1] for item in batch]
    created = m["ProjectBill"].objects.bulk_create(bills)
    batch.clear()
    return list(zip(created, reports))


def _tender_from_project(m, project, contract, include_agreement=False):
    nit_publish = parse_date(project.nit_publish_date_raw)
    tec = parse_date(project.tec_completed_raw)
    financial = parse_date(project.financial_complete_raw)
    loa_date = parse_date(project.loa_issued_raw)
    loa_choice = _loa_choice(project.loa_issued_note)
    loa_file = _file_name(project.loa_issued_file)
    agreement_fields = _agreement_field_values(project, contract) if include_agreement else {}
    if not any(
        (
            nit_publish,
            _text(project.nit_publish_comment),
            tec,
            _text(project.tec_completed_comment),
            financial,
            _text(project.financial_complete_comment),
            loa_date,
            loa_choice,
            loa_file,
            _text(project.nit_publish_date_raw),
            _text(project.loa_issued_raw),
            *agreement_fields.values(),
        )
    ):
        return None
    return m["TenderDetail"](
        project_id=project.pk,
        nit_publish_date=nit_publish,
        nit_remarks=_text(project.nit_publish_comment),
        technical_evaluation_completed=tec,
        tender_evaluation_remarks=_text(project.tec_completed_comment),
        financial_bid_completed=financial,
        financial_bid_remarks=_text(project.financial_complete_comment),
        loa_issued=loa_choice,
        loa_issue_date=loa_date,
        loa_attachment=loa_file,
        **agreement_fields,
    )


def _agreement_field_values(project, contract):
    duration = _months(project.duration_tentative_raw) or _months(
        project.duration_actual_raw
    )
    agency_id = None
    agreement_amount = None
    agreement_date = None
    work_order_date = None
    start_date = None
    completion_date = None
    if contract is not None:
        agency_id = contract.agency_id
        agreement_amount = _rupees(
            contract.agreement_amount_rupees, contract.agreement_amount_raw
        )
        agreement_date = parse_date(contract.agreement_date_raw)
        work_order_date = parse_date(contract.work_order_date_raw)
        start_date = contract.start_date or parse_date(contract.start_date_raw)
        completion_date = contract.scheduled_completion_date or parse_date(
            contract.scheduled_completion_raw
        )
    if not any(
        (
            agency_id,
            agreement_amount is not None,
            agreement_date,
            work_order_date,
            start_date,
            completion_date,
            duration,
            _text(getattr(contract, "agreement_amount_raw", "") if contract else ""),
            _text(getattr(contract, "start_date_raw", "") if contract else ""),
        )
    ):
        return {}
    return {
        "agency_id": agency_id,
        "agreement_date": agreement_date,
        "agreement_amount": agreement_amount,
        "work_order_date": work_order_date,
        "start_date": start_date,
        "duration_months": duration,
        "completion_date": completion_date,
    }


def _agreement_from_project(m, project, contract):
    values = _agreement_field_values(project, contract)
    if not values:
        return None
    return m["ProjectAgreement"](
        project_id=project.pk,
        source="subset_copy",
        **values,
    )


def _add_progress_rows(
    m,
    phys_batch,
    fin_batch,
    ms_batch,
    *,
    project_id,
    report_date,
    physical_pct,
    financial_pct,
    remarks,
    update_remarks,
    work_details,
    expenditure,
    photo_name,
    skip_phys,
    skip_fin,
    skip_ms,
):
    added = {
        "physical_progress": 0,
        "financial_progress": 0,
        "project_milestones": 0,
    }
    if project_id not in skip_phys and (
        physical_pct is not None or remarks or photo_name
    ):
        row = m["PhysicalProgress"](
            project_id=project_id,
            report_date=report_date,
            physical_pct=physical_pct,
            remarks=remarks,
            update_remarks=update_remarks,
            photo=photo_name,
        )
        _add(m["PhysicalProgress"], phys_batch, row)
        added["physical_progress"] = 1
    if project_id not in skip_fin and (financial_pct is not None or remarks):
        row = m["FinancialProgress"](
            project_id=project_id,
            report_date=report_date,
            financial_pct=financial_pct,
            remarks=remarks,
            update_remarks=update_remarks,
        )
        _add(m["FinancialProgress"], fin_batch, row)
        added["financial_progress"] = 1
    if project_id not in skip_ms and (
        physical_pct is not None
        or financial_pct is not None
        or work_details
        or expenditure is not None
    ):
        row = m["ProjectMilestone"](
            project_id=project_id,
            as_on_date=report_date,
            work_details=work_details,
            physical_pct=physical_pct,
            financial_pct=financial_pct,
            expenditure_amount=expenditure,
        )
        _add(m["ProjectMilestone"], ms_batch, row)
        added["project_milestones"] = 1
    return added
