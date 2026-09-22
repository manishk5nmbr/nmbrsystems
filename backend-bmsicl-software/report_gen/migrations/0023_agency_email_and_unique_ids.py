from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0022_deactivate_non_india_countries"),
    ]

    operations = [
        migrations.AddField(
            model_name="agency",
            name="email_id",
            field=models.EmailField(blank=True, max_length=254),
        ),
        migrations.AddConstraint(
            model_name="agency",
            constraint=models.UniqueConstraint(
                condition=models.Q(("registration_number", ""), _negated=True),
                fields=("registration_number",),
                name="rg_agencies_registration_number_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="agency",
            constraint=models.UniqueConstraint(
                condition=models.Q(("cin_no", ""), _negated=True),
                fields=("cin_no",),
                name="rg_agencies_cin_no_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="agency",
            constraint=models.UniqueConstraint(
                condition=models.Q(("pan_no", ""), _negated=True),
                fields=("pan_no",),
                name="rg_agencies_pan_no_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="agency",
            constraint=models.UniqueConstraint(
                condition=models.Q(("gst_no", ""), _negated=True),
                fields=("gst_no",),
                name="rg_agencies_gst_no_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="agency",
            constraint=models.UniqueConstraint(
                condition=models.Q(("aadhar_no", ""), _negated=True),
                fields=("aadhar_no",),
                name="rg_agencies_aadhar_no_uniq",
            ),
        ),
    ]
