from django.db import migrations

GPMS_MODELS = [
    "BillProgressUpdate",
    "BillAddition",
    "BillDeduction",
    "ProgressImage",
    "BOQItem",
    "ProgressUpdate",
    "EstimationItem",
    "ProjectDocument",
    "ProjectImage",
    "ProjectMilestone",
    "NITDetail",
    "LOADetail",
    "HindranceRegister",
    "FieldReport",
    "DPRDetail",
    "AgreementDetail",
    "AdministrativeApproval",
    "WorkOrder",
    "WorkStartDetail",
    "TechnicalSanction",
    "Estimation",
    "Bill",
    "Project",
    "AssemblySegment",
    "Block",
    "Department",
    "WorkName",
    "Contractor",
    "DistrictWork",
    "District",
    "MainCategory",
]


class Migration(migrations.Migration):

    dependencies = [
        ("core_app", "0002_project_users"),
    ]

    operations = [migrations.DeleteModel(name=name) for name in GPMS_MODELS]
