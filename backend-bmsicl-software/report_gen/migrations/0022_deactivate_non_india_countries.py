from django.db import migrations


def deactivate_non_india(apps, schema_editor):
    Country = apps.get_model("report_gen", "Country")
    Country.objects.exclude(code="IN").update(is_active=False)
    Country.objects.filter(code="IN").update(is_active=True)


def reactivate_all(apps, schema_editor):
    Country = apps.get_model("report_gen", "Country")
    Country.objects.update(is_active=True)


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0021_seed_countries_and_default_agency_country"),
    ]

    operations = [
        migrations.RunPython(deactivate_non_india, reactivate_all),
    ]
