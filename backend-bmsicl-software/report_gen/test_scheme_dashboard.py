"""Scheme Wise Dashboard: counts come straight from the register, filters narrow
them, and the monthly snapshot feeds the trend without double counting."""

from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from report_gen.models import (
    District,
    Project,
    ProjectStatus,
    Scheme,
    SchemeStatusSnapshot,
)
from report_gen.schema_models import FinancialProgress, PhysicalProgress
from report_gen.scheme_dashboard import (
    PROGRESS_BUCKETS,
    _month_start,
    _months_back,
    capture_status_snapshot,
    status_bucket,
)

URL = "/api/app/report-gen/scheme-dashboard/"
NO_TOOLBAR = {"SHOW_TOOLBAR_CALLBACK": lambda request: False}


class BucketTests(SimpleTestCase):
    def test_status_buckets(self):
        cases = {
            ProjectStatus.COMPLETED: "completed",
            ProjectStatus.HANDED_OVER: "completed",
            ProjectStatus.IN_PROGRESS: "in_progress",
            ProjectStatus.IN_TENDER: "tender",
            ProjectStatus.TENDER_FINALISED: "tender",
            ProjectStatus.LOA_ISSUED: "loa",
            ProjectStatus.NOT_STARTED: "not_started",
            ProjectStatus.ON_HOLD: "held",
            ProjectStatus.TO_BE_DROPPED: "held",
            ProjectStatus.DROPPED: "held",
            ProjectStatus.LAND_ISSUE: "land_issue",
            "": "unknown",
            None: "unknown",
        }
        for status, bucket in cases.items():
            with self.subTest(status=status):
                self.assertEqual(status_bucket(status), bucket)

    def test_every_physical_pct_lands_in_one_bucket(self):
        cases = {
            "0": "p0",
            "0.5": "p1_25",
            "25": "p1_25",
            "25.01": "p26_50",
            "50": "p26_50",
            "75": "p51_75",
            "99.9": "p76_99",
            "100": "p100",
        }
        for pct, bucket in cases.items():
            with self.subTest(pct=pct):
                hits = [key for key, _l, test in PROGRESS_BUCKETS if test(Decimal(pct))]
                self.assertEqual(hits, [bucket])

    def test_months_back_crosses_year(self):
        self.assertEqual(_months_back(date(2026, 1, 1), 1), date(2025, 12, 1))
        self.assertEqual(_months_back(date(2026, 10, 1), 11), date(2025, 11, 1))


