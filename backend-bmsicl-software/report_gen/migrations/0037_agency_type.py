import django.db.models.deletion
from django.db import migrations, models


def seed_agency_types(apps, schema_editor):
    AgencyType = apps.get_model("report_gen", "AgencyType")
    for order, (code, name) in enumerate(
        (
            ("PROPRIETORSHIP", "Proprietorship"),
            ("PRIVATE_LIMITED", "Private Limited Company"),
        ),
        start=1,
    ):
        AgencyType.objects.get_or_create(
            code=code,
            defaults={"name": name, "sort_order": order, "is_active": True},
        )


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0036_physical_progress_photos"),
    ]

    operations = [
        migrations.CreateModel(
            name="AgencyType",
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
                ("code", models.CharField(max_length=40, unique=True)),
                ("sort_order", models.PositiveSmallIntegerField(default=0)),
                ("is_active", models.BooleanField(default=True)),
            ],
            options={
                "db_table": "rg_agency_types",
                "ordering": ["sort_order", "name"],
            },
        ),
        migrations.AddField(
            model_name="agency",
            name="company_type",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="agencies",
                to="report_gen.agencytype",
            ),
        ),
        migrations.RunPython(seed_agency_types, migrations.RunPython.noop),
    ]
