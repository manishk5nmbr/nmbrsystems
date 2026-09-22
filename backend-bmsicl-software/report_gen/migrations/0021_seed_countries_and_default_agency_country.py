from django.db import migrations


def seed_countries(apps, schema_editor):
    Country = apps.get_model("report_gen", "Country")
    Agency = apps.get_model("report_gen", "Agency")
    from report_gen.seeds import COUNTRIES

    for code, name in COUNTRIES:
        Country.objects.get_or_create(code=code, defaults={"name": name})
    india = Country.objects.filter(code="IN").first()
    if india:
        Agency.objects.filter(country__isnull=True).update(country=india)


def unseed_countries(apps, schema_editor):
    Agency = apps.get_model("report_gen", "Agency")
    Country = apps.get_model("report_gen", "Country")
    Agency.objects.update(country=None)
    Country.objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0020_agency_profile_country_and_status_history"),
    ]

    operations = [
        migrations.RunPython(seed_countries, unseed_countries),
    ]
