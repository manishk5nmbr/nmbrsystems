# Template Version Tracking: template events use the new "template" source.
# Only the choices change; the column itself is untouched.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0082_projectaudit_label"),
    ]

    operations = [
        migrations.AlterField(
            model_name="activityevent",
            name="source",
            field=models.CharField(
                choices=[
                    ("cell", "Cell"),
                    ("import", "Import"),
                    ("undo", "Undo"),
                    ("template", "Template"),
                ],
                max_length=16,
            ),
        ),
    ]
