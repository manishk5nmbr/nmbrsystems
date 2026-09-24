import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

import utility.file_storage


def seed_utilization_certificate(apps, schema_editor):
    EventType = apps.get_model("report_gen", "EventType")
    if not EventType.objects.filter(name__iexact="Utilization Certificate").exists():
        EventType.objects.create(name="Utilization Certificate", is_active=True)


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0061_tenderdetail_nit_attachments"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        # Project Agreements: bid check + BG maturity date.
        migrations.AddField(
            model_name="projectagreement",
            name="bid_check",
            field=models.CharField(blank=True, max_length=20),
        ),
        migrations.AddField(
            model_name="projectagreement",
            name="bid_check_remarks",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="projectagreement",
            name="bg_maturity_date",
            field=models.DateField(blank=True, null=True),
        ),
        # Progress: Extension of Time.
        migrations.CreateModel(
            name="ExtensionOfTime",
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
                    "created_on",
                    models.DateTimeField(auto_now_add=True, db_column="created_on"),
                ),
                (
                    "updated_on",
                    models.DateTimeField(auto_now=True, db_column="updated_on"),
                ),
                ("extension_granted", models.CharField(blank=True, max_length=3)),
                ("reason", models.TextField(blank=True)),
                ("extension_days", models.PositiveIntegerField(blank=True, null=True)),
                ("expected_completion_date", models.DateField(blank=True, null=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        db_column="created_by",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "project",
                    models.ForeignKey(
                        db_column="project_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="%(class)s_rows",
                        to="report_gen.project",
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        blank=True,
                        db_column="updated_by",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "db_table": "rg_extensions_of_time",
                "ordering": ["-expected_completion_date", "-id"],
            },
        ),
        # Project Key Events: PDF attachment + "Utilization Certificate" type.
        migrations.AddField(
            model_name="projectevent",
            name="attachment",
            field=models.FileField(
                blank=True,
                upload_to=utility.file_storage.MediaUploadTo(
                    "projects/proj_{project_id}/events/attachments/{name}"
                ),
            ),
        ),
        migrations.AddField(
            model_name="projectevent",
            name="attachment_name",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.RunPython(seed_utilization_certificate, migrations.RunPython.noop),
    ]
