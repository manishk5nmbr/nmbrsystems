from django.db import migrations, models


def backfill_project_codes(apps, schema_editor):
    Project = apps.get_model("report_gen", "Project")
    batch = []
    for project in Project.objects.filter(project_code__isnull=True).only("pk"):
        project.project_code = f"PRJ-{project.pk:06d}"
        batch.append(project)
        if len(batch) >= 500:
            Project.objects.bulk_update(batch, ["project_code"])
            batch = []
    if batch:
        Project.objects.bulk_update(batch, ["project_code"])


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0072_projectconsultantallocation"),
    ]

    operations = [
        migrations.AddField(
            model_name="project",
            name="project_code",
            field=models.CharField(
                blank=True,
                editable=False,
                help_text="System key for Excel download/update (PRJ-000123)",
                max_length=20,
                null=True,
                unique=True,
            ),
        ),
        migrations.RunPython(backfill_project_codes, migrations.RunPython.noop),
    ]
