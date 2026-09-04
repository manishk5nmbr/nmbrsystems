from django.db import migrations, models
from django.db.models import Q

import report_gen.models


def copy_expenditure_to_forecasts(apps, schema_editor):
    FinancialReport = apps.get_model("report_gen", "FinancialReport")
    FinancialForecast = apps.get_model("report_gen", "FinancialForecast")
    for row in FinancialForecast.objects.order_by("id").filter(
        expenditure_as_of_month__isnull=True
    ):
        row.expenditure_as_of_month = row.fund_required_month
        row.save(update_fields=["expenditure_as_of_month"])
    latest = {}
    qs = (
        FinancialReport.objects.filter(project_id__isnull=False)
        .filter(Q(expenditure_rupees__isnull=False) | ~Q(expenditure_raw=""))
        .order_by("bill_submitted_date", "id")
    )
    for row in qs:
        month = row.bill_submitted_date.replace(day=1)
        latest[(row.project_id, month)] = row
    for (project_id, month), src in latest.items():
        forecast, created = FinancialForecast.objects.get_or_create(
            project_id=project_id,
            fund_required_month=month,
            defaults={
                "expenditure_as_of_month": month,
                "expenditure_rupees": src.expenditure_rupees,
                "expenditure_raw": src.expenditure_raw or "",
                "created_by_id": src.created_by_id,
            },
        )
        if created:
            continue
        changed = False
        if (
            not forecast.expenditure_rupees
            and not (forecast.expenditure_raw or "").strip()
        ):
            forecast.expenditure_rupees = src.expenditure_rupees
            forecast.expenditure_raw = src.expenditure_raw or ""
            changed = True
        if forecast.expenditure_as_of_month is None:
            forecast.expenditure_as_of_month = month
            changed = True
        if changed:
            forecast.save(
                update_fields=[
                    "expenditure_rupees",
                    "expenditure_raw",
                    "expenditure_as_of_month",
                ]
            )


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0012_financial_forecast"),
    ]

    operations = [
        migrations.AddField(
            model_name="financialreport",
            name="bill_date",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="financialreport",
            name="bill_reimbursed_date",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="financialreport",
            name="bill_proof",
            field=models.FileField(
                blank=True, upload_to=report_gen.models.financial_bill_proof_upload
            ),
        ),
        migrations.AddField(
            model_name="financialreport",
            name="bill_proof_name",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="financialreport",
            name="remarks",
            field=models.TextField(blank=True),
        ),
        migrations.RemoveIndex(
            model_name="financialforecast",
            name="rg_finfcst_month_idx",
        ),
        migrations.RenameField(
            model_name="financialforecast",
            old_name="forecast_month",
            new_name="fund_required_month",
        ),
        migrations.RenameField(
            model_name="financialforecast",
            old_name="comments",
            new_name="remarks",
        ),
        migrations.AlterModelOptions(
            name="financialforecast",
            options={"ordering": ["-fund_required_month", "-id"]},
        ),
        migrations.AddField(
            model_name="financialforecast",
            name="expenditure_as_of_month",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="financialforecast",
            name="expenditure_rupees",
            field=models.DecimalField(
                blank=True, decimal_places=2, max_digits=18, null=True
            ),
        ),
        migrations.AddField(
            model_name="financialforecast",
            name="expenditure_raw",
            field=models.TextField(blank=True),
        ),
        migrations.AlterUniqueTogether(
            name="financialforecast",
            unique_together={("project", "fund_required_month")},
        ),
        migrations.AddIndex(
            model_name="financialforecast",
            index=models.Index(
                fields=["-fund_required_month", "-id"],
                name="rg_finfcst_month_idx",
            ),
        ),
        migrations.RunPython(copy_expenditure_to_forecasts, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="financialreport",
            name="expenditure_raw",
        ),
        migrations.RemoveField(
            model_name="financialreport",
            name="expenditure_rupees",
        ),
    ]
