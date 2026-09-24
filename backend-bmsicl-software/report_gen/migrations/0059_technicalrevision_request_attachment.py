from django.db import migrations, models

import utility.file_storage


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0058_projectdpr_drawing_attachment"),
    ]

    operations = [
        migrations.AddField(
            model_name="technicalrevision",
            name="request_attachment",
            field=models.FileField(
                blank=True,
                upload_to=utility.file_storage.MediaUploadTo(
                    "projects/proj_{project_id}/technical_revision/request/{name}"
                ),
            ),
        ),
        migrations.AddField(
            model_name="technicalrevision",
            name="request_attachment_name",
            field=models.CharField(blank=True, max_length=255),
        ),
    ]
