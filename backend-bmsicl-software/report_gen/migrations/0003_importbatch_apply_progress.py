from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0002_alter_block_name_en_alter_constituency_name_en_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="importbatch",
            name="created_count",
            field=models.IntegerField(default=0),
        ),
        migrations.AddField(
            model_name="importbatch",
            name="error_message",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="importbatch",
            name="parsed_rows",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name="importbatch",
            name="processed_count",
            field=models.IntegerField(default=0),
        ),
        migrations.AddField(
            model_name="importbatch",
            name="skipped_count",
            field=models.IntegerField(default=0),
        ),
        migrations.AddField(
            model_name="importbatch",
            name="snapshot_count",
            field=models.IntegerField(default=0),
        ),
        migrations.AddField(
            model_name="importbatch",
            name="updated_count",
            field=models.IntegerField(default=0),
        ),
        migrations.AlterField(
            model_name="importbatch",
            name="status",
            field=models.CharField(
                choices=[
                    ("PENDING", "Pending"),
                    ("APPLYING", "Applying"),
                    ("APPLIED", "Applied"),
                    ("FAILED", "Failed"),
                    ("REJECTED", "Rejected"),
                ],
                default="PENDING",
                max_length=16,
            ),
        ),
    ]
