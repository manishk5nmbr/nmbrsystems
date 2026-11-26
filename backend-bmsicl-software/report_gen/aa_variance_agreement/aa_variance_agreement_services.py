from datetime import date
from decimal import Decimal

from django.db.models import (
    OuterRef,
    Subquery,
    DecimalField,
    Q,
    Value,

)
from django.db.models.functions import Coalesce, NullIf

from report_gen.models import (
    Project,
    Scheme,
    District,
    AdministrativeApproval,
    AdministrativeRevision,
    ProjectAgreement,
    UserDistrictAccess,
)

MONEY_FIELD = DecimalField(max_digits=20, decimal_places=2)
ZERO = Value(Decimal("0.00"), output_field=MONEY_FIELD)

def get_authorized_district_ids(user):
    if user.is_superuser or user.is_staff:
        return District.objects.values_list(
            "id", flat=True
        )

    return UserDistrictAccess.objects.filter(
        user=user
    ).values_list(
        "district_id", flat=True
    )

def apply_user_project_scope(queryset, user):
    authorized_district_ids = get_authorized_district_ids(user)

    return queryset.filter(
        district_id__in=authorized_district_ids
    )

class AAVarianceAgreementService:

    @staticmethod
    def financial_year_range(financial_year):
        """
        Example: 2025-26
        Returns 1 April 2025 to 31 March 2026.
        """
        if not financial_year:
            return None, None

        try:
            start_year = int(financial_year.split("-")[0])
        except (ValueError, IndexError):
            raise ValueError("Invalid financial year")
        
        return (
            date(start_year, 4, 1),
            date(start_year + 1, 3, 31),
        )

    @classmethod
    def base_queryset(
        cls,
        user,
        scheme_id=None,
        district_id=None,
        financial_year=None,
        include_no_aa_date=False,
    ):
        aa_date_start, aa_date_end = cls.financial_year_range(
            financial_year
        )

        aa = AdministrativeApproval.objects.filter(
            project_id=OuterRef("pk")
        ).order_by("-approval_date", "-id")

        revision = AdministrativeRevision.objects.filter(
            project_id=OuterRef("pk")
        ).order_by("-letter_date", "-id")

        agreement = ProjectAgreement.objects.filter(
            project_id=OuterRef("pk")
        ).order_by("-agreement_date", "-id")

        qs = Project.objects.filter(count_in_rollups=True)
        
        qs = apply_user_project_scope(qs, user)

        if scheme_id:
            qs = qs.filter(scheme_id=scheme_id)
        
        if district_id:
            qs = qs.filter(district_id=district_id)
        
        qs = qs.annotate(
            dashboard_aa=Subquery(
                aa.values("amount")[:1],
                output_field=MONEY_FIELD,
            ),
            dashboard_aa_date=Subquery(
                aa.values("approval_date")[:1],
            ),
            dashboard_revised_aa=Subquery(
                revision.values("revised_amount")[:1],
                output_field=MONEY_FIELD,
            ),
            dashboard_agreement=Subquery(
                agreement.values("agreement_amount")[:1],
                output_field=MONEY_FIELD,
            ),
            dashboard_agreement_date=Subquery(
                agreement.values("agreement_date")[:1],
            ),
        )

        if aa_date_start and aa_date_end:

            date_filter = Q(
                dashboard_aa_date__gte=aa_date_start,
                dashboard_aa_date__lte=aa_date_end,
            )

            if include_no_aa_date:
                date_filter |= Q(dashboard_aa_date__isnull=True)

            qs = qs.filter(date_filter)
        
        return qs.select_related(
            "district",
            "scheme",
        )

    @staticmethod
    def amount(value):
        return value if value is not None else Decimal("0.00")

    @classmethod
    def project_rows(cls, queryset):
        rows = []

        for project in queryset.iterator():
            aa = cls.amount(project.dashboard_aa)
            revised = cls.amount(project.dashboard_revised_aa)
            agreement = cls.amount(project.dashboard_agreement)

            variance = (
                ((agreement - aa) / aa) * Decimal("100")
                if aa else None
            )

            rows.append({
                "project_id": project.id,
                "project_code": project.project_code or "",
                "project_name": project.project_name,
                "scheme": (
                    project.scheme.name_en
                    if project.scheme_id else "Unassigned"
                ),
                "scheme_id": project.scheme_id,
                "district": (
                    project.district.name_en
                    if project.district_id else "Unassigned"
                ),
                "district_id": project.district_id,
                "aa_amount": float(aa),
                "revised_aa_amount": (
                    float(revised)
                    if project.dashboard_revised_aa is not None
                    else None
                ),
                "agreement_amount": (
                    float(agreement)
                    if project.dashboard_agreement is not None
                    else None
                ),
                "variance_amount": float(agreement - aa),
                "variance_percent": (
                    float(variance) if variance is not None else None
                ),
                "agreement_above_aa": agreement > aa and aa > 0,
                "has_agreement": (
                    project.dashboard_agreement is not None
                ),
                "aa_date": (
                    project.dashboard_aa_date.isoformat()
                    if project.dashboard_aa_date else None
                ),
            })

        return rows

    @classmethod
    def summary(cls, rows):
        total_aa = sum(
            (
                Decimal(str(r["aa_amount"]))
                for r in rows
            ),
            Decimal("0"),
        )

        # AA amount only for projects having agreements
        savings_aa = sum(
            (
                Decimal(str(r["aa_amount"]))
                for r in rows
                if r["has_agreement"]
            ),
            Decimal("0"),
        )

        total_agreement = sum(
            (
                Decimal(str(r["agreement_amount"]))
                for r in rows
                if r["has_agreement"]
            ),
            Decimal("0"),
        )

        # Savings only for projects having agreements
        savings = savings_aa - total_agreement

        saving_percent = (
            (savings / savings_aa) * Decimal("100")
            if savings_aa else Decimal("0")
        )

        return {
            "total_projects": len(rows),
            "total_aa_amount": round(float(total_aa), 2),
            "total_agreement_amount": round(
                float(total_agreement), 2
            ),
            "tender_saving_amount": round(float(savings), 2),
            "tender_saving_percent": round(
                float(saving_percent), 2
            ),
            "agreement_above_aa_count": sum(
                1 for r in rows if r["agreement_above_aa"]
            ),
            "no_agreement_count": sum(
                1 for r in rows if not r["has_agreement"]
            ),
        }

    @staticmethod
    def group_by(rows, field):
        groups = {}

        for row in rows:
            name = row[field] or "Unassigned"

            if name not in groups:
                groups[name] = {
                    "name": name,
                    "projects": 0,
                    "aa_amount": 0,
                    "revised_aa_amount": 0,
                    "agreement_amount": 0,
                    "agreement_above_aa": 0,
                    "no_agreement": 0,
                }

            item = groups[name]
            item["projects"] += 1
            item["aa_amount"] += row["aa_amount"]
            item["revised_aa_amount"] += (
                row["revised_aa_amount"] or 0
            )
            item["agreement_amount"] += (
                row["agreement_amount"] or 0
            )
            item["agreement_above_aa"] += int(
                row["agreement_above_aa"]
            )
            item["no_agreement"] += int(
                not row["has_agreement"]
            )

        result = list(groups.values())

        for item in result:
            aa = item["aa_amount"]
            agreement = item["agreement_amount"]

            item["variance_percent"] = (
                round((agreement - aa) / aa * 100, 2)
                if aa else None
            )

            for key in (
                "aa_amount",
                "revised_aa_amount",
                "agreement_amount",
            ):
                item[key] = round(item[key], 2)

        return sorted(
            result,
            key=lambda x: x["aa_amount"],
            reverse=True,
        )

    @classmethod
    def dashboard(cls, filters=None, user=None):
        filters = filters or {}

        # Main dashboard queryset
        queryset = cls.base_queryset(
            user=user,
            scheme_id=filters.get("scheme"),
            district_id=filters.get("district"),
            financial_year=filters.get("financial_year"),
        )

        rows = cls.project_rows(queryset)
        
        # Separate count of projects without AA dates.
        # Do not apply financial-year filtering here.
        no_aa_date_queryset = cls.base_queryset(
            user=user,
            scheme_id=filters.get("scheme"),
            district_id=filters.get("district"),
        ).filter(dashboard_aa_date__isnull=True)

        no_aa_date_count = no_aa_date_queryset.count()
        
        return {
            "summary": cls.summary(rows),
            "no_aa_date_count": no_aa_date_count,
            "scheme_wise": cls.group_by(rows, "scheme"),
            "district_wise": cls.group_by(rows, "district"),
            "project_wise": rows,

            "project_plot": [
                {
                    "project_id": r["project_id"],
                    "project_name": r["project_name"],
                    "aa_amount": r["aa_amount"],
                    "agreement_amount": r["agreement_amount"],
                    "variance_percent": r["variance_percent"],
                    "agreement_above_aa": r["agreement_above_aa"],
                }
                for r in rows
                if r["has_agreement"]
            ],

            "filters": {
                "schemes": list(
                    Scheme.objects.order_by("name_en").values(
                        "id", "name_en"
                    )
                ),
                "districts": list(
                    District.objects.filter(
                        id__in=get_authorized_district_ids(user)
                    ).order_by("name_en").values(
                        "id", "name_en"
                    )
                ),
            },
        }