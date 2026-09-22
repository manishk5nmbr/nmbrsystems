from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0032_fill_lifecycle_subset_tables"),
    ]

    operations = [
        migrations.AddField(
            model_name="projectmaster",
            name="project_letter_date",
            field=models.DateField(blank=True, null=True),
        ),
    ]
