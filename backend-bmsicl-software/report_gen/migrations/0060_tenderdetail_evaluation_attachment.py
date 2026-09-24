from django.db import migrations, models

import utility.file_storage


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0059_technicalrevision_request_attachment"),
    ]

    operations = [
        migrations.AddField(
            model_name="tenderdetail",
            name="evaluation_attachment",
            field=models.FileField(
                blank=True,
                upload_to=utility.file_storage.MediaUploadTo(
                    "projects/proj_{project_id}/tender/evaluation/{name}"
                ),
            ),
        ),
        migrations.AddField(
            model_name="tenderdetail",
            name="evaluation_attachment_name",
            field=models.CharField(blank=True, max_length=255),
        ),
    ]
