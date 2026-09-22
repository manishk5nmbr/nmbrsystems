from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0052_presentation_preset_settings"),
    ]

    operations = [
        migrations.AddField(
            model_name="projectagreement",
            name="actual_completion_date",
            field=models.DateField(blank=True, null=True),
        ),
    ]
