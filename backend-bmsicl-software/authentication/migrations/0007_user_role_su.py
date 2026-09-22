from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("authentication", "0006_user_role_engineer_label"),
    ]

    operations = [
        migrations.AlterField(
            model_name="user",
            name="role",
            field=models.CharField(
                choices=[
                    ("SU", "Super User"),
                    ("ADMIN", "Admin"),
                    ("EDITOR", "Engineer"),
                    ("READER", "Reader"),
                ],
                default="EDITOR",
                max_length=20,
            ),
        ),
    ]
