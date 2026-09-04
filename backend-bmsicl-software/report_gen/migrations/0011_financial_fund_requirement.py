from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0010_official_geo"),
    ]

    operations = [
        migrations.AddField(
            model_name="financialreport",
            name="fund_requirement_rupees",
            field=models.DecimalField(
                blank=True, decimal_places=2, max_digits=18, null=True
            ),
        ),
        migrations.AddField(
            model_name="financialreport",
            name="fund_requirement_raw",
            field=models.TextField(blank=True),
        ),
    ]
