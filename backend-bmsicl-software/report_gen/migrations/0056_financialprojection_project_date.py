from django.db import migrations, models
import django.db.models.deletion


def dedupe_project_dates(apps, schema_editor):
    FinancialProjection = apps.get_model("report_gen", "FinancialProjection")
    seen = set()
    for row in FinancialProjection.objects.order_by("-id").iterator():
        key = (row.project_id, row.as_on_date)
        if key in seen:
            row.delete()
        else:
            seen.add(key)


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0055_alter_presentationpreset_timestamps"),
    ]

    operations = [
        migrations.AlterField(
            model_name="financialprojection",
            name="agreement",
            field=models.ForeignKey(
                blank=True,
                db_column="agreement_id",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="financial_projections",
                to="report_gen.projectagreement",
            ),
        ),
        migrations.RunPython(dedupe_project_dates, migrations.RunPython.noop),
        migrations.RemoveConstraint(
            model_name="financialprojection",
            name="rg_financial_projection_agreement_date_uniq",
        ),
        migrations.AddConstraint(
            model_name="financialprojection",
            constraint=models.UniqueConstraint(
                fields=("project", "as_on_date"),
                name="rg_financial_projection_project_date_uniq",
            ),
        ),
    ]
