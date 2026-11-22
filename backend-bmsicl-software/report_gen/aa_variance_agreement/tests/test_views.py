from io import BytesIO
from unittest.mock import patch, Mock

from django.test import SimpleTestCase, RequestFactory
from django.http import JsonResponse

from openpyxl import load_workbook

# Change this import to your actual views.py module
from report_gen import views


class AAVarianceAgreementDashboardViewTests(SimpleTestCase):

    def setUp(self):
        self.factory = RequestFactory()

        self.filters = {
            "scheme": None,
            "district": None,
            "financial_year": "2025-26",
        }

        self.user = Mock()
        self.user.is_authenticated = True

    def get_request(self, url):
        request = self.factory.get(url)
        request.user = self.user
        return request

    # --------------------------------------------------
    # 1. Dashboard API tests
    # --------------------------------------------------

    @patch("report_gen.views._get_filters")
    @patch(
        "report_gen.views.AAVarianceAgreementService.dashboard"
    )
    def test_dashboard_success(
        self,
        mock_dashboard,
        mock_get_filters,
    ):
        expected_data = {
            "summary": {
                "total_aa": 100,
                "total_agreement": 80,
            },
            "projects": [],
        }

        mock_get_filters.return_value = self.filters
        mock_dashboard.return_value = expected_data

        request = self.get_request("/aa-variance-agreement/")

        response = views.aa_variance_agreement_dashboard(
            request
        )

        self.assertEqual(response.status_code, 200)
        self.assertJSONEqual(
            response.content.decode(),
            expected_data,
        )

        mock_get_filters.assert_called_once_with(request)
        mock_dashboard.assert_called_once_with(self.filters)

    @patch("report_gen.views._get_filters")
    @patch(
        "report_gen.views.AAVarianceAgreementService.dashboard"
    )
    def test_dashboard_value_error(
        self,
        mock_dashboard,
        mock_get_filters,
    ):
        mock_get_filters.return_value = self.filters
        mock_dashboard.side_effect = ValueError(
            "Invalid financial year"
        )

        request = self.get_request("/aa-variance-agreement/")

        response = views.aa_variance_agreement_dashboard(
            request
        )

        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content.decode(),
            {"error": "Invalid financial year"},
        )

    @patch("report_gen.views._get_filters")
    @patch(
        "report_gen.views.AAVarianceAgreementService.dashboard"
    )
    def test_dashboard_internal_server_error(
        self,
        mock_dashboard,
        mock_get_filters,
    ):
        mock_get_filters.return_value = self.filters
        mock_dashboard.side_effect = Exception("Database error")

        request = self.get_request("/aa-variance-agreement/")

        response = views.aa_variance_agreement_dashboard(
            request
        )

        self.assertEqual(response.status_code, 500)
        self.assertJSONEqual(
            response.content.decode(),
            {"error": "Unable to load dashboard data"},
        )

    # --------------------------------------------------
    # 2. Dashboard Excel export tests
    # --------------------------------------------------

    @patch("report_gen.views._get_filters")
    @patch(
        "report_gen.views.AAVarianceAgreementService.base_queryset"
    )
    @patch(
        "report_gen.views.AAVarianceAgreementService.project_rows"
    )
    def test_dashboard_export_success(
        self,
        mock_project_rows,
        mock_base_queryset,
        mock_get_filters,
    ):
        mock_get_filters.return_value = self.filters
        mock_base_queryset.return_value = ["mock_queryset"]

        mock_project_rows.return_value = [
            {
                "project_code": "PRJ001",
                "project_name": "Hospital Project",
                "scheme": "Health Scheme",
                "district": "Patna",
                "aa_amount": 100,
                "revised_aa_amount": 110,
                "agreement_amount": 120,
                "variance_amount": 10,
                "variance_percent": 10,
                "agreement_above_aa": True,
                "has_agreement": True,
            }
        ]

        request = self.get_request(
            "/aa-variance-agreement/export/"
        )

        response = (
            views.aa_variance_agreement_dashboard_export(
                request
            )
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response["Content-Type"],
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet",
        )

        self.assertIn(
            "AA_Agreement_Dashboard.xlsx",
            response["Content-Disposition"],
        )

        # Verify generated Excel workbook
        workbook = load_workbook(
            BytesIO(response.content)
        )

        worksheet = workbook.active

        self.assertEqual(
            worksheet.title,
            "AA vs Agreement",
        )

        self.assertEqual(
            worksheet["A1"].value,
            "Project Code",
        )

        self.assertEqual(
            worksheet["B1"].value,
            "Project Name",
        )

        self.assertEqual(
            worksheet["A2"].value,
            "PRJ001",
        )

        self.assertEqual(
            worksheet["B2"].value,
            "Hospital Project",
        )

        self.assertEqual(
            worksheet["J2"].value,
            "Yes",
        )

        self.assertEqual(
            worksheet["K2"].value,
            "Yes",
        )

        self.assertEqual(worksheet.freeze_panes, "A2")

        mock_base_queryset.assert_called_once_with(
            scheme_id=self.filters["scheme"],
            district_id=self.filters["district"],
            financial_year=self.filters["financial_year"],
        )

        mock_project_rows.assert_called_once_with(
            mock_base_queryset.return_value
        )

    @patch("report_gen.views._get_filters")
    @patch(
        "report_gen.views.AAVarianceAgreementService.base_queryset"
    )
    def test_dashboard_export_value_error(
        self,
        mock_base_queryset,
        mock_get_filters,
    ):
        mock_get_filters.return_value = self.filters

        mock_base_queryset.side_effect = ValueError(
            "Invalid financial year"
        )

        request = self.get_request(
            "/aa-variance-agreement/export/"
        )

        response = (
            views.aa_variance_agreement_dashboard_export(
                request
            )
        )

        self.assertEqual(response.status_code, 400)

        self.assertJSONEqual(
            response.content.decode(),
            {"error": "Invalid financial year"},
        )