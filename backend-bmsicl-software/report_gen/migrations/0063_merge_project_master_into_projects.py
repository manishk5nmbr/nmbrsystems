"""Fold rg_project_master into rg_projects, then drop rg_project_master.

rg_project_master was a 1:1 copy of the rg_projects identity columns, kept in
step by sync_project_into_master(). Only project_letter_date lived there alone.

project_letter_date is copied onto rg_projects, and any other master value
fills the rg_projects column where that is empty.

Reverse recreates rg_project_master and fills it from rg_projects.
"""

from django.db import migrations, models

# Columns on both tables, compared value by value.
SHARED_FIELDS = (
    "natural_key",
    "natural_key_collision_seq",
    "facility_type_id",
    "scheme_id",
    "district_id",
    "constituency_id",
    "subdivision_id",
    "block_id",
    "panchayat_id",
    "ward_no",
    "location_text",
    "gps_location",
    "latitude",
    "longitude",
    "project_group_name",
    "project_name",
    "description",
    "project_letter_num",
    "project_letter_date",
    "major_project_class",
    "status",
    "count_in_rollups",
)

# Identity of the row; never overwritten from the master copy.
NEVER_FILL = {"natural_key", "natural_key_collision_seq", "count_in_rollups"}


def _empty(value):
    return value is None or (isinstance(value, str) and not value.strip())


def _letter_num_taken(Project, value, project_id):
    return (
        Project.objects.exclude(pk=project_id)
        .filter(project_letter_num__iexact=value)
        .exists()
    )


def merge_master_into_projects(apps, schema_editor):
    Project = apps.get_model("report_gen", "Project")
    ProjectMaster = apps.get_model("report_gen", "ProjectMaster")

    projects = Project.objects.in_bulk(
        list(ProjectMaster.objects.values_list("pk", flat=True))
    )
    for master in ProjectMaster.objects.all().iterator(chunk_size=500):
        project = projects.get(master.pk)
        if project is None:
            continue
        updates = {}
        for name in SHARED_FIELDS:
            master_value = getattr(master, name)
            if name in NEVER_FILL or _empty(master_value):
                continue
            if not _empty(getattr(project, name)):
                continue
            if name == "project_letter_num" and _letter_num_taken(
                Project, master_value, project.pk
            ):
                continue
            updates[name] = master_value
        if updates:
            Project.objects.filter(pk=project.pk).update(**updates)


def rebuild_master_from_projects(apps, schema_editor):
    Project = apps.get_model("report_gen", "Project")
    ProjectMaster = apps.get_model("report_gen", "ProjectMaster")
    batch = []
    for project in Project.objects.all().iterator(chunk_size=500):
        values = {name: getattr(project, name) for name in SHARED_FIELDS}
        values["created_date"] = project.created_date
        values["updated_date"] = project.updated_date
        batch.append(ProjectMaster(project_id=project.pk, **values))
        if len(batch) >= 500:
            ProjectMaster.objects.bulk_create(batch)
            batch.clear()
    if batch:
        ProjectMaster.objects.bulk_create(batch)


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0062_agreement_bid_check_eot_event_attachment"),
    ]

    operations = [
        migrations.AddField(
            model_name="project",
            name="project_letter_date",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.RunPython(
            merge_master_into_projects, rebuild_master_from_projects
        ),
        migrations.DeleteModel(
            name="ProjectMaster",
        ),
    ]
