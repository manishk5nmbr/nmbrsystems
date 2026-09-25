"""Move the old register data into the lifecycle tables, then drop the old tables.

Dropped tables: rg_contracts, rg_progress_snapshots, rg_project_progressions,
rg_progression_photos, rg_progression_files, rg_financial_reports,
rg_financial_forecasts. Dropped columns: the old stage columns on rg_projects
(aa_*, revised_aa_*, nit_*, tec_*, financial_complete_*, loa_issued_*,
duration_*, expected_completion_*, blocker).

Before anything is dropped, every value that has a home in the lifecycle
tables is copied there:
  rg_projects AA / revised AA   -> rg_administrative_approvals / _revisions
  rg_projects NIT/TEC/FB/LoA     -> rg_tender_details (incl. the LoA file)
  rg_projects expected completion-> rg_supplementary_details
  rg_contracts                   -> rg_project_agreements (agency, amount, dates,
                                    notes, comments, duration)
  rg_contracts revised amount    -> rg_technical_revisions
  progressions + snapshots       -> rg_physical_progress, rg_financial_progress,
                                    rg_project_milestones (amount spent)
  rg_progression_photos          -> rg_physical_progress_photos
  rg_financial_reports           -> rg_project_bills (+ _bill_payments)
  rg_financial_forecasts spend   -> rg_project_milestones
Existing lifecycle rows are never overwritten: a copied value only fills a blank
field or a missing row. Presentation presets that picked progression photos are
pointed at the new photo rows. The copy is verified before the drop; a gap
raises and the whole migration rolls back.

Not carried over (no lifecycle column): progression files, group-level bills
with no project, forecast fund requirements, contract is_package, snapshot
blocker. Reverse recreates the tables and columns empty.
"""

from datetime import date
from decimal import Decimal

from django.db import migrations, models
from django.db.models import F

CR_TO_RUPEES = Decimal("10000000")
BATCH = 500

LEGACY_PROJECT_FIELDS = (
    "aa_amount_rupees",
    "aa_unit_as_entered",
    "aa_amount_raw",
    "aa_amount_comments",
    "revised_aa_amount_rupees",
    "revised_aa_amount_raw",
    "aa_amount_revision_date",
    "revised_aa_comments",
    "nit_publish_date_raw",
    "nit_publish_comment",
    "tec_completed_raw",
    "tec_completed_comment",
    "financial_complete_raw",
    "financial_complete_comment",
    "loa_issued_raw",
    "loa_issued_file",
    "loa_issued_file_name",
    "loa_issued_note",
    "duration_tentative_raw",
    "duration_actual_raw",
    "blocker",
    "expected_completion_date",
    "expected_completion_raw",
)

# --- helpers -----------------------------------------------------------------


def _empty(value):
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if hasattr(value, "name") and not isinstance(value, (str, bytes)):
        return not (value.name or "")
    return False


def _text(value):
    return (value or "").strip()


def _file_name(field):
    return getattr(field, "name", "") or ""


def _parse_date(raw):
    from report_gen.parser import parse_date

    if isinstance(raw, date):
        return raw
    text = _text(raw)
    if not text:
        return None
    try:
        return parse_date(text)
    except (TypeError, ValueError):
        return None


def _rupees(rupees, raw):
    from report_gen.parser import parse_number

    if rupees is not None:
        return Decimal(rupees)
    amount, _ = parse_number(raw or "")
    return amount * CR_TO_RUPEES if amount is not None else None


def _months(raw):
    from report_gen.parser import parse_number

    amount, _ = parse_number(raw or "")
    if amount is None or amount < 1:
        return None
    return int(amount)


def _with_note(remarks, label, raw, parsed):
    """Keep raw text that did not parse (e.g. "In process") in the remarks."""
    text = _text(raw)
    if not text or parsed is not None:
        return _text(remarks)
    note = f"{label} (as entered): {text}"
    return f"{_text(remarks)}\n{note}".strip()


def _loa_choice(note, loa_date):
    text = _text(note).lower()
    if loa_date or text in {"yes", "y"}:
        return "Yes"
    if text in {"no", "n"}:
        return "No"
    return ""


