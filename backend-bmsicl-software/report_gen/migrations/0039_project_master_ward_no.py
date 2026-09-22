from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0038_file_storage_hierarchy"),
    ]

    operations = [
        migrations.AddField(
            model_name="projectmaster",
            name="ward_no",
            field=models.TextField(blank=True),
        ),
    ]
