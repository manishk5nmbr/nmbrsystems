from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0005_drop_alias_tables"),
    ]

    operations = [
        migrations.AddField(
            model_name="project",
            name="sanction_number",
            field=models.CharField(blank=True, max_length=80, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="project",
            name="revised_aa_amount_rupees",
            field=models.DecimalField(
                blank=True, decimal_places=2, max_digits=18, null=True
            ),
        ),
        migrations.AddField(
            model_name="project",
            name="revised_aa_amount_raw",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="project",
            name="nit_publish_date_raw",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="project",
            name="tec_completed_raw",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="project",
            name="financial_complete_raw",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="project",
            name="loa_issued_raw",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="project",
            name="duration_months_raw",
            field=models.CharField(blank=True, max_length=80),
        ),
        migrations.AddField(
            model_name="contract",
            name="revised_amount_rupees",
            field=models.DecimalField(
                blank=True, decimal_places=2, max_digits=18, null=True
            ),
        ),
        migrations.AddField(
            model_name="contract",
            name="revised_amount_raw",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="contract",
            name="agreement_date_raw",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="contract",
            name="work_order_date_raw",
            field=models.CharField(blank=True, max_length=255),
        ),
    ]
