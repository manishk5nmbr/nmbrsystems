from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("authentication", "0009_user_access_view_and_windows"),
    ]

    operations = [
        migrations.AlterField(
            model_name="useraccess",
            name="edit_days",
            field=models.IntegerField(
                blank=True,
                help_text="Blank=always, 0=same calendar day, -1=cannot edit, N=N days after creation.",
                null=True,
            ),
        ),
        migrations.AlterField(
            model_name="useraccess",
            name="delete_days",
            field=models.IntegerField(
                blank=True,
                help_text="Blank=always, 0=same calendar day, -1=cannot delete, N=N days after creation.",
                null=True,
            ),
        ),
    ]
