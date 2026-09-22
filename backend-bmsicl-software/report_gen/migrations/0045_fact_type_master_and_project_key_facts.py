import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


DEFAULT_FACT_TYPES = (
    "Number of Beds",
    "Number of Blocks",
    "Total Area",
    "Built-up Area",
    "Number of Floors",
)


def seed_fact_types(apps, schema_editor):
    FactType = apps.get_model("report_gen", "FactType")
    for name in DEFAULT_FACT_TYPES:
        FactType.objects.get_or_create(name=name, defaults={"is_active": True})


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0044_event_type_master_and_project_events"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="FactType",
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
            options={"db_table": "rg_fact_type_master", "ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="ProjectKeyFact",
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
                (
                    "value",
                    models.DecimalField(
                        blank=True,
                        decimal_places=3,
                        max_digits=18,
                        null=True,
                    ),
                ),
                ("unit", models.CharField(blank=True, max_length=80)),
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
                    "fact_type",
                    models.ForeignKey(
                        db_column="fact_type_id",
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="project_facts",
                        to="report_gen.facttype",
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
                "db_table": "rg_project_key_facts",
                "ordering": ["fact_type__name", "id"],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("project", "fact_type"),
                        name="rg_project_key_facts_project_fact_type_uniq",
                    )
                ],
            },
        ),
        migrations.RunPython(seed_fact_types, migrations.RunPython.noop),
    ]
