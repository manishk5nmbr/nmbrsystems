
from datetime import date
from decimal import Decimal

from django.test import TestCase

from report_gen.models import (
    Project,
    Scheme,
    District,
    AdministrativeApproval,
    AdministrativeRevision,
    ProjectAgreement,
)

from report_gen.aa_variance_agreement.aa_variance_agreement_services import (
    AAVarianceAgreementService
)


class AAVarianceAgreementServiceTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.scheme = Scheme.objects.create(
            name_en="Health Scheme"
        )

        cls.district = District.objects.create(
            name_en="Patna"
        )

        cls.project = Project.objects.create(
            project_name="Hospital Project",
            project_code="P001",
            scheme=cls.scheme,
            district=cls.district,
            count_in_rollups=True,
        )

        AdministrativeApproval.objects.create(
            project=cls.project,
            amount=Decimal("10000000.00"),
            approval_date=date(2025, 5, 10),
        )

        AdministrativeRevision.objects.create(
            project=cls.project,
            revised_amount=Decimal("11000000.00"),
            letter_date=date(2025, 6, 10),
        )

        ProjectAgreement.objects.create(
            project=cls.project,
            agreement_amount=Decimal("8000000.00"),
            agreement_date=date(2025, 7, 10),
        )

    # ==============================================
    # FINANCIAL YEAR
    # ==============================================

    def test_financial_year_range(self):
        start, end = (
            AAVarianceAgreementService.financial_year_range(
                "2025-26"
            )
        )

        self.assertEqual(start, date(2025, 4, 1))
        self.assertEqual(end, date(2026, 3, 31))

    def test_financial_year_without_value(self):
        result = AAVarianceAgreementService.financial_year_range(
            None
        )

        self.assertEqual(result, (None, None))

    def test_invalid_financial_year(self):
        with self.assertRaises(ValueError):
            AAVarianceAgreementService.financial_year_range(
                "invalid"
            )

    # ==============================================
    # AMOUNT
    # ==============================================

    def test_amount_returns_original_value(self):
        result = AAVarianceAgreementService.amount(
            Decimal("100.00")
        )

        self.assertEqual(result, Decimal("100.00"))

    def test_amount_returns_zero_for_none(self):
        result = AAVarianceAgreementService.amount(None)

        self.assertEqual(result, Decimal("0.00"))

    # ==============================================
    # BASE QUERYSET
    # ==============================================

    def test_base_queryset_returns_rollup_projects(self):

        queryset = AAVarianceAgreementService.base_queryset()

        self.assertTrue(
            queryset.filter(id=self.project.id).exists()
        )

    def test_base_queryset_filters_by_scheme(self):

        queryset = AAVarianceAgreementService.base_queryset(
            scheme_id=self.scheme.id
        )

        self.assertTrue(
            queryset.filter(id=self.project.id).exists()
        )

    def test_base_queryset_filters_by_district(self):

        queryset = AAVarianceAgreementService.base_queryset(
            district_id=self.district.id
        )

        self.assertTrue(
            queryset.filter(id=self.project.id).exists()
        )

    def test_base_queryset_filters_by_financial_year(self):

        queryset = AAVarianceAgreementService.base_queryset(
            financial_year="2025-26"
        )

        self.assertTrue(
            queryset.filter(id=self.project.id).exists()
        )

    def test_base_queryset_excludes_projects_outside_financial_year(self):

        queryset = AAVarianceAgreementService.base_queryset(
            financial_year="2026-27"
        )

        self.assertFalse(
            queryset.filter(id=self.project.id).exists()
        )

    # ==============================================
    # PROJECT ROWS
    # ==============================================

    def test_project_rows(self):

        queryset = AAVarianceAgreementService.base_queryset()

        rows = AAVarianceAgreementService.project_rows(
            queryset
        )

        self.assertEqual(len(rows), 1)

        row = rows[0]

        self.assertEqual(row["project_id"], self.project.id)
        self.assertEqual(row["project_name"], "Hospital Project")
        self.assertEqual(row["project_code"], "P001")

        self.assertEqual(row["aa_amount"], 10000000.0)
        self.assertEqual(row["revised_aa_amount"], 11000000.0)
        self.assertEqual(row["agreement_amount"], 8000000.0)

        self.assertEqual(row["variance_amount"], -2000000.0)
        self.assertEqual(row["variance_percent"], -20.0)

        self.assertFalse(row["agreement_above_aa"])
        self.assertTrue(row["has_agreement"])

    def test_project_rows_contains_aa_date(self):

        queryset = AAVarianceAgreementService.base_queryset()

        rows = AAVarianceAgreementService.project_rows(
            queryset
        )

        self.assertEqual(
            rows[0]["aa_date"],
            "2025-05-10"
        )

    # ==============================================
    # SUMMARY
    # ==============================================

    def test_summary_calculations(self):

        rows = [
            {
                "aa_amount": 10000000,
                "agreement_amount": 8000000,
                "agreement_above_aa": False,
                "has_agreement": True,
            },
            {
                "aa_amount": 5000000,
                "agreement_amount": 6000000,
                "agreement_above_aa": True,
                "has_agreement": True,
            },
        ]

        result = AAVarianceAgreementService.summary(rows)

        self.assertEqual(result["total_projects"], 2)

        self.assertEqual(
            result["total_aa_amount"],
            15000000.0
        )

        self.assertEqual(
            result["total_agreement_amount"],
            14000000.0
        )

        self.assertEqual(
            result["tender_saving_amount"],
            1000000.0
        )

        self.assertEqual(
            result["tender_saving_percent"],
            round(1000000 / 15000000 * 100, 2)
        )

        self.assertEqual(
            result["agreement_above_aa_count"],
            1
        )

        self.assertEqual(
            result["no_agreement_count"],
            0
        )

    def test_summary_handles_no_agreement(self):

        rows = [
            {
                "aa_amount": 100000,
                "agreement_amount": None,
                "agreement_above_aa": False,
                "has_agreement": False,
            }
        ]

        result = AAVarianceAgreementService.summary(rows)

        self.assertEqual(
            result["total_agreement_amount"],
            0.0
        )

        self.assertEqual(
            result["no_agreement_count"],
            1
        )

    def test_summary_handles_zero_aa(self):

        rows = [
            {
                "aa_amount": 0,
                "agreement_amount": 0,
                "agreement_above_aa": False,
                "has_agreement": False,
            }
        ]

        result = AAVarianceAgreementService.summary(rows)

        self.assertEqual(
            result["tender_saving_percent"],
            0.0
        )

    # ==============================================
    # GROUP BY
    # ==============================================

    def test_group_by_scheme(self):

        rows = [
            {
                "scheme": "Health Scheme",
                "aa_amount": 10000000,
                "revised_aa_amount": 11000000,
                "agreement_amount": 8000000,
                "agreement_above_aa": False,
                "has_agreement": True,
            },
            {
                "scheme": "Health Scheme",
                "aa_amount": 5000000,
                "revised_aa_amount": 5500000,
                "agreement_amount": 6000000,
                "agreement_above_aa": True,
                "has_agreement": True,
            },
        ]

        result = AAVarianceAgreementService.group_by(
            rows,
            "scheme"
        )

        self.assertEqual(len(result), 1)

        self.assertEqual(
            result[0]["name"],
            "Health Scheme"
        )

        self.assertEqual(result[0]["projects"], 2)

        self.assertEqual(
            result[0]["aa_amount"],
            15000000
        )

        self.assertEqual(
            result[0]["agreement_amount"],
            14000000
        )

        self.assertEqual(
            result[0]["variance_percent"],
            round(-1000000 / 15000000 * 100, 2)
        )

    def test_group_by_handles_unassigned(self):

        rows = [
            {
                "scheme": None,
                "aa_amount": 100,
                "revised_aa_amount": None,
                "agreement_amount": None,
                "agreement_above_aa": False,
                "has_agreement": False,
            }
        ]

        result = AAVarianceAgreementService.group_by(
            rows,
            "scheme"
        )

        self.assertEqual(result[0]["name"], "Unassigned")
        self.assertEqual(result[0]["projects"], 1)

    def test_group_by_sorts_by_aa_amount_descending(self):

        rows = [
            {
                "scheme": "Scheme A",
                "aa_amount": 100,
                "revised_aa_amount": 100,
                "agreement_amount": 80,
                "agreement_above_aa": False,
                "has_agreement": True,
            },
            {
                "scheme": "Scheme B",
                "aa_amount": 500,
                "revised_aa_amount": 500,
                "agreement_amount": 400,
                "agreement_above_aa": False,
                "has_agreement": True,
            },
        ]

        result = AAVarianceAgreementService.group_by(
            rows,
            "scheme"
        )

        self.assertEqual(result[0]["name"], "Scheme B")

    # ==============================================
    # COMPLETE DASHBOARD
    # ==============================================

    def test_dashboard_response(self):

        result = AAVarianceAgreementService.dashboard()

        self.assertIn("summary", result)
        self.assertIn("scheme_wise", result)
        self.assertIn("district_wise", result)
        self.assertIn("project_wise", result)
        self.assertIn("project_plot", result)
        self.assertIn("filters", result)

        self.assertEqual(
            result["summary"]["total_projects"],
            1
        )

        self.assertEqual(
            len(result["project_wise"]),
            1
        )

        self.assertEqual(
            result["project_wise"][0]["project_name"],
            "Hospital Project"
        )

    def test_dashboard_with_scheme_filter(self):

        result = AAVarianceAgreementService.dashboard({
            "scheme": self.scheme.id
        })

        self.assertEqual(
            result["summary"]["total_projects"],
            1
        )

    def test_dashboard_with_district_filter(self):

        result = AAVarianceAgreementService.dashboard({
            "district": self.district.id
        })

        self.assertEqual(
            result["summary"]["total_projects"],
            1
        )

    def test_dashboard_with_financial_year_filter(self):

        result = AAVarianceAgreementService.dashboard({
            "financial_year": "2025-26"
        })

        self.assertEqual(
            result["summary"]["total_projects"],
            1
        )
