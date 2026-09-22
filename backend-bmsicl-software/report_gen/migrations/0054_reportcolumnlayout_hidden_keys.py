from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0053_projectagreement_actual_completion_date"),
    ]

    operations = [
        migrations.AlterField(
            model_name="reportcolumnlayout",
            name="code",
            field=models.CharField(max_length=64, unique=True),
        ),
        migrations.AddField(
            model_name="reportcolumnlayout",
            name="hidden_keys",
            field=models.JSONField(blank=True, default=list),
        ),
    ]
