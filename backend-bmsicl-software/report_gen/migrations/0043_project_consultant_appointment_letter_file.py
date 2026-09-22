from django.db import migrations, models

import utility.file_storage


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0042_project_consultants_mapping"),
    ]

    operations = [
        migrations.AddField(
            model_name="projectconsultant",
            name="appointment_letter_file",
            field=models.FileField(
                blank=True,
                upload_to=utility.file_storage.project_consultant_upload,
            ),
        ),
        migrations.AddField(
            model_name="projectconsultant",
            name="appointment_letter_file_name",
            field=models.CharField(blank=True, max_length=255),
        ),
    ]