@override_settings(DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR)
class SchemeDashboardViewTests(TestCase):
    def setUp(self):
        from authentication.models import User

        self.patna = District.objects.create(name_en="SD Patna")
        self.gaya = District.objects.create(name_en="SD Gaya")
        self.xvfc = Scheme.objects.create(code="SD-XVFC", name_en="XV-FC")
        self.nhm = Scheme.objects.create(code="SD-NHM", name_en="NHM")
        self.projects = [
            self._project("A", self.xvfc, self.patna, ProjectStatus.COMPLETED),
            self._project("B", self.xvfc, self.patna, ProjectStatus.LOA_ISSUED),
            self._project("C", self.xvfc, self.gaya, ProjectStatus.IN_TENDER),
            self._project("D", self.nhm, self.gaya, ProjectStatus.IN_PROGRESS),
            self._project("E", None, self.gaya, ""),
        ]
        su = User.objects.create_user(
            username="sd-su",
            email="sd-su@example.com",
            password="pass12345",
            role=User.Role.SU,
        )
        self.client.force_login(su)

    def _project(self, name, scheme, district, status):
        return Project.objects.create(
            project_name=f"SD {name}",
            natural_key=f"nk-sd-{name}",
            scheme=scheme,
            district=district,
            status=status,
        )

    def _get(self, **params):
        response = self.client.get(URL, params)
        self.assertEqual(response.status_code, 200)
        return response.json()

    @staticmethod
    def _counts(payload):
        return {row["key"]: row["count"] for row in payload["status"]}

    def test_all_schemes_matches_the_whole_register(self):
        data = self._get()
        self.assertIsNone(data["scheme"])
        self.assertEqual(data["total"], Project.objects.count())
        counts = self._counts(data)
        self.assertEqual(sum(counts.values()), 5)
        self.assertEqual(counts["unknown"], 1)

    def test_scheme_filter_splits_tender_and_loa(self):
        data = self._get(scheme=self.xvfc.id)
        self.assertEqual(data["scheme"]["id"], self.xvfc.id)
        self.assertEqual(data["total"], 3)
        counts = self._counts(data)
        self.assertEqual(counts["completed"], 1)
        self.assertEqual(counts["loa"], 1)
        self.assertEqual(counts["tender"], 1)

    def test_district_filter_narrows_the_scheme(self):
        data = self._get(scheme=self.xvfc.id, district=self.gaya.id)
        self.assertEqual(data["total"], 1)
        self.assertEqual(self._counts(data)["tender"], 1)

    def test_unknown_scheme_falls_back_to_all(self):
        data = self._get(scheme=999999)
        self.assertIsNone(data["scheme"])
        self.assertEqual(data["total"], 5)

    def test_scheme_options_are_sorted_by_count(self):
        data = self._get()
        self.assertEqual(
            [(row["id"], row["count"]) for row in data["schemes"]],
            [(self.xvfc.id, 3), (self.nhm.id, 1)],
        )

    def test_progress_uses_the_latest_report(self):
        first, second = self.projects[0], self.projects[1]
        PhysicalProgress.objects.create(
            project=first, report_date=date(2026, 5, 1), physical_pct=Decimal("40")
        )
        PhysicalProgress.objects.create(
            project=first, report_date=date(2026, 6, 1), physical_pct=Decimal("100")
        )
        PhysicalProgress.objects.create(
            project=second, report_date=date(2026, 6, 1), physical_pct=Decimal("50")
        )
        FinancialProgress.objects.create(
            project=first, report_date=date(2026, 6, 1), financial_pct=Decimal("30")
        )
        progress = self._get(scheme=self.xvfc.id)["progress"]
        self.assertEqual(progress["physical_avg"], 75.0)
        self.assertEqual(progress["financial_avg"], 30.0)
        self.assertEqual(progress["physical_reported"], 2)
        self.assertEqual(progress["financial_reported"], 1)
        buckets = {row["key"]: row["count"] for row in progress["distribution"]}
        self.assertEqual(buckets["p100"], 1)
        self.assertEqual(buckets["p26_50"], 1)

    def test_page_load_does_not_write(self):
        self._get()
        self.assertFalse(SchemeStatusSnapshot.objects.exists())

    def test_trend_uses_snapshots_for_past_months_and_live_counts_now(self):
        this_month = _month_start(timezone.localdate())
        last_month = _months_back(this_month, 1)
        capture_status_snapshot(last_month)
        Project.objects.filter(pk=self.projects[1].pk).update(
            status=ProjectStatus.IN_PROGRESS
        )
        trend = self._get(scheme=self.xvfc.id)["trend"]
        self.assertEqual(
            [point["month"] for point in trend],
            [last_month.isoformat(), this_month.isoformat()],
        )
        self.assertEqual(trend[0]["counts"]["loa"], 1)
        self.assertEqual(trend[1]["counts"]["loa"], 0)
        self.assertEqual(trend[1]["counts"]["in_progress"], 1)

    def test_all_schemes_trend_includes_projects_without_scheme(self):
        last_month = _months_back(_month_start(timezone.localdate()), 1)
        capture_status_snapshot(last_month)
        past = self._get()["trend"][0]["counts"]
        self.assertEqual(sum(past.values()), 5)


class CaptureSnapshotTests(TestCase):
    def setUp(self):
        district = District.objects.create(name_en="Snap District")
        scheme = Scheme.objects.create(code="SNAP", name_en="Snap Scheme")
        Project.objects.create(
            project_name="Snap A",
            natural_key="nk-snap-a",
            scheme=scheme,
            district=district,
            status=ProjectStatus.COMPLETED,
        )
        Project.objects.create(
            project_name="Snap B", natural_key="nk-snap-b", status=""
        )

    def test_recapture_replaces_the_month(self):
        month = date(2026, 9, 1)
        self.assertEqual(capture_status_snapshot(month), 2)
        self.assertEqual(capture_status_snapshot(month), 2)
        rows = SchemeStatusSnapshot.objects.filter(month=month)
        self.assertEqual(rows.count(), 2)
        self.assertEqual(sum(row.completed + row.unknown for row in rows), 2)

    def test_other_months_are_kept(self):
        capture_status_snapshot(date(2026, 8, 1))
        capture_status_snapshot(date(2026, 9, 1))
        self.assertEqual(
            SchemeStatusSnapshot.objects.filter(month=date(2026, 8, 1)).count(), 2
        )
