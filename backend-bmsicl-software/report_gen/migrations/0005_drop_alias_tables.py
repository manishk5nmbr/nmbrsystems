from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0004_activityevent"),
    ]

    operations = [
        migrations.DeleteModel(name="AgencyAlias"),
        migrations.DeleteModel(name="DistrictAlias"),
        migrations.DeleteModel(name="SchemeAlias"),
    ]
