from django.db import migrations


def fill_subset_tables(apps, schema_editor):
    # Uses historical `apps`, not live models. subset_copy skips names that
    # do not exist yet (ProjectAgreement is created in 0049).
    from report_gen.subset_copy import fill_lifecycle_subset_tables

    fill_lifecycle_subset_tables(apps)


def unfill_subset_tables(apps, schema_editor):
    for name in (
        "ProjectBillPayment",
        "ProjectBill",
        "ProjectMilestone",
        "FinancialProgress",
        "PhysicalProgress",
        "SupplementaryDetail",
        "TenderDetail",
        "AdministrativeRevision",
        "AdministrativeApproval",
    ):
        apps.get_model("report_gen", name).objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0031_project_master"),
    ]

    operations = [
        migrations.RunPython(fill_subset_tables, unfill_subset_tables),
    ]
