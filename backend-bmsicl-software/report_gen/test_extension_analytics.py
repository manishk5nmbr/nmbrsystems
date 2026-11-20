"""Project extension analytics: reason grouping, bands, repeats, past-due, view."""

from datetime import date

from django.test import SimpleTestCase, TestCase, override_settings

from report_gen.extension_analytics import (
    NOT_STATED_KEY,
    OTHER_KEY,
    categorize_reason,
    length_band,
)
from report_gen.models import District, Project, ProjectStatus
from report_gen.schema_models import ExtensionOfTime, ProjectAgreement

URL = "/api/app/report-gen/extension-analytics/"
NO_TOOLBAR = {"SHOW_TOOLBAR_CALLBACK": lambda request: False}


class GroupingTests(SimpleTestCase):
    def test_reasons_group_into_categories(self):
        self.assertEqual(categorize_reason("Heavy rain in monsoon"), "weather")
        self.assertEqual(categorize_reason("Land not handed over"), "land")
        self.assertEqual(categorize_reason("Drawing revised by architect"), "design")
        self.assertEqual(categorize_reason("Payment of RA bill pending"), "payment")
        self.assertEqual(categorize_reason("Covid lockdown"), "covid")
        self.assertEqual(categorize_reason("Stay order from High Court"), "legal")
        self.assertEqual(categorize_reason("Contractor slow progress"), "contractor")

    def test_blank_and_unknown_reasons(self):
        self.assertEqual(categorize_reason("   "), NOT_STATED_KEY)
        self.assertEqual(categorize_reason(None), NOT_STATED_KEY)
        self.assertEqual(categorize_reason("xyz"), OTHER_KEY)

    def test_length_bands(self):
        self.assertEqual(length_band(0), "no_days")
        self.assertEqual(length_band(30), "d1_30")
        self.assertEqual(length_band(31), "d31_90")
        self.assertEqual(length_band(180), "d91_180")
        self.assertEqual(length_band(181), "d181_plus")


@override_settings(DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR)
class ExtensionAnalyticsViewTests(TestCase):
    def setUp(self):
        from authentication.models import User

        self.patna = District.objects.create(name_en="EA Patna")
        self.gaya = District.objects.create(name_en="EA Gaya")
        user = User.objects.create_user(
            username="ea-su",
            email="ea-su@example.com",
            password="pass12345",
            role=User.Role.SU,
        )
        self.client.force_login(user)

    def _project(self, name, district, status=ProjectStatus.IN_PROGRESS):
        return Project.objects.create(
            project_name=f"EA {name}",
            natural_key=f"nk-ea-{name}",
            district=district,
            status=status,
        )

    def _eot(self, project, days, reason="", expected=None, granted="Yes"):
        return ExtensionOfTime.objects.create(
            project=project,
            extension_granted=granted,
            extension_days=days,
            reason=reason,
            expected_completion_date=expected,
        )

    def _get(self, **params):
        response = self.client.get(URL, params)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_counts_bands_reasons_and_repeats(self):
        a = self._project("A", self.patna)
        b = self._project("B", self.gaya)
        self._eot(a, 20, "rain", date(2020, 1, 1))
        self._eot(a, 100, "land issue", date(2020, 6, 1))
        self._eot(b, 200, "", date(2099, 1, 1))
        self._eot(b, 50, "x", granted="No")
        data = self._get()
        cards = data["cards"]
        self.assertEqual(cards["projects_extended"], 2)
        self.assertEqual(cards["extensions"], 3)
        self.assertEqual(cards["total_days"], 320)
        bands = {r["key"]: r["count"] for r in data["lengths"]}
        self.assertEqual(bands["d91_180"], 1)
        self.assertEqual(bands["d181_plus"], 1)
        reasons = {r["key"]: r["count"] for r in data["reasons"]}
        self.assertEqual(
            reasons, {"weather": 1, "land": 1, NOT_STATED_KEY: 1}
        )
        self.assertEqual(cards["repeat_projects"], 1)
        self.assertEqual(data["repeat_projects"][0]["project_name"], "EA A")

    def test_past_due_skips_completed_and_future_dates(self):
        late = self._project("Late", self.patna)
        done = self._project("Done", self.patna, ProjectStatus.COMPLETED)
        future = self._project("Future", self.patna)
        self._eot(late, 10, "", date(2020, 1, 1))
        self._eot(done, 10, "", date(2020, 1, 1))
        self._eot(future, 10, "", date(2099, 1, 1))
        data = self._get()
        self.assertEqual(
            [r["project_name"] for r in data["past_due"]], ["EA Late"]
        )

    def test_timeline_uses_agreement_period(self):
        project = self._project("T", self.patna)
        self._eot(project, 60, "rain")
        ProjectAgreement.objects.create(
            project=project,
            start_date=date(2023, 1, 1),
            completion_date=date(2024, 1, 1),
        )
        row = self._get()["timeline"][0]
        self.assertEqual(row["original_days"], 365)
        self.assertEqual(row["extension_days"], 60)

    def test_district_filter(self):
        a = self._project("A", self.patna)
        b = self._project("B", self.gaya)
        self._eot(a, 10)
        self._eot(b, 10)
        data = self._get(district=self.gaya.id)
        self.assertEqual(data["cards"]["projects_extended"], 1)
        self.assertEqual(data["projects"][0]["district"], "EA Gaya")
