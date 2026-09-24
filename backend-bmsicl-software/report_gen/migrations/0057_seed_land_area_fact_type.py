from django.db import migrations


def seed_land_area(apps, schema_editor):
    FactType = apps.get_model("report_gen", "FactType")
    if not FactType.objects.filter(name__iexact="Land Area").exists():
        FactType.objects.create(name="Land Area", is_active=True)


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0056_financialprojection_project_date"),
    ]

    operations = [
        migrations.RunPython(seed_land_area, migrations.RunPython.noop),
    ]