def _latest_by_project(model, *order):
    """project_id -> latest row, ordered like the master grid (nulls last)."""
    resolved = [
        F(item[1:]).desc(nulls_last=True) if item.startswith("-") else item
        for item in order
    ]
    found = {}
    for row in model.objects.order_by("project_id", *resolved).iterator(
        chunk_size=BATCH
    ):
        found.setdefault(row.project_id, row)
    return found


def _fill_blanks(row, values):
    """Set only the fields that are blank on row; return the names changed."""
    changed = []
    for name, value in values.items():
        if _empty(value):
            continue
        if _empty(getattr(row, name)):
            setattr(row, name, value)
            changed.append(name)
    return changed


def _save_changed(row, changed):
    if changed:
        row.save(update_fields=[*changed, "updated_on"])


# --- forward -------------------------------------------------------------------


def _copy_project_columns(apps):
    """old stage columns on rg_projects -> lifecycle tables."""
    Project = apps.get_model("report_gen", "Project")
    AdministrativeApproval = apps.get_model("report_gen", "AdministrativeApproval")
    AdministrativeRevision = apps.get_model("report_gen", "AdministrativeRevision")
    TenderDetail = apps.get_model("report_gen", "TenderDetail")
    SupplementaryDetail = apps.get_model("report_gen", "SupplementaryDetail")

    approvals = _latest_by_project(AdministrativeApproval, "-approval_date", "-id")
    revisions = _latest_by_project(AdministrativeRevision, "-letter_date", "-id")
    tenders = _latest_by_project(TenderDetail, "-nit_publish_date", "-id")
    supplementaries = _latest_by_project(SupplementaryDetail, "-letter_date", "-id")
    has_loa_file = set(
        TenderDetail.objects.exclude(loa_attachment="").values_list(
            "project_id", flat=True
        )
    )

    for project in Project.objects.all().iterator(chunk_size=BATCH):
        pid = project.pk

        amount = _rupees(project.aa_amount_rupees, project.aa_amount_raw)
        aa = {
            "amount": amount,
            "remarks": _with_note(
                project.aa_amount_comments, "A.A. amount", project.aa_amount_raw, amount
            ),
        }
        if any(not _empty(v) for v in aa.values()):
            row = approvals.get(pid)
            if row is None:
                approvals[pid] = AdministrativeApproval.objects.create(
                    project_id=pid, **aa
                )
            else:
                _save_changed(row, _fill_blanks(row, aa))

        revised = _rupees(
            project.revised_aa_amount_rupees, project.revised_aa_amount_raw
        )
        revision = {
            "revised_amount": revised,
            "letter_date": project.aa_amount_revision_date,
            "remarks": _with_note(
                project.revised_aa_comments,
                "Revised A.A. amount",
                project.revised_aa_amount_raw,
                revised,
            ),
        }
        if any(not _empty(v) for v in revision.values()):
            row = revisions.get(pid)
            if row is None:
                revisions[pid] = AdministrativeRevision.objects.create(
                    project_id=pid, **revision
                )
            else:
                _save_changed(row, _fill_blanks(row, revision))

        loa_date = _parse_date(project.loa_issued_raw)
        nit_date = _parse_date(project.nit_publish_date_raw)
        tec_date = _parse_date(project.tec_completed_raw)
        fin_date = _parse_date(project.financial_complete_raw)
        tender = {
            "nit_publish_date": nit_date,
            "nit_remarks": _with_note(
                project.nit_publish_comment,
                "NIT publish",
                project.nit_publish_date_raw,
                nit_date,
            ),
            "technical_evaluation_completed": tec_date,
            "tender_evaluation_remarks": _with_note(
                project.tec_completed_comment,
                "TEC completed",
                project.tec_completed_raw,
                tec_date,
            ),
            "financial_bid_completed": fin_date,
            "financial_bid_remarks": _with_note(
                _with_note(
                    project.financial_complete_comment,
                    "Financial bid",
                    project.financial_complete_raw,
                    fin_date,
                ),
                "LoA",
                project.loa_issued_raw if not _loa_choice(
                    project.loa_issued_raw, loa_date
                ) else "",
                loa_date,
            ),
            "loa_issued": _loa_choice(
                project.loa_issued_note or project.loa_issued_raw, loa_date
            ),
            "loa_issue_date": loa_date,
        }
        loa_file = _file_name(project.loa_issued_file)
        if loa_file and pid not in has_loa_file:
            tender["loa_attachment"] = loa_file
            tender["loa_attachment_name"] = (
                _text(project.loa_issued_file_name) or loa_file.rsplit("/", 1)[-1]
            )[:255]
        if any(not _empty(v) for v in tender.values()):
            row = tenders.get(pid)
            if row is None:
                tenders[pid] = TenderDetail.objects.create(project_id=pid, **tender)
            else:
                _save_changed(row, _fill_blanks(row, tender))
            if "loa_attachment" in tender:
                has_loa_file.add(pid)

        expected = project.expected_completion_date or _parse_date(
            project.expected_completion_raw
        )
        if expected:
            row = supplementaries.get(pid)
            if row is None:
                supplementaries[pid] = SupplementaryDetail.objects.create(
                    project_id=pid, expected_completion=expected
                )
            else:
                _save_changed(row, _fill_blanks(row, {"expected_completion": expected}))


