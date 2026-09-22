from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0040_consultant_types_and_ward_no"),
    ]

    operations = [
        migrations.RenameModel(
            old_name="ProjectConsultant",
            new_name="ConsultantMaster",
        ),
        migrations.AlterModelTable(
            name="consultantmaster",
            table="rg_consultant_master",
        ),
        migrations.RemoveConstraint(
            model_name="consultantmaster",
            name="rg_project_consultants_cin_no_uniq",
        ),
        migrations.RemoveConstraint(
            model_name="consultantmaster",
            name="rg_project_consultants_pan_no_uniq",
        ),
        migrations.RemoveConstraint(
            model_name="consultantmaster",
            name="rg_project_consultants_gst_no_uniq",
        ),
        migrations.RemoveConstraint(
            model_name="consultantmaster",
            name="rg_project_consultants_aadhar_no_uniq",
        ),
        migrations.AddConstraint(
            model_name="consultantmaster",
            constraint=models.UniqueConstraint(
                condition=models.Q(("cin_no", ""), _negated=True),
                fields=("cin_no",),
                name="rg_consultant_master_cin_no_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="consultantmaster",
            constraint=models.UniqueConstraint(
                condition=models.Q(("pan_no", ""), _negated=True),
                fields=("pan_no",),
                name="rg_consultant_master_pan_no_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="consultantmaster",
            constraint=models.UniqueConstraint(
                condition=models.Q(("gst_no", ""), _negated=True),
                fields=("gst_no",),
                name="rg_consultant_master_gst_no_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="consultantmaster",
            constraint=models.UniqueConstraint(
                condition=models.Q(("aadhar_no", ""), _negated=True),
                fields=("aadhar_no",),
                name="rg_consultant_master_aadhar_no_uniq",
            ),
        ),
    ]
