from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0016_interactive_preset"),
    ]

    operations = [
        migrations.AddField(
            model_name="project",
            name="aa_amount_comments",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="importbatch",
            name="column_map",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="importbatch",
            name="mapping_confirmed",
            field=models.BooleanField(default=False),
        ),
    ]
