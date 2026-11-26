
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase

from report_gen.aa_variance_agreement.aa_variance_agreement_services import (
    AAVarianceAgreementService,
)

class AAVarianceAgreementServiceTests(SimpleTestCase):

    # --------------------------------------------------
    # FINANCIAL YEAR RANGE
    # --------------------------------------------------

    def test_financial_year_range_valid(self):
        start, end = (
            AAVarianceAgreementService.financial_year_range(
                "2025-26"
            )
        )

        self.assertEqual(start, date(2025, 4, 1))
        self.assertEqual(end, date(2026, 3, 31))

    def test_financial_year_range_empty(self):
        start, end = (
            AAVarianceAgreementService.financial_year_range("")
        )

        self.assertIsNone(start)
        self.assertIsNone(end)

    def test_financial_year_range_invalid(self):
        with self.assertRaises(ValueError):
            AAVarianceAgreementService.financial_year_range(
                "invalid"
            )

    # --------------------------------------------------
    # AMOUNT
    # --------------------------------------------------

    def test_amount_returns_value(self):
        result = AAVarianceAgreementService.amount(
            Decimal("1000.50")
        )

        self.assertEqual(result, Decimal("1000.50"))

    def test_amount_returns_zero_for_none(self):
        result = AAVarianceAgreementService.amount(None)

        self.assertEqual(result, Decimal("0.00"))

    # --------------------------------------------------
    # PROJECT ROWS
    # --------------------------------------------------

    def test_project_rows_with_agreement(self):

        project = SimpleNamespace(
            id=1,
            project_code="P001",
            project_name="Road Construction",
            scheme_id=10,
            scheme=SimpleNamespace(name_en="Road Scheme"),
            district_id=20,
            district=SimpleNamespace(name_en="Patna"),
            dashboard_aa=Decimal("10000000.00"),
            dashboard_revised_aa=Decimal("11000000.00"),
            dashboard_agreement=Decimal("8000000.00"),
            dashboard_aa_date=date(2025, 5, 10),
        )

        queryset = SimpleNamespace(
            iterator=lambda: iter([project])
        )

        rows = AAVarianceAgreementService.project_rows(
            queryset
        )

        self.assertEqual(len(rows), 1)

        row = rows[0]

        self.assertEqual(row["project_id"], 1)
        self.assertEqual(row["project_code"], "P001")
        self.assertEqual(row["project_name"], "Road Construction")
        self.assertEqual(row["scheme"], "Road Scheme")
        self.assertEqual(row["district"], "Patna")

        self.assertEqual(row["aa_amount"], 10000000.0)
        self.assertEqual(row["revised_aa_amount"], 11000000.0)
        self.assertEqual(row["agreement_amount"], 8000000.0)

        self.assertEqual(row["variance_amount"], -2000000.0)
        self.assertEqual(row["variance_percent"], -20.0)

        self.assertTrue(row["has_agreement"])
        self.assertFalse(row["agreement_above_aa"])

    def test_project_rows_without_agreement(self):

        project = SimpleNamespace(
            id=2,
            project_code="P002",
            project_name="Bridge Construction",
            scheme_id=None,
            scheme=None,
            district_id=None,
            district=None,
            dashboard_aa=Decimal("5000000.00"),
            dashboard_revised_aa=None,
            dashboard_agreement=None,
            dashboard_aa_date=None,
        )

        queryset = SimpleNamespace(
            iterator=lambda: iter([project])
        )

        rows = AAVarianceAgreementService.project_rows(
            queryset
        )

        row = rows[0]

        self.assertEqual(row["scheme"], "Unassigned")
        self.assertEqual(row["district"], "Unassigned")

        self.assertEqual(row["aa_amount"], 5000000.0)
        self.assertIsNone(row["revised_aa_amount"])
        self.assertIsNone(row["agreement_amount"])

        self.assertEqual(row["variance_amount"], -5000000.0)
        self.assertEqual(row["variance_percent"], -100.0)

        self.assertFalse(row["has_agreement"])

    def test_project_rows_zero_aa_amount(self):

        project = SimpleNamespace(
            id=3,
            project_code="P003",
            project_name="Test Project",
            scheme_id=None,
            scheme=None,
            district_id=None,
            district=None,
            dashboard_aa=Decimal("0.00"),
            dashboard_revised_aa=None,
            dashboard_agreement=Decimal("1000.00"),
            dashboard_aa_date=None,
        )

        queryset = SimpleNamespace(
            iterator=lambda: iter([project])
        )

        rows = AAVarianceAgreementService.project_rows(
            queryset
        )

        self.assertIsNone(rows[0]["variance_percent"])
        self.assertFalse(rows[0]["agreement_above_aa"])

    # --------------------------------------------------
    # SUMMARY
    # --------------------------------------------------

    def test_summary_calculations(self):

        rows = [
            {
                "aa_amount": 10000000.0,
                "agreement_amount": 8000000.0,
                "has_agreement": True,
                "agreement_above_aa": False,
            },
            {
                "aa_amount": 5000000.0,
                "agreement_amount": 6000000.0,
                "has_agreement": True,
                "agreement_above_aa": True,
            },
            {
                "aa_amount": 3000000.0,
                "agreement_amount": None,
                "has_agreement": False,
                "agreement_above_aa": False,
            },
        ]

        result = AAVarianceAgreementService.summary(rows)

        self.assertEqual(result["total_projects"], 3)
        self.assertEqual(result["total_aa_amount"], 18000000.0)
        self.assertEqual(result["total_agreement_amount"], 14000000.0)

        self.assertEqual(result["tender_saving_amount"], 1000000.0)
        self.assertEqual(result["tender_saving_percent"], 6.67)

        self.assertEqual(result["agreement_above_aa_count"], 1)
        self.assertEqual(result["no_agreement_count"], 1)

    def test_summary_without_agreements(self):

        rows = [
            {
                "aa_amount": 5000000.0,
                "agreement_amount": None,
                "has_agreement": False,
                "agreement_above_aa": False,
            }
        ]

        result = AAVarianceAgreementService.summary(rows)

        self.assertEqual(result["total_projects"], 1)
        self.assertEqual(result["total_aa_amount"], 5000000.0)
        self.assertEqual(result["total_agreement_amount"], 0.0)
        self.assertEqual(result["tender_saving_amount"], 0.0)
        self.assertEqual(result["tender_saving_percent"], 0.0)
        self.assertEqual(result["no_agreement_count"], 1)

    # --------------------------------------------------
    # GROUP BY
    # --------------------------------------------------

    def test_group_by_district(self):

        rows = [
            {
                "district": "Patna",
                "aa_amount": 10000000.0,
                "revised_aa_amount": 11000000.0,
                "agreement_amount": 8000000.0,
                "agreement_above_aa": False,
                "has_agreement": True,
            },
            {
                "district": "Patna",
                "aa_amount": 5000000.0,
                "revised_aa_amount": 5500000.0,
                "agreement_amount": 6000000.0,
                "agreement_above_aa": True,
                "has_agreement": True,
            },
            {
                "district": "Gaya",
                "aa_amount": 3000000.0,
                "revised_aa_amount": None,
                "agreement_amount": None,
                "agreement_above_aa": False,
                "has_agreement": False,
            },
        ]

        result = AAVarianceAgreementService.group_by(
            rows, "district"
        )

        self.assertEqual(len(result), 2)

        patna = next(
            item for item in result
            if item["name"] == "Patna"
        )

        self.assertEqual(patna["projects"], 2)
        self.assertEqual(patna["aa_amount"], 15000000.0)
        self.assertEqual(patna["revised_aa_amount"], 16500000.0)
        self.assertEqual(patna["agreement_amount"], 14000000.0)
        self.assertEqual(patna["agreement_above_aa"], 1)
        self.assertEqual(patna["no_agreement"], 0)
        self.assertEqual(patna["variance_percent"], -6.67)

        gaya = next(
            item for item in result
            if item["name"] == "Gaya"
        )

        self.assertEqual(gaya["projects"], 1)
        self.assertEqual(gaya["no_agreement"], 1)
        self.assertEqual(gaya["variance_percent"], -100.0)

    def test_group_by_empty_rows(self):

        result = AAVarianceAgreementService.group_by(
            [], "district"
        )

        self.assertEqual(result, [])
