from django.db import migrations
from django.db.models import OuterRef, Subquery, TextField, Value
from django.db.models.functions import Coalesce


def backfill_not_started(apps, schema_editor):
    from report_gen.services import infer_status

    Project = apps.get_model("report_gen", "Project")
    ProgressSnapshot = apps.get_model("report_gen", "ProgressSnapshot")
    ProjectProgression = apps.get_model("report_gen", "ProjectProgression")
    coded = "NOT_STARTED"

    def recode(model, text_field):
        pending = []
        for row in model.objects.exclude(**{text_field: ""}).iterator(chunk_size=500):
            if infer_status(getattr(row, text_field)) != coded:
                continue
            if row.status == coded:
                continue
            row.status = coded
            pending.append(row)
            if len(pending) >= 500:
                model.objects.bulk_update(pending, ["status"])
                pending = []
        if pending:
            model.objects.bulk_update(pending, ["status"])

    recode(ProgressSnapshot, "current_status_text")
    recode(ProjectProgression, "status_text")

    latest_prog = ProjectProgression.objects.filter(project_id=OuterRef("pk")).order_by(
        "-report_date", "-id"
    )
    latest_snap = ProgressSnapshot.objects.filter(project_id=OuterRef("pk")).order_by(
        "-as_on_date", "-id"
    )
    pending = []
    qs = Project.objects.annotate(
        latest_text=Coalesce(
            Subquery(latest_prog.values("status_text")[:1]),
            Subquery(latest_snap.values("current_status_text")[:1]),
            Value("", output_field=TextField()),
            output_field=TextField(),
        )
    )
    for project in qs.iterator(chunk_size=500):
        if infer_status(project.latest_text) != coded:
            continue
        if project.status == coded:
            continue
        project.status = coded
        pending.append(project)
        if len(pending) >= 500:
            Project.objects.bulk_update(pending, ["status"])
            pending = []
    if pending:
        Project.objects.bulk_update(pending, ["status"])


def reverse_not_started(apps, schema_editor):
    return


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0017_aa_amount_comments"),
    ]

    operations = [
        migrations.RunPython(backfill_not_started, reverse_not_started),
    ]
