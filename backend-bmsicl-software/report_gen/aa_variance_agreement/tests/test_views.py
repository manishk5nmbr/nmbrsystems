from io import BytesIO
from unittest.mock import Mock, patch

from django.contrib.auth.models import AnonymousUser
from django.http import JsonResponse, HttpResponse
from django.test import TestCase, RequestFactory

from report_gen.views import (
    aa_variance_agreement_dashboard,
    aa_variance_agreement_dashboard_export,
)


class AAVarianceAgreementDashboardViewTests(TestCase):

    def setUp(self):
        self.factory = RequestFactory()
        self.user = Mock()
        self.user.is_authenticated = True

        self.filters = {
            "scheme": None,
            "district": None,
            "financial_year": "2025-26",
        }

        self.dashboard_data = {
            "summary": {
                "total_projects": 2,
                "total_aa_amount": 20000000.0,
                "total_agreement_amount": 18000000.0,
                "tender_saving_amount": 2000000.0,
                "tender_saving_percent": 10.0,
            },
            "scheme_wise": [],
            "district_wise": [],
            "project_wise": [],
            "project_plot": [],
            "no_aa_date_count": 0,
            "filters": {
                "schemes": [],
                "districts": [],
            },
        }

    @patch("report_gen.views.AAVarianceAgreementService.dashboard")
    @patch("report_gen.views._get_filters")
    def test_dashboard_success(
        self,
        mock_get_filters,
        mock_dashboard,
    ):
        mock_get_filters.return_value = self.filters
        mock_dashboard.return_value = self.dashboard_data

        request = self.factory.get("/api/app/report-gen/aa-variance-agreement/")
        request.user = self.user

        response = aa_variance_agreement_dashboard(request)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")

        mock_dashboard.assert_called_once_with(
            filters=self.filters,
            user=self.user,
        )

    @patch("report_gen.views.AAVarianceAgreementService.dashboard")
    @patch("report_gen.views._get_filters")
    def test_dashboard_value_error(
        self,
        mock_get_filters,
        mock_dashboard,
    ):
        mock_get_filters.return_value = self.filters
        mock_dashboard.side_effect = ValueError("Invalid financial year")

        request = self.factory.get("/api/app/report-gen/aa-variance-agreement/")
        request.user = self.user

        response = aa_variance_agreement_dashboard(request)

        self.assertEqual(response.status_code, 400)

    @patch("report_gen.views.AAVarianceAgreementService.dashboard")
    @patch("report_gen.views._get_filters")
    def test_dashboard_database_error(
        self,
        mock_get_filters,
        mock_dashboard,
    ):
        mock_get_filters.return_value = self.filters
        mock_dashboard.side_effect = Exception("Database error")

        request = self.factory.get("/api/app/report-gen/aa-variance-agreement/")
        request.user = self.user

        response = aa_variance_agreement_dashboard(request)

        self.assertEqual(response.status_code, 500)

    @patch("report_gen.views.AAVarianceAgreementService.project_rows")
    @patch("report_gen.views.AAVarianceAgreementService.base_queryset")
    @patch("report_gen.views._get_filters")
    def test_dashboard_export_success(
        self,
        mock_get_filters,
        mock_base_queryset,
        mock_project_rows,
    ):
        mock_get_filters.return_value = self.filters
        mock_base_queryset.return_value = Mock()

        mock_project_rows.return_value = [
            {
                "project_code": "P001",
                "project_name": "Test Project",
                "scheme": "Test Scheme",
                "district": "Patna",
                "aa_amount": 10000000.0,
                "revised_aa_amount": 11000000.0,
                "agreement_amount": 9000000.0,
                "variance_amount": -1000000.0,
                "variance_percent": -10.0,
                "agreement_above_aa": False,
                "has_agreement": True,
            }
        ]

        request = self.factory.get(
            "/api/app/report-gen/aa-variance-agreement/export/"
        )
        request.user = self.user

        response = aa_variance_agreement_dashboard_export(request)

        self.assertEqual(response.status_code, 200)
        self.assertIsInstance(response, HttpResponse)

        self.assertEqual(
            response["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

        self.assertIn(
            "AA_Agreement_Dashboard.xlsx",
            response["Content-Disposition"],
        )

        mock_base_queryset.assert_called_once_with(
            user=self.user,
            scheme_id=self.filters["scheme"],
            district_id=self.filters["district"],
            financial_year=self.filters["financial_year"],
        )

        mock_project_rows.assert_called_once()

        # Verify that the response contains an actual Excel workbook.
        from openpyxl import load_workbook

        workbook = load_workbook(BytesIO(response.content))
        worksheet = workbook.active

        self.assertEqual(worksheet.title, "AA vs Agreement")
        self.assertEqual(worksheet.max_row, 2)
        self.assertEqual(worksheet["A2"].value, "P001")
        self.assertEqual(worksheet["E2"].value, 1.0)
        self.assertEqual(worksheet["G2"].value, 0.9)

    @patch("report_gen.views.AAVarianceAgreementService.base_queryset")
    @patch("report_gen.views._get_filters")
    def test_dashboard_export_value_error(
        self,
        mock_get_filters,
        mock_base_queryset,
    ):
        mock_get_filters.return_value = self.filters
        mock_base_queryset.side_effect = ValueError("Invalid financial year")

        request = self.factory.get(
            "/api/app/report-gen/aa-variance-agreement/export/"
        )
        request.user = self.user

        response = aa_variance_agreement_dashboard_export(request)

        self.assertEqual(response.status_code, 400)

    @patch("report_gen.views.AAVarianceAgreementService.base_queryset")
    @patch("report_gen.views._get_filters")
    def test_dashboard_export_database_error(
        self,
        mock_get_filters,
        mock_base_queryset,
    ):
        mock_get_filters.return_value = self.filters
        mock_base_queryset.side_effect = Exception("Database error")

        request = self.factory.get(
            "/api/app/report-gen/aa-variance-agreement/export/"
        )
        request.user = self.user

        response = aa_variance_agreement_dashboard_export(request)

        self.assertEqual(response.status_code, 500)