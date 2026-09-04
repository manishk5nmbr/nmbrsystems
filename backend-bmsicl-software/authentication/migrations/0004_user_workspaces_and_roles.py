from django.db import migrations, models


def map_roles_forward(apps, schema_editor):
    User = apps.get_model("authentication", "User")
    User.objects.filter(role="OPERATOR").update(role="EDITOR")
    User.objects.filter(role="USER").update(role="READER")
    User.objects.filter(is_superuser=True).exclude(role="ADMIN").update(role="ADMIN")


def map_roles_backward(apps, schema_editor):
    User = apps.get_model("authentication", "User")
    User.objects.filter(role="EDITOR").update(role="OPERATOR")
    User.objects.filter(role="READER").update(role="OPERATOR")


class Migration(migrations.Migration):
    dependencies = [
        ("authentication", "0003_alter_user_role"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="can_access_gpms",
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name="user",
            name="can_access_reports",
            field=models.BooleanField(default=True),
        ),
        migrations.AlterField(
            model_name="user",
            name="role",
            field=models.CharField(
                choices=[("ADMIN", "Admin"), ("EDITOR", "Editor"), ("READER", "Reader")],
                default="EDITOR",
                max_length=20,
            ),
        ),
        migrations.RunPython(map_roles_forward, map_roles_backward),
    ]
