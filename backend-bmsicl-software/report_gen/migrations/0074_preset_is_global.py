from django.db import migrations, models


def mark_existing_global(apps, schema_editor):
    """Saved reports were visible to everyone before; keep them that way."""
    for name in ("InteractivePreset", "PresentationPreset"):
        apps.get_model("report_gen", name).objects.update(is_global=True)


class Migration(migrations.Migration):
    dependencies = [
        ("report_gen", "0073_project_project_code"),
    ]

    operations = [
        migrations.AddField(
            model_name="interactivepreset",
            name="is_global",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="presentationpreset",
            name="is_global",
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(mark_existing_global, migrations.RunPython.noop),
    ]
