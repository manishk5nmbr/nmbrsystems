# Project Status is cut down to eight values. Retired codes are recoded to the
# status they count as now; the Scheme dashboard snapshot columns follow.

from django.db import migrations, models

RETIRED = {
    "HANDED_OVER": "COMPLETED",
    "TO_BE_DROPPED": "DROPPED",
    "TENDER_FINALISED": "IN_TENDER",
    "ON_HOLD": "OTHERS",
}


def recode_retired(apps, schema_editor):
    Project = apps.get_model("report_gen", "Project")
    for old, new in RETIRED.items():
        Project.objects.filter(status=old).update(status=new)


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0078_schemestatussnapshot"),
    ]

    operations = [
        migrations.AlterField(
            model_name="project",
            name="status",
            field=models.CharField(
                blank=True,
                choices=[
                    ("COMPLETED", "Completed"),
                    ("DROPPED", "Dropped"),
                    ("IN_PROGRESS", "In-Progress"),
                    ("IN_TENDER", "In-Tender"),
                    ("LOA_ISSUED", "LoA/Agreement"),
                    ("OTHERS", "Others"),
                    ("NOT_STARTED", "Work Not Started"),
                    ("LAND_ISSUE", "Land Issue"),
                ],
                max_length=32,
            ),
        ),
        # Not reversible: the old codes cannot be told apart once merged.
        migrations.RunPython(recode_retired, migrations.RunPython.noop),
        migrations.RenameField(
            model_name="schemestatussnapshot",
            old_name="held",
            new_name="dropped",
        ),
        migrations.RenameField(
            model_name="schemestatussnapshot",
            old_name="unknown",
            new_name="others",
        ),
    ]
