from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0013_finance_bill_and_forecast_fields"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="district",
            name="is_official",
        ),
        migrations.RemoveField(
            model_name="constituency",
            name="is_official",
        ),
        migrations.RemoveField(
            model_name="block",
            name="is_official",
        ),
    ]
