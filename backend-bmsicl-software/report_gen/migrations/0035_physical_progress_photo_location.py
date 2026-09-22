from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0034_project_master_count_in_rollups"),
    ]

    operations = [
        migrations.AddField(
            model_name="physicalprogress",
            name="address",
            field=models.CharField(blank=True, max_length=500),
        ),
        migrations.AddField(
            model_name="progressionphoto",
            name="address",
            field=models.CharField(blank=True, max_length=500),
        ),
        migrations.AddField(
            model_name="progressionphoto",
            name="latitude",
            field=models.DecimalField(
                blank=True, decimal_places=7, max_digits=10, null=True
            ),
        ),
        migrations.AddField(
            model_name="progressionphoto",
            name="longitude",
            field=models.DecimalField(
                blank=True, decimal_places=7, max_digits=10, null=True
            ),
        ),
    ]
