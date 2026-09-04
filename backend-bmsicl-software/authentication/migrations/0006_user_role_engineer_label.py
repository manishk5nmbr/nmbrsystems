from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("authentication", "0005_user_must_reset_password"),
    ]

    operations = [
        migrations.AlterField(
            model_name="user",
            name="role",
            field=models.CharField(
                choices=[
                    ("ADMIN", "Admin"),
                    ("EDITOR", "Engineer"),
                    ("READER", "Reader"),
                ],
                default="EDITOR",
                max_length=20,
            ),
        ),
    ]