def _copy_contracts(apps):
    """rg_contracts (+ project duration) -> rg_project_agreements."""
    Project = apps.get_model("report_gen", "Project")
    Contract = apps.get_model("report_gen", "Contract")
    ProjectAgreement = apps.get_model("report_gen", "ProjectAgreement")
    TechnicalRevision = apps.get_model("report_gen", "TechnicalRevision")

    agreements = _latest_by_project(ProjectAgreement, "-agreement_date", "-id")
    tech_revisions = _latest_by_project(TechnicalRevision, "-letter_date", "-id")
    contracts = {}
    for contract in Contract.objects.order_by("project_id", "-is_active", "-id"):
        contracts.setdefault(contract.project_id, contract)
    durations = {
        pid: _months(tentative) or _months(actual)
        for pid, tentative, actual in Project.objects.values_list(
            "pk", "duration_tentative_raw", "duration_actual_raw"
        )
    }

    for pid in set(contracts) | {pid for pid, value in durations.items() if value}:
        contract = contracts.get(pid)
        values = {"duration_months": durations.get(pid)}
        if contract is not None:
            values.update(
                {
                    "agency_id": contract.agency_id,
                    "agreement_amount": _rupees(
                        contract.agreement_amount_rupees,
                        contract.agreement_amount_raw,
                    ),
                    "agreement_date": _parse_date(contract.agreement_date_raw),
                    "work_order_date": _parse_date(contract.work_order_date_raw),
                    "start_date": contract.start_date
                    or _parse_date(contract.start_date_raw),
                    "completion_date": contract.scheduled_completion_date
                    or _parse_date(contract.scheduled_completion_raw),
                    "agency_notes": _text(contract.agency_notes),
                    "agreement_amount_comments": _text(
                        contract.agreement_amount_comments
                    ),
                }
            )
        if all(_empty(v) for v in values.values()):
            continue
        row = agreements.get(pid)
        if row is None:
            agreements[pid] = ProjectAgreement.objects.create(
                project_id=pid, source="contract_migration", **values
            )
        else:
            _save_changed(row, _fill_blanks(row, values))

        if contract is not None:
            revised = _rupees(
                contract.revised_amount_rupees, contract.revised_amount_raw
            )
            if revised is not None:
                row = tech_revisions.get(pid)
                if row is None:
                    tech_revisions[pid] = TechnicalRevision.objects.create(
                        project_id=pid, revised_amount=revised
                    )
                else:
                    _save_changed(row, _fill_blanks(row, {"revised_amount": revised}))


