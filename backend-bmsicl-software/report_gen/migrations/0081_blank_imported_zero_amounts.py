from django.db import migrations

IMPORT_SOURCES = ["import", "tender_migration", "contract_migration"]


def blank_imported_zero_amounts(apps, schema_editor):
    """Excel import used to save blank amount cells as 0; those cells had no amount."""
    AdministrativeApproval = apps.get_model("report_gen", "AdministrativeApproval")
    FinancialProjection = apps.get_model("report_gen", "FinancialProjection")
    ProjectAgreement = apps.get_model("report_gen", "ProjectAgreement")

    # The import and the old data copy saved only amount and remarks. A letter
    # no., date or file means someone saved the row in the form: keep its 0.
    AdministrativeApproval.objects.filter(
        amount=0, attachment="", letter_no="", approval_date__isnull=True
    ).update(amount=None)

    zero_agreements = ProjectAgreement.objects.filter(
        agreement_amount=0, source__in=IMPORT_SOURCES
    )
    project_ids = set(zero_agreements.values_list("project_id", flat=True))
    zero_agreements.update(agreement_amount=None)

    # Same result as recalculate_agreement_projection for an agreement with no amount.
    funded = ProjectAgreement.objects.filter(
        project_id__in=project_ids, agreement_amount__isnull=False
    ).values_list("project_id", flat=True)
    FinancialProjection.objects.filter(
        project_id__in=project_ids - set(funded)
    ).delete()


class Migration(migrations.Migration):
    dependencies = [("report_gen", "0080_preset_sheet_columns")]

    operations = [
        migrations.RunPython(blank_imported_zero_amounts, migrations.RunPython.noop),
    ]
