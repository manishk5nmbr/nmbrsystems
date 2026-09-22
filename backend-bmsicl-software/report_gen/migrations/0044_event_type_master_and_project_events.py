import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

import utility.file_storage


DEFAULT_EVENT_TYPES = (
    "Bhumi Pujan",
    "Foundation Stone Laying",
    "Inauguration",
    "Handed Over",
)


def seed_event_types(apps, schema_editor):
    EventType = apps.get_model("report_gen", "EventType")
    for name in DEFAULT_EVENT_TYPES:
        EventType.objects.get_or_create(name=name, defaults={"is_active": True})


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0043_project_consultant_appointment_letter_file"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="EventType",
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
                ("name", models.CharField(max_length=120, unique=True)),
                ("is_active", models.BooleanField(default=True)),
            ],
            options={
                "db_table": "rg_event_type_master",
                "ordering": ["name"],
            },
        ),
        migrations.CreateModel(
            name="ProjectEvent",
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
                ("event_completed", models.BooleanField(default=False)),
                ("event_date", models.DateField(blank=True, null=True)),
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
                    "event_type",
                    models.ForeignKey(
                        db_column="event_type_id",
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="project_events",
                        to="report_gen.eventtype",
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
                "db_table": "rg_project_events",
                "ordering": ["-event_date", "-id"],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("project", "event_type"),
                        name="rg_project_events_project_event_type_uniq",
                    )
                ],
            },
        ),
        migrations.CreateModel(
            name="EventImage",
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
                    "image",
                    models.FileField(
                        upload_to=utility.file_storage.project_event_image_upload
                    ),
                ),
                ("original_name", models.CharField(blank=True, max_length=255)),
                ("created_on", models.DateTimeField(auto_now_add=True)),
                (
                    "event",
                    models.ForeignKey(
                        db_column="event_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="images",
                        to="report_gen.projectevent",
                    ),
                ),
            ],
            options={
                "db_table": "rg_event_images",
                "ordering": ["id"],
            },
        ),
        migrations.RunPython(seed_event_types, migrations.RunPython.noop),
    ]
