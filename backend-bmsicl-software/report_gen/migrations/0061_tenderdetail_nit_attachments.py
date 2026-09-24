from django.db import migrations, models

import utility.file_storage

NIT_UPLOAD = "projects/proj_{project_id}/tender/nit/{name}"


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0060_tenderdetail_evaluation_attachment"),
    ]

    operations = [
        operation
        for prefix in ("nit_iprd", "nit_newspaper", "nit_cgm")
        for operation in (
            migrations.AddField(
                model_name="tenderdetail",
                name=f"{prefix}_attachment",
                field=models.FileField(
                    blank=True,
                    upload_to=utility.file_storage.MediaUploadTo(NIT_UPLOAD),
                ),
            ),
            migrations.AddField(
                model_name="tenderdetail",
                name=f"{prefix}_attachment_name",
                field=models.CharField(blank=True, max_length=255),
            ),
        )
    ]
