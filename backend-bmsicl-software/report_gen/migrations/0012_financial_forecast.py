import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import Q


def copy_fund_requirements(apps, schema_editor):
    FinancialReport = apps.get_model("report_gen", "FinancialReport")
    FinancialForecast = apps.get_model("report_gen", "FinancialForecast")
    latest = {}
    qs = (
        FinancialReport.objects.filter(project_id__isnull=False)
        .filter(Q(fund_requirement_rupees__isnull=False) | ~Q(fund_requirement_raw=""))
        .order_by("bill_submitted_date", "id")
    )
    for row in qs:
        month = row.bill_submitted_date.replace(day=1)
        latest[(row.project_id, month)] = row
    FinancialForecast.objects.bulk_create(
        [
            FinancialForecast(
                project_id=project_id,
                forecast_month=month,
                fund_requirement_rupees=row.fund_requirement_rupees,
                fund_requirement_raw=row.fund_requirement_raw or "",
                created_by_id=row.created_by_id,
            )
            for (project_id, month), row in latest.items()
        ]
    )


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0011_financial_fund_requirement"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="FinancialForecast",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "created_date",
                    models.DateTimeField(
                        auto_now_add=True, help_text="Created timestamp"
                    ),
                ),
                (
                    "updated_date",
                    models.DateTimeField(
                        auto_now=True, help_text="Last updated timestamp"
                    ),
                ),
                ("forecast_month", models.DateField()),
                (
                    "fund_requirement_rupees",
                    models.DecimalField(
                        blank=True, decimal_places=2, max_digits=18, null=True
                    ),
                ),
                ("fund_requirement_raw", models.TextField(blank=True)),
                ("comments", models.TextField(blank=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="rg_financial_forecasts",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "project",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="financial_forecasts",
                        to="report_gen.project",
                    ),
                ),
            ],
            options={
                "db_table": "rg_financial_forecasts",
                "ordering": ["-forecast_month", "-id"],
                "indexes": [
                    models.Index(
                        fields=["-forecast_month", "-id"],
                        name="rg_finfcst_month_idx",
                    )
                ],
                "unique_together": {("project", "forecast_month")},
            },
        ),
        migrations.RunPython(copy_fund_requirements, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="financialreport",
            name="fund_requirement_raw",
        ),
        migrations.RemoveField(
            model_name="financialreport",
            name="fund_requirement_rupees",
        ),
    ]
