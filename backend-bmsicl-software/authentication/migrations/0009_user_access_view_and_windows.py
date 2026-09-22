from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("authentication", "0008_user_access"),
    ]

    operations = [
        migrations.AddField(
            model_name="useraccess",
            name="can_view",
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name="useraccess",
            name="edit_days",
            field=models.PositiveIntegerField(
                blank=True,
                help_text="Field users may edit for this many days after creation. Blank means always.",
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="useraccess",
            name="delete_days",
            field=models.PositiveIntegerField(
                blank=True,
                help_text="Field users may delete for this many days after creation. Blank means always.",
                null=True,
            ),
        ),
    ]
