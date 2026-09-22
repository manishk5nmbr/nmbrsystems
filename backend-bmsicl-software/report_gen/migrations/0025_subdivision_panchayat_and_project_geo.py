import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0024_agency_status_order_file"),
    ]

    operations = [
        migrations.CreateModel(
            name="Subdivision",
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
                ("name_en", models.CharField(max_length=255)),
                (
                    "district",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="subdivisions",
                        to="report_gen.district",
                    ),
                ),
            ],
            options={
                "db_table": "rg_subdivisions",
                "unique_together": {("district", "name_en")},
            },
        ),
        migrations.CreateModel(
            name="Panchayat",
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
                ("name_en", models.CharField(max_length=255)),
                (
                    "district",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="panchayats",
                        to="report_gen.district",
                    ),
                ),
            ],
            options={
                "db_table": "rg_panchayats",
                "unique_together": {("district", "name_en")},
            },
        ),
        migrations.AddField(
            model_name="project",
            name="subdivision",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="projects",
                to="report_gen.subdivision",
            ),
        ),
        migrations.AddField(
            model_name="project",
            name="panchayat",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="projects",
                to="report_gen.panchayat",
            ),
        ),
        migrations.AddField(
            model_name="project",
            name="gps_location",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="project",
            name="latitude",
            field=models.CharField(blank=True, max_length=40),
        ),
        migrations.AddField(
            model_name="project",
            name="longitude",
            field=models.CharField(blank=True, max_length=40),
        ),
    ]
