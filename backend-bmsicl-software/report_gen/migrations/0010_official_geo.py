from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0009_financial_report"),
    ]

    operations = [
        migrations.AddField(
            model_name="district",
            name="is_official",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="constituency",
            name="is_official",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="block",
            name="is_official",
            field=models.BooleanField(default=False),
        ),
    ]
