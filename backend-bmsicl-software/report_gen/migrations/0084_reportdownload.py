import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("report_gen", "0083_activityevent_template_source"),
    ]

    operations = [
        migrations.CreateModel(
            name="ReportDownload",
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
                ("user_name", models.CharField(blank=True, max_length=200)),
                (
                    "kind",
                    models.CharField(
                        choices=[("excel", "Excel"), ("ppt", "PPT")], max_length=8
                    ),
                ),
                ("report_key", models.CharField(db_index=True, max_length=80)),
                ("report_name", models.CharField(max_length=200)),
                ("file_name", models.CharField(blank=True, max_length=255)),
                ("is_global", models.BooleanField(default=False)),
                ("filters_text", models.CharField(blank=True, max_length=500)),
                ("filters", models.JSONField(blank=True, default=dict)),
                (
                    "user",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="rg_report_downloads",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "db_table": "rg_report_downloads",
                "ordering": ["-id"],
                "indexes": [
                    models.Index(fields=["-created_date"], name="rg_dl_created_idx"),
                    models.Index(
                        fields=["kind", "-created_date"], name="rg_dl_kind_idx"
                    ),
                    models.Index(
                        fields=["user", "-created_date"], name="rg_dl_user_idx"
                    ),
                    models.Index(
                        fields=["is_global", "-created_date"], name="rg_dl_scope_idx"
                    ),
                ],
            },
        ),
    ]
