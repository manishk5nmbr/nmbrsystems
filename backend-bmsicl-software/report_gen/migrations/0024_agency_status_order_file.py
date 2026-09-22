import report_gen.models
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0023_agency_email_and_unique_ids"),
    ]

    operations = [
        migrations.AddField(
            model_name="agencystatusevent",
            name="order_file",
            field=models.FileField(
                blank=True, upload_to=report_gen.models.agency_status_order_upload
            ),
        ),
        migrations.AddField(
            model_name="agencystatusevent",
            name="order_file_name",
            field=models.CharField(blank=True, max_length=255),
        ),
    ]
