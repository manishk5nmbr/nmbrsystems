from decimal import Decimal

from django.db import migrations, models


def percentage_check(field):
    return models.Q((f"{field}__isnull", True)) | models.Q(
        (f"{field}__gte", 0), (f"{field}__lte", 100)
    )


def clamp_progress_values(apps, schema_editor):
    """Normalize out-of-range rows so CHECK constraints can be added on real data."""
    ProgressSnapshot = apps.get_model("report_gen", "ProgressSnapshot")
    ProjectProgression = apps.get_model("report_gen", "ProjectProgression")
    ProjectMilestone = apps.get_model("report_gen", "ProjectMilestone")
    PhysicalProgress = apps.get_model("report_gen", "PhysicalProgress")
    FinancialProgress = apps.get_model("report_gen", "FinancialProgress")

    pct_models = (
        (ProgressSnapshot, ("physical_pct", "financial_pct")),
        (ProjectProgression, ("physical_pct", "financial_pct")),
        (ProjectMilestone, ("physical_pct", "financial_pct")),
        (PhysicalProgress, ("physical_pct",)),
        (FinancialProgress, ("financial_pct",)),
    )
    for model, fields in pct_models:
        for field in fields:
            model.objects.filter(**{f"{field}__lt": 0}).update(**{field: Decimal("0")})
            model.objects.filter(**{f"{field}__gt": 100}).update(
                **{field: Decimal("100")}
            )

    ProjectProgression.objects.filter(amount_spent_rupees__lt=0).update(
        amount_spent_rupees=Decimal("0")
    )
    ProjectMilestone.objects.filter(expenditure_amount__lt=0).update(
        expenditure_amount=Decimal("0")
    )


class Migration(migrations.Migration):

    # UPDATEs then ADD CONSTRAINT in one transaction → Postgres
    # "pending trigger events" on rg_project_milestones.
    atomic = False

    dependencies = [
        ("report_gen", "0046_unit_master_and_key_fact_unit"),
    ]

    operations = [
        migrations.RunPython(clamp_progress_values, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="progresssnapshot",
            constraint=models.CheckConstraint(
                condition=percentage_check("physical_pct"),
                name="rg_snapshots_physical_pct_0_100",
            ),
        ),
        migrations.AddConstraint(
            model_name="progresssnapshot",
            constraint=models.CheckConstraint(
                condition=percentage_check("financial_pct"),
                name="rg_snapshots_financial_pct_0_100",
            ),
        ),
        migrations.AddConstraint(
            model_name="projectprogression",
            constraint=models.CheckConstraint(
                condition=percentage_check("physical_pct"),
                name="rg_progressions_physical_pct_0_100",
            ),
        ),
        migrations.AddConstraint(
            model_name="projectprogression",
            constraint=models.CheckConstraint(
                condition=percentage_check("financial_pct"),
                name="rg_progressions_financial_pct_0_100",
            ),
        ),
        migrations.AddConstraint(
            model_name="projectprogression",
            constraint=models.CheckConstraint(
                condition=models.Q(amount_spent_rupees__isnull=True)
                | models.Q(amount_spent_rupees__gte=0),
                name="rg_progressions_spent_nonnegative",
            ),
        ),
        migrations.AddConstraint(
            model_name="projectmilestone",
            constraint=models.CheckConstraint(
                condition=percentage_check("physical_pct"),
                name="rg_milestones_physical_pct_0_100",
            ),
        ),
        migrations.AddConstraint(
            model_name="projectmilestone",
            constraint=models.CheckConstraint(
                condition=percentage_check("financial_pct"),
                name="rg_milestones_financial_pct_0_100",
            ),
        ),
        migrations.AddConstraint(
            model_name="projectmilestone",
            constraint=models.CheckConstraint(
                condition=models.Q(expenditure_amount__isnull=True)
                | models.Q(expenditure_amount__gte=0),
                name="rg_milestones_expenditure_nonnegative",
            ),
        ),
        migrations.AddConstraint(
            model_name="physicalprogress",
            constraint=models.CheckConstraint(
                condition=percentage_check("physical_pct"),
                name="rg_physical_progress_pct_0_100",
            ),
        ),
        migrations.AddConstraint(
            model_name="financialprogress",
            constraint=models.CheckConstraint(
                condition=percentage_check("financial_pct"),
                name="rg_financial_progress_pct_0_100",
            ),
        ),
    ]
