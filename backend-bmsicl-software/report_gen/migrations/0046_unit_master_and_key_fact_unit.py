import django.db.models.deletion
from django.db import migrations, models


DEFAULT_UNITS = (
    "Nos.",
    "Sqr. Ft.",
    "Sqr. Mtr.",
    "Acre",
    "Hectare",
    "Beds",
    "Blocks",
    "Floors",
)


def seed_and_map_units(apps, schema_editor):
    UnitMaster = apps.get_model("report_gen", "UnitMaster")
    ProjectKeyFact = apps.get_model("report_gen", "ProjectKeyFact")
    for name in DEFAULT_UNITS:
        UnitMaster.objects.get_or_create(name=name, defaults={"is_active": True})
    for fact in ProjectKeyFact.objects.exclude(unit_text=""):
        unit, _ = UnitMaster.objects.get_or_create(
            name=fact.unit_text.strip(), defaults={"is_active": True}
        )
        fact.unit_id = unit.id
        fact.save(update_fields=["unit"])


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0045_fact_type_master_and_project_key_facts"),
    ]

    operations = [
        migrations.CreateModel(
            name="UnitMaster",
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
                ("name", models.CharField(max_length=80, unique=True)),
                ("is_active", models.BooleanField(default=True)),
            ],
            options={"db_table": "rg_unit_master", "ordering": ["name"]},
        ),
        migrations.RenameField(
            model_name="projectkeyfact",
            old_name="unit",
            new_name="unit_text",
        ),
        migrations.AddField(
            model_name="projectkeyfact",
            name="unit",
            field=models.ForeignKey(
                blank=True,
                db_column="unit_id",
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="project_facts",
                to="report_gen.unitmaster",
            ),
        ),
        migrations.RunPython(seed_and_map_units, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="projectkeyfact",
            name="unit_text",
        ),
    ]
