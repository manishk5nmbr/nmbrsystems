from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("report_gen", "0065_technicalapproval_estimate_attachment")]
    operations = [
        migrations.CreateModel(
            name="ArchivedProject",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_date", models.DateTimeField(auto_now_add=True)),
                ("updated_date", models.DateTimeField(auto_now=True)),
                ("original_project_id", models.PositiveIntegerField(unique=True)),
                ("project_name", models.CharField(max_length=500)),
                ("delete_reason", models.TextField()),
                ("snapshot", models.JSONField(default=dict)),
                ("archived_by", models.ForeignKey(null=True, on_delete=models.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"db_table": "rg_archived_projects", "ordering": ["-created_date"]},
        ),
    ]
