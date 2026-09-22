from django.db import migrations, models

import report_gen.schema_models


def copy_legacy_photos(apps, schema_editor):
    PhysicalProgress = apps.get_model("report_gen", "PhysicalProgress")
    PhysicalProgressPhoto = apps.get_model("report_gen", "PhysicalProgressPhoto")
    for row in PhysicalProgress.objects.exclude(photo=""):
        if not row.photo:
            continue
        PhysicalProgressPhoto.objects.create(
            progress=row,
            image=row.photo,
            original_name=(row.photo.name or "").rsplit("/", 1)[-1][:255],
            latitude=row.latitude,
            longitude=row.longitude,
            address=row.address or "",
            sort_order=0,
        )


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0035_physical_progress_photo_location"),
    ]

    operations = [
        migrations.CreateModel(
            name="PhysicalProgressPhoto",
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
                        upload_to=report_gen.schema_models.physical_progress_photo_upload
                    ),
                ),
                ("original_name", models.CharField(blank=True, max_length=255)),
                (
                    "latitude",
                    models.DecimalField(
                        blank=True, decimal_places=7, max_digits=10, null=True
                    ),
                ),
                (
                    "longitude",
                    models.DecimalField(
                        blank=True, decimal_places=7, max_digits=10, null=True
                    ),
                ),
                ("address", models.CharField(blank=True, max_length=500)),
                ("sort_order", models.PositiveSmallIntegerField(default=0)),
                ("created_on", models.DateTimeField(auto_now_add=True)),
                (
                    "progress",
                    models.ForeignKey(
                        on_delete=models.CASCADE,
                        related_name="photos",
                        to="report_gen.physicalprogress",
                    ),
                ),
            ],
            options={
                "db_table": "rg_physical_progress_photos",
                "ordering": ["sort_order", "id"],
            },
        ),
        migrations.RunPython(copy_legacy_photos, migrations.RunPython.noop),
    ]