def _copy_progress(apps):
    """progressions + snapshots (+ photos) -> physical / financial progress.

    Returns {old ProgressionPhoto id: new PhysicalProgressPhoto id}.
    """
    ProjectProgression = apps.get_model("report_gen", "ProjectProgression")
    ProgressSnapshot = apps.get_model("report_gen", "ProgressSnapshot")
    ProgressionPhoto = apps.get_model("report_gen", "ProgressionPhoto")
    PhysicalProgress = apps.get_model("report_gen", "PhysicalProgress")
    PhysicalProgressPhoto = apps.get_model("report_gen", "PhysicalProgressPhoto")
    FinancialProgress = apps.get_model("report_gen", "FinancialProgress")
    ProjectMilestone = apps.get_model("report_gen", "ProjectMilestone")

    physical = {}
    for row in PhysicalProgress.objects.order_by("project_id", "report_date", "-id"):
        physical.setdefault((row.project_id, row.report_date), row)
    financial = {}
    for row in FinancialProgress.objects.order_by("project_id", "report_date", "-id"):
        financial.setdefault((row.project_id, row.report_date), row)
    milestones = {}
    for row in ProjectMilestone.objects.order_by("project_id", "as_on_date", "-id"):
        milestones.setdefault((row.project_id, row.as_on_date), row)

    entries = []
    covered = set()
    for row in ProjectProgression.objects.order_by("project_id", "report_date", "id"):
        covered.add((row.project_id, row.report_date))
        entries.append(
            {
                "progression_id": row.pk,
                "project_id": row.project_id,
                "date": row.report_date,
                "physical_pct": row.physical_pct,
                "financial_pct": row.financial_pct,
                "status_text": _text(row.status_text),
                "comments": _text(row.comments),
                "spent": row.amount_spent_rupees,
                "created_by_id": row.created_by_id,
            }
        )
    for row in ProgressSnapshot.objects.order_by("project_id", "as_on_date", "id"):
        key = (row.project_id, row.as_on_date)
        if key in covered:
            continue
        covered.add(key)
        entries.append(
            {
                "progression_id": None,
                "project_id": row.project_id,
                "date": row.as_on_date,
                "physical_pct": row.physical_pct,
                "financial_pct": row.financial_pct,
                "status_text": _text(row.current_status_text),
                "comments": _text(row.remarks_text),
                "spent": None,
                "created_by_id": None,
            }
        )

    photos_by_progression = {}
    for photo in ProgressionPhoto.objects.exclude(image="").order_by(
        "progression_id", "sort_order", "id"
    ):
        photos_by_progression.setdefault(photo.progression_id, []).append(photo)

    photo_map = {}
    for entry in entries:
        key = (entry["project_id"], entry["date"])
        photos = photos_by_progression.get(entry["progression_id"]) or []
        remarks = entry["status_text"] or entry["comments"]

        phys_values = {
            "physical_pct": entry["physical_pct"],
            "remarks": remarks,
            "update_remarks": entry["comments"],
        }
        progress = physical.get(key)
        if progress is None and (
            any(not _empty(v) for v in phys_values.values()) or photos
        ):
            progress = PhysicalProgress.objects.create(
                project_id=entry["project_id"],
                report_date=entry["date"],
                created_by_id=entry["created_by_id"],
                **phys_values,
            )
            physical[key] = progress
        elif progress is not None:
            _save_changed(progress, _fill_blanks(progress, phys_values))

        if photos:
            existing = {
                p.image.name: p.pk
                for p in PhysicalProgressPhoto.objects.filter(progress_id=progress.pk)
            }
            for photo in photos:
                name = _file_name(photo.image)
                if name in existing:
                    photo_map[photo.pk] = existing[name]
                    continue
                created = PhysicalProgressPhoto.objects.create(
                    progress_id=progress.pk,
                    image=name,
                    original_name=photo.original_name or "",
                    caption=photo.caption or "",
                    latitude=photo.latitude,
                    longitude=photo.longitude,
                    address=photo.address or "",
                    sort_order=photo.sort_order,
                )
                existing[name] = created.pk
                photo_map[photo.pk] = created.pk

        fin_values = {
            "financial_pct": entry["financial_pct"],
            "remarks": remarks,
            "update_remarks": entry["comments"],
        }
        if entry["financial_pct"] is not None or remarks:
            row = financial.get(key)
            if row is None:
                financial[key] = FinancialProgress.objects.create(
                    project_id=entry["project_id"],
                    report_date=entry["date"],
                    created_by_id=entry["created_by_id"],
                    **fin_values,
                )
            else:
                _save_changed(row, _fill_blanks(row, fin_values))

        spent = entry["spent"]
        if spent is not None and spent >= 0:
            values = {
                "expenditure_amount": spent,
                "physical_pct": entry["physical_pct"],
                "financial_pct": entry["financial_pct"],
                "work_details": entry["status_text"],
            }
            row = milestones.get(key)
            if row is None:
                milestones[key] = ProjectMilestone.objects.create(
                    project_id=entry["project_id"],
                    as_on_date=entry["date"],
                    created_by_id=entry["created_by_id"],
                    **values,
                )
            else:
                _save_changed(row, _fill_blanks(row, values))

    return photo_map, milestones


