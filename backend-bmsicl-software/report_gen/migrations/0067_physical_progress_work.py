import django.db.models.deletion
import utility.file_storage
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0066_archivedproject"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="PhysicalWorkType",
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
                "db_table": "rg_physical_work_types",
                "ordering": ["name"],
            },
        ),
        migrations.CreateModel(
            name="PhysicalProgressDetails",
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
                ("report_date", models.DateField(blank=True, null=True)),
                ("block_name", models.CharField(blank=True, max_length=255)),
                (
                    "progress_percent",
                    models.DecimalField(
                        blank=True, decimal_places=3, max_digits=8, null=True
                    ),
                ),
                ("progress_remarks", models.TextField(blank=True)),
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
                (
                    "work_type",
                    models.ForeignKey(
                        db_column="work_type_id",
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="progress_details",
                        to="report_gen.physicalworktype",
                    ),
                ),
            ],
            options={
                "db_table": "rg_physical_progress_details",
                "ordering": ["-report_date", "-id"],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(progress_percent__isnull=True)
                        | models.Q(
                            progress_percent__gte=0, progress_percent__lte=100
                        ),
                        name="rg_physical_progress_details_pct_0_100",
                    )
                ],
            },
        ),
        migrations.CreateModel(
            name="PhysicalProgressImage",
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
                        upload_to=utility.file_storage.physical_progress_work_upload
                    ),
                ),
                ("original_name", models.CharField(blank=True, max_length=255)),
                ("created_on", models.DateTimeField(auto_now_add=True)),
                (
                    "progress",
                    models.ForeignKey(
                        db_column="progress_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="photos",
                        to="report_gen.physicalprogressdetails",
                    ),
                ),
            ],
            options={
                "db_table": "rg_physical_progress_images",
                "ordering": ["id"],
            },
        ),
    ]
