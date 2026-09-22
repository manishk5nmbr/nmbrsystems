import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("report_gen", "0025_subdivision_panchayat_and_project_geo"),
    ]

    operations = [
        migrations.CreateModel(
            name="ReportColumnLayout",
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
                ("code", models.CharField(max_length=32, unique=True)),
                ("column_keys", models.JSONField(default=list)),
                (
                    "updated_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="rg_column_layouts",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "db_table": "rg_report_column_layouts",
                "ordering": ["code"],
            },
        ),
    ]
