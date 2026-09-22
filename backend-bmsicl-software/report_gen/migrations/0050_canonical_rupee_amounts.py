from decimal import Decimal

from django.db import migrations
from django.db.models import F, Q

# Lifecycle rows were historically entered in crore. Convert those to rupees.
# Production may already hold rupee figures (imports / mixed entry). Multiplying
# those by 1 Cr either overflows Numeric(18,2) or silently corrupts mid-size
# rupee amounts that still fit after the multiply.
CR_TO_RUPEES = Decimal("10000000")
# Same rule as report_gen.parser.RUPEE_AMOUNT_THRESHOLD.
ALREADY_RUPEES_MIN = Decimal("100000")

MODEL_FIELDS = {
    "TechnicalApproval": ("amount",),
    "AdministrativeApproval": ("amount",),
    "TechnicalSanction": ("amount",),
    "BoqDetail": ("amount",),
    "PreliminaryProjectDetail": ("amount",),
    "ProjectDpr": ("amount",),
    "AdministrativeRevision": ("revised_amount",),
    "TechnicalRevision": ("revised_amount",),
    "TenderDetail": ("agreement_amount", "security_deposit_amount"),
    "ProjectAgreement": ("agreement_amount", "security_deposit_amount"),
    "FinancialProjection": (
        "assumed_expenditure_amount",
        "actual_expenditure_amount",
        "difference_amount",
    ),
}


def _still_crore(field: str) -> Q:
    return Q(**{f"{field}__gt": -ALREADY_RUPEES_MIN}) & Q(
        **{f"{field}__lt": ALREADY_RUPEES_MIN}
    )


def _already_rupees(field: str) -> Q:
    return Q(**{f"{field}__lte": -ALREADY_RUPEES_MIN}) | Q(
        **{f"{field}__gte": ALREADY_RUPEES_MIN}
    )


def scale_amounts(apps, factor, *, to_rupees: bool):
    for model_name, fields in MODEL_FIELDS.items():
        model = apps.get_model("report_gen", model_name)
        for field in fields:
            qs = model.objects.filter(**{f"{field}__isnull": False})
            if to_rupees:
                # Only scale crore-sized values; leave rupee-sized rows alone.
                qs = qs.filter(_still_crore(field))
                db_field = model._meta.get_field(field)
                limit = Decimal(10) ** (db_field.max_digits - db_field.decimal_places)
                safe_bound = limit / factor
                qs = qs.filter(**{f"{field}__gt": -safe_bound, f"{field}__lt": safe_bound})
            else:
                qs = qs.filter(_already_rupees(field))
            qs.update(**{field: F(field) * factor})


def to_rupees(apps, schema_editor):
    scale_amounts(apps, CR_TO_RUPEES, to_rupees=True)


def to_crore(apps, schema_editor):
    scale_amounts(apps, Decimal("1") / CR_TO_RUPEES, to_rupees=False)


class Migration(migrations.Migration):
    dependencies = [
        ("report_gen", "0049_agreements_and_financial_projections"),
    ]

    operations = [
        migrations.RunPython(to_rupees, to_crore),
    ]
