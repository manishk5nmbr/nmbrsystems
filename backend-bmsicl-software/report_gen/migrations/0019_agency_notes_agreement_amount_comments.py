from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0018_recode_not_started"),
    ]

    operations = [
        migrations.AddField(
            model_name="contract",
            name="agency_notes",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="contract",
            name="agreement_amount_comments",
            field=models.TextField(blank=True),
        ),
    ]
