from django.db import migrations, models

import report_gen.models


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0007_project_progression"),
    ]

    operations = [
        migrations.RenameField(
            model_name="project",
            old_name="sanction_number",
            new_name="project_letter_num",
        ),
        migrations.RenameField(
            model_name="project",
            old_name="duration_months_raw",
            new_name="duration_tentative_raw",
        ),
        migrations.AddField(
            model_name="project",
            name="project_group_name",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="project",
            name="aa_amount_revision_date",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="project",
            name="revised_aa_comments",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="project",
            name="nit_publish_comment",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="project",
            name="tec_completed_comment",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="project",
            name="financial_complete_comment",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="project",
            name="loa_issued_file",
            field=models.FileField(
                blank=True, upload_to=report_gen.models.project_loa_upload
            ),
        ),
        migrations.AddField(
            model_name="project",
            name="loa_issued_file_name",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="project",
            name="loa_issued_note",
            field=models.CharField(
                blank=True, help_text="Yes / No / comments", max_length=255
            ),
        ),
        migrations.AddField(
            model_name="project",
            name="duration_actual_raw",
            field=models.CharField(blank=True, max_length=80),
        ),
    ]