def _copy_finance(apps, milestones):
    """financial reports -> bills (+payments); forecast spend -> milestones."""
    FinancialReport = apps.get_model("report_gen", "FinancialReport")
    FinancialForecast = apps.get_model("report_gen", "FinancialForecast")
    ProjectBill = apps.get_model("report_gen", "ProjectBill")
    ProjectBillPayment = apps.get_model("report_gen", "ProjectBillPayment")
    ProjectMilestone = apps.get_model("report_gen", "ProjectMilestone")

    bills = {}
    for bill in ProjectBill.objects.order_by("project_id", "submitted_date", "-id"):
        bills.setdefault((bill.project_id, bill.submitted_date), bill)

    for report in FinancialReport.objects.exclude(project_id=None).order_by("id"):
        key = (report.project_id, report.bill_submitted_date)
        amount = _rupees(report.bill_amount_hq_rupees, report.bill_amount_hq_raw)
        values = {
            "amount_submitted_hq": amount,
            "ra_bill_date": report.bill_date,
            "attachment": _file_name(report.bill_proof),
            "attachment_name": _text(report.bill_proof_name)[:255],
            "remarks": _text(report.remarks),
        }
        bill = bills.get(key)
        if bill is None:
            bill = ProjectBill.objects.create(
                project_id=report.project_id,
                submitted_date=report.bill_submitted_date,
                created_by_id=report.created_by_id,
                **values,
            )
            bills[key] = bill
        else:
            _save_changed(bill, _fill_blanks(bill, values))
        if report.bill_reimbursed_date and not ProjectBillPayment.objects.filter(
            bill_id=bill.pk, payment_date=report.bill_reimbursed_date
        ).exists():
            ProjectBillPayment.objects.create(
                project_id=report.project_id,
                bill_id=bill.pk,
                ra_bill_number=bill.ra_bill_number or "",
                amount_paid=amount,
                payment_date=report.bill_reimbursed_date,
                created_by_id=report.created_by_id,
            )

    for forecast in FinancialForecast.objects.order_by("id"):
        spent = _rupees(forecast.expenditure_rupees, forecast.expenditure_raw)
        if spent is None or spent < 0:
            continue
        as_on = forecast.expenditure_as_of_month or forecast.fund_required_month
        key = (forecast.project_id, as_on)
        row = milestones.get(key)
        if row is None:
            milestones[key] = ProjectMilestone.objects.create(
                project_id=forecast.project_id,
                as_on_date=as_on,
                expenditure_amount=spent,
                created_by_id=forecast.created_by_id,
            )
        else:
            _save_changed(row, _fill_blanks(row, {"expenditure_amount": spent}))


def _remap_photo_ids(value, photo_map):
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if key == "photo_ids" and isinstance(item, list):
                out[key] = [
                    photo_map[int(pid)]
                    for pid in item
                    if str(pid).isdigit() and int(pid) in photo_map
                ]
            else:
                out[key] = _remap_photo_ids(item, photo_map)
        return out
    if isinstance(value, list):
        return [_remap_photo_ids(item, photo_map) for item in value]
    return value


