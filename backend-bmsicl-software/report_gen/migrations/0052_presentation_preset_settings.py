from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0051_presentation_preset"),
    ]

    operations = [
        migrations.AddField(
            model_name="presentationpreset",
            name="settings",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
