from django.db import migrations, models

import utility.file_storage


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0057_seed_land_area_fact_type"),
    ]

    operations = [
        migrations.AddField(
            model_name="projectdpr",
            name="drawing_attachment",
            field=models.FileField(
                blank=True,
                upload_to=utility.file_storage.MediaUploadTo(
                    "projects/proj_{project_id}/dpr/drawings/{name}"
                ),
            ),
        ),
        migrations.AddField(
            model_name="projectdpr",
            name="drawing_attachment_name",
            field=models.CharField(blank=True, max_length=255),
        ),
    ]