def _remap_presets(apps, photo_map):
    """presentation presets picked ProgressionPhoto ids; use the new ids."""
    PresentationPreset = apps.get_model("report_gen", "PresentationPreset")
    for preset in PresentationPreset.objects.all():
        settings = _remap_photo_ids(preset.settings or {}, photo_map)
        if settings != (preset.settings or {}):
            PresentationPreset.objects.filter(pk=preset.pk).update(settings=settings)


def _verify(apps, photo_map):
    """Nothing is dropped unless the copied values are in place."""
    problems = []
    ProgressionPhoto = apps.get_model("report_gen", "ProgressionPhoto")
    unmapped = ProgressionPhoto.objects.exclude(image="").exclude(
        pk__in=list(photo_map)
    )
    if unmapped.exists():
        problems.append(f"rg_progression_photos: {unmapped.count()} photos not copied")

    Project = apps.get_model("report_gen", "Project")
    AdministrativeApproval = apps.get_model("report_gen", "AdministrativeApproval")
    TenderDetail = apps.get_model("report_gen", "TenderDetail")
    with_aa = set(AdministrativeApproval.objects.values_list("project_id", flat=True))
    with_tender = set(TenderDetail.objects.values_list("project_id", flat=True))
    for pid, rupees, raw, loa_file in Project.objects.values_list(
        "pk", "aa_amount_rupees", "aa_amount_raw", "loa_issued_file"
    ):
        if (rupees is not None or _text(raw)) and pid not in with_aa:
            problems.append(f"project {pid}: A.A. amount not copied")
        if loa_file and pid not in with_tender:
            problems.append(f"project {pid}: LoA file not copied")

    PhysicalProgress = apps.get_model("report_gen", "PhysicalProgress")
    FinancialProgress = apps.get_model("report_gen", "FinancialProgress")
    ProjectProgression = apps.get_model("report_gen", "ProjectProgression")
    phys_keys = set(PhysicalProgress.objects.values_list("project_id", "report_date"))
    fin_keys = set(FinancialProgress.objects.values_list("project_id", "report_date"))
    for pid, report_date, phys, fin in ProjectProgression.objects.values_list(
        "project_id", "report_date", "physical_pct", "financial_pct"
    ):
        if phys is not None and (pid, report_date) not in phys_keys:
            problems.append(f"progression {pid}@{report_date}: physical % not copied")
        if fin is not None and (pid, report_date) not in fin_keys:
            problems.append(f"progression {pid}@{report_date}: financial % not copied")

    if problems:
        raise RuntimeError(
            "Legacy register data would be lost; nothing was dropped:\n  "
            + "\n  ".join(problems[:30])
        )


def move_legacy_data(apps, schema_editor):
    _copy_project_columns(apps)
    _copy_contracts(apps)
    photo_map, milestones = _copy_progress(apps)
    _copy_finance(apps, milestones)
    _remap_presets(apps, photo_map)
    _verify(apps, photo_map)


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0063_merge_project_master_into_projects"),
    ]

    operations = [
        # New homes for values that had none on the lifecycle tables.
        migrations.AddField(
            model_name="projectagreement",
            name="agreement_amount_comments",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="projectagreement",
            name="agency_notes",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="physicalprogressphoto",
            name="caption",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="projectbill",
            name="remarks",
            field=models.TextField(blank=True),
        ),
        migrations.RunPython(move_legacy_data, migrations.RunPython.noop),
        migrations.DeleteModel(name="ProgressionPhoto"),
        migrations.DeleteModel(name="ProgressionFile"),
        migrations.DeleteModel(name="ProjectProgression"),
        migrations.DeleteModel(name="ProgressSnapshot"),
        migrations.DeleteModel(name="Contract"),
        migrations.DeleteModel(name="FinancialReport"),
        migrations.DeleteModel(name="FinancialForecast"),
        *[
            migrations.RemoveField(model_name="project", name=name)
            for name in LEGACY_PROJECT_FIELDS
        ],
    ]
