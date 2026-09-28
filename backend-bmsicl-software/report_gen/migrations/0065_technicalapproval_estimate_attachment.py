from django.db import migrations, models

import utility.file_storage


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0064_drop_legacy_register_tables"),
    ]

    operations = [
        migrations.AddField(
            model_name="technicalapproval",
            name="estimate_attachment",
            field=models.FileField(
                blank=True,
                upload_to=utility.file_storage.MediaUploadTo(
                    "projects/proj_{project_id}/technical_approval/{name}"
                ),
            ),
        ),
        migrations.AddField(
            model_name="technicalapproval",
            name="estimate_attachment_name",
            field=models.CharField(blank=True, max_length=255),
        ),
    ]
