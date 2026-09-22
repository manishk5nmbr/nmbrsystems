from django.db import migrations, models


def copy_count_in_rollups(apps, schema_editor):
    ProjectMaster = apps.get_model("report_gen", "ProjectMaster")
    ProjectMaster.objects.filter(project__count_in_rollups=False).update(
        count_in_rollups=False
    )


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0033_project_master_letter_date"),
    ]

    operations = [
        migrations.AddField(
            model_name="projectmaster",
            name="count_in_rollups",
            field=models.BooleanField(default=True),
        ),
        migrations.RunPython(copy_count_in_rollups, migrations.RunPython.noop),
    ]
