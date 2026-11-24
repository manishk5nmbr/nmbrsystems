"""Scheme Wise Dashboard: counts come straight from the register, filters narrow
them, and the monthly snapshot feeds the trend without double counting."""

import json
from datetime import date
from decimal import Decimal
from io import BytesIO

from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from openpyxl import Workbook, load_workbook

from report_gen.models import (
    District,
    Project,
    ProjectStatus,
    Scheme,
    SchemeStatusSnapshot,
)
from report_gen.schema_models import (
    AdministrativeApproval,
    FinancialProgress,
    PhysicalProgress,
)
from report_gen.register_export import (
    _cell_text,
    scheme_columns,
    scheme_pdf_bytes,
    write_scheme_sheet,
)
from report_gen.scheme_dashboard import (
    PHYSICAL_BAND_LOOKUPS,
    PROGRESS_BUCKETS,
    _month_start,
    _months_back,
    capture_status_snapshot,
    status_bucket,
)

URL = "/api/app/report-gen/scheme-dashboard/"
REGISTER_URL = "/api/app/report-gen/project-master/"
INTERACTIVE_URL = "/api/app/report-gen/interactive/"
EXPORT_URL = "/api/app/report-gen/project-master/export/"
#: The header row of the District wise report, in order.
SAMPLE_HEADERS = [
    "Sl. No.",
    "District Name",
    "Vidhan Sabha",
    "Block",
    "Location",
    "Name of Project",
    "Source of Fund",
    "A. A Amount (Cr)",
    "Name of Agency",
    "Agreement Amount (Cr.)",
    "Date of Start",
    "Date of Completion",
    "Physical (%) Progress",
    "Financial (%) Progress",
    "Current Status",
    "Remarks",
    "Expected date of Completion",
]
NO_TOOLBAR = {"SHOW_TOOLBAR_CALLBACK": lambda request: False}


class BucketTests(SimpleTestCase):
    def test_status_buckets(self):
        cases = {
            ProjectStatus.COMPLETED: "completed",
            ProjectStatus.DROPPED: "dropped",
            ProjectStatus.IN_PROGRESS: "in_progress",
            ProjectStatus.IN_TENDER: "tender",
            ProjectStatus.LOA_ISSUED: "loa",
            ProjectStatus.OTHERS: "others",
            ProjectStatus.NOT_STARTED: "not_started",
            ProjectStatus.LAND_ISSUE: "land_issue",
            "": "others",
            None: "others",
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
        self.assertEqual(counts["others"], 1)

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


@override_settings(DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR)
class RegisterDrilldownTests(TestCase):
    """A dashboard number opens exactly that many rows in the Projects register."""

    def setUp(self):
        from authentication.models import User

        self.patna = District.objects.create(name_en="DD Patna")
        self.gaya = District.objects.create(name_en="DD Gaya")
        self.nhm = Scheme.objects.create(code="DD-NHM", name_en="NHM")
        self.done = self._project("A", ProjectStatus.COMPLETED, self.nhm, self.patna)
        self.work = self._project("B", ProjectStatus.IN_PROGRESS, self.nhm, self.gaya)
        self.blank = self._project("C", "", None, self.gaya)
        self.retired = self._project("D", "HANDED_OVER", None, self.gaya)
        self.other = self._project("E", ProjectStatus.OTHERS, None, self.gaya)
        su = User.objects.create_user(
            username="dd-su",
            email="dd-su@example.com",
            password="pass12345",
            role=User.Role.SU,
        )
        self.client.force_login(su)

    def _project(self, name, status, scheme, district):
        return Project.objects.create(
            project_name=f"DD {name}",
            natural_key=f"nk-dd-{name}",
            scheme=scheme,
            district=district,
            status=status,
        )

    def _physical(self, project, pct, day=date(2026, 6, 1)):
        PhysicalProgress.objects.create(
            project=project, report_date=day, physical_pct=Decimal(pct)
        )

    def _register(self, **params):
        response = self.client.get(REGISTER_URL, params)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def _names(self, **params):
        return {row["project_name"] for row in self._register(**params)["projects"]}

    def test_every_status_card_matches_its_register_count(self):
        cards = self.client.get(URL).json()["status"]
        for card in cards:
            with self.subTest(key=card["key"]):
                data = self._register(status_key=card["key"])
                self.assertEqual(data["count"], card["count"])

    def test_others_includes_blank_and_retired_statuses(self):
        self.assertEqual(self._names(status_key="others"), {"DD C", "DD D", "DD E"})

    def test_scheme_status_and_district_combine(self):
        names = self._names(
            scheme_id=self.nhm.id, status_key="in_progress", district="DD Gaya"
        )
        self.assertEqual(names, {"DD B"})
        self.assertEqual(
            self._names(
                scheme_id=self.nhm.id, status_key="in_progress", district="DD Patna"
            ),
            set(),
        )

    def test_every_band_matches_the_dashboard_bar(self):
        self._physical(self.done, "100")
        self._physical(self.work, "0")
        self._physical(self.blank, "25")
        self._physical(self.retired, "99.5")
        self._physical(self.other, "50.5")
        bars = self.client.get(URL).json()["progress"]["distribution"]
        self.assertEqual({row["key"] for row in bars}, set(PHYSICAL_BAND_LOOKUPS))
        for bar in bars:
            with self.subTest(key=bar["key"]):
                data = self._register(physical_band=bar["key"])
                self.assertEqual(data["count"], bar["count"])

    def test_band_uses_the_latest_report(self):
        self._physical(self.done, "100", date(2026, 5, 1))
        self._physical(self.done, "40", date(2026, 6, 1))
        self.assertEqual(self._names(physical_band="p100"), set())
        self.assertEqual(self._names(physical_band="p26_50"), {"DD A"})

    def test_reported_filters_split_the_register(self):
        self._physical(self.done, "60")
        FinancialProgress.objects.create(
            project=self.work,
            report_date=date(2026, 6, 1),
            financial_pct=Decimal("30"),
        )
        self.assertEqual(self._names(reported="physical"), {"DD A"})
        self.assertEqual(self._names(reported="financial"), {"DD B"})
        self.assertEqual(
            self._names(reported="no_physical"),
            {"DD B", "DD C", "DD D", "DD E"},
        )

    def test_district_chips_count_only_the_filtered_projects(self):
        chips = self._register(status_key="completed")["districts"]
        self.assertEqual(chips, [{"name": "DD Patna", "count": 1}])

    def test_filters_work_with_a_column_filter_and_sort(self):
        self._physical(self.done, "100")
        data = self._register(
            physical_band="p100",
            filters='{"status_label": ["Completed"]}',
            sort="physical_pct",
        )
        self.assertEqual(data["count"], 1)

    def test_unknown_values_are_ignored(self):
        data = self._register(
            status_key="nope", physical_band="nope", reported="nope", scheme_id="x"
        )
        self.assertEqual(data["count"], 5)
        self.assertEqual(data["dashboard_filters"], [])

    def _approval(self, project, rupees, day=date(2026, 6, 1)):
        AdministrativeApproval.objects.create(
            project=project, amount=Decimal(rupees), approval_date=day
        )

    def test_summary_totals_the_opened_list(self):
        self._approval(self.done, "10000000", date(2026, 1, 1))
        self._approval(self.done, "25000000")  # the latest approval is the one counted
        self._approval(self.work, "90000000")  # another status, so not in this list
        self._physical(self.done, "80")
        FinancialProgress.objects.create(
            project=self.done,
            report_date=date(2026, 6, 1),
            financial_pct=Decimal("40"),
        )
        self.assertEqual(
            self._register(status_key="completed")["dashboard_summary"],
            {"aa_amount_cr": 2.5, "physical_avg": 80.0, "financial_avg": 40.0},
        )

    def test_summary_respects_a_column_filter(self):
        self._approval(self.blank, "10000000")
        self._approval(self.other, "30000000")
        data = self._register(status_key="others", filters='{"project_name": ["DD E"]}')
        self.assertEqual(data["count"], 1)
        self.assertEqual(data["dashboard_summary"]["aa_amount_cr"], 3.0)

    def test_summary_has_no_averages_without_reports(self):
        summary = self._register(status_key="others")["dashboard_summary"]
        self.assertEqual(
            summary, {"aa_amount_cr": 0.0, "physical_avg": None, "financial_avg": None}
        )

    def test_plain_register_has_no_summary(self):
        self.assertIsNone(self._register()["dashboard_summary"])

    def _interactive(self, path, query="", **payload):
        response = self.client.post(
            f"{INTERACTIVE_URL}{path}{query}",
            data=json.dumps({"sheet_by": "", "columns": ["project_name"], **payload}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        return response

    def _sheet_values(self, **payload):
        response = self._interactive("export/", **payload)
        sheet = load_workbook(BytesIO(response.content)).worksheets[0]
        return sheet, {cell for row in sheet.values for cell in row}

    def _download(self, **params):
        response = self.client.get(EXPORT_URL, params)
        self.assertEqual(response.status_code, 200)
        return response

    def _workbook(self, **params):
        return load_workbook(BytesIO(self._download(**params).content))

    def test_all_districts_get_one_sheet_each(self):
        book = self._workbook(status_key="completed")
        self.assertEqual(book.sheetnames, ["DD Patna"])
        book = self._workbook()
        self.assertEqual(book.sheetnames, ["DD Gaya", "DD Patna"])
        gaya = book["DD Gaya"]
        self.assertEqual(
            gaya["A1"].value, "Scheme Wise Project Report - DD Gaya - 4 projects"
        )
        self.assertEqual([gaya.cell(row, 1).value for row in (3, 6)], [1, 4])

    def test_selected_districts_get_one_sheet_each_when_district_wise(self):
        book = self._workbook(district="DD Gaya||DD Patna")
        self.assertEqual(book.sheetnames, ["DD Gaya", "DD Patna"])
        self.assertEqual(
            book["DD Patna"]["A1"].value,
            "Scheme Wise Project Report - DD Patna - 1 project",
        )

    def test_single_sheet_keeps_every_district_together(self):
        book = self._workbook(file="xlsx_single")
        self.assertEqual(book.sheetnames, ["Projects"])
        self.assertEqual(
            book.active["A1"].value, "Scheme Wise Project Report - 5 projects"
        )
        self.assertEqual(book.active.max_row, 7)
        book = self._workbook(
            file="xlsx_single", status_key="in_progress", district="DD Gaya"
        )
        self.assertEqual(
            book.active["A1"].value,
            "Scheme Wise Project Report - In-Progress | DD Gaya - 1 project",
        )

    def test_excel_follows_the_sample_layout(self):
        sheet = self._workbook(district="DD Patna").active
        self.assertEqual([cell.value for cell in sheet[2]], SAMPLE_HEADERS)
        header, data = sheet["F2"], sheet["F3"]
        self.assertEqual(
            (header.font.name, header.font.sz, header.font.b),
            ("Times New Roman", 14, True),
        )
        self.assertEqual((data.font.name, data.font.sz), ("Times New Roman", 12))
        self.assertEqual(data.value, "DD A")
        self.assertEqual([str(item) for item in sheet.merged_cells.ranges], ["A1:Q1"])

    def test_excel_cleans_dates_and_percent_for_the_columns(self):
        self._physical(self.done, "62.5")
        self._approval(self.done, "25000000")
        sheet = self._workbook(status_key="completed", district="DD Patna").active
        self.assertEqual(sheet["H3"].value, 2.5)
        self.assertEqual(sheet["M3"].value, 62.5)

    def test_download_follows_the_list_on_screen(self):
        self._physical(self.blank, "100")
        self._physical(self.other, "100")
        sheet = self._workbook(
            physical_band="p100",
            district="DD Gaya",
            filters='{"project_name": ["DD E"]}',
        ).active
        self.assertEqual(sheet.max_row, 3)
        self.assertEqual(sheet["F3"].value, "DD E")

    def test_download_stays_inside_the_district_scope(self):
        book = self._workbook(scope_district=self.gaya.id)
        self.assertEqual(book.sheetnames, ["DD Gaya"])

    def test_empty_list_still_downloads(self):
        book = self._workbook(status_key="tender")
        self.assertEqual(book.sheetnames, ["Projects"])
        self.assertEqual(book.active.max_row, 2)

    def test_pdf_download(self):
        response = self._download(file="pdf")
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response.content.startswith(b"%PDF"))

    def test_customize_report_export_holds_only_the_opened_list(self):
        _sheet, values = self._sheet_values(register_view={"status_key": "others"})
        self.assertTrue({"DD C", "DD D", "DD E"} <= values)
        self.assertFalse({"DD A", "DD B"} & values)

    def test_excel_follows_the_physical_band_and_column_filter(self):
        self._physical(self.blank, "100")
        self._physical(self.other, "100")
        _sheet, values = self._sheet_values(
            register_view={
                "physical_band": "p100",
                "filters": '{"project_name": ["DD E"]}',
            }
        )
        self.assertIn("DD E", values)
        self.assertNotIn("DD C", values)

    def test_interactive_excel_uses_the_scheme_report_format(self):
        sheet, _values = self._sheet_values(title="My Report")
        self.assertEqual(sheet["A1"].value, "My Report")
        header, data = sheet["B2"], sheet["B3"]
        self.assertEqual(header.value, "Name of Project")
        self.assertEqual(
            (header.font.name, header.font.sz, header.font.b),
            ("Times New Roman", 14, True),
        )
        self.assertEqual((data.font.name, data.font.sz), ("Times New Roman", 12))
        self.assertEqual(header.border.left.style, "thin")
        self.assertEqual(sheet.page_setup.orientation, "landscape")

    def test_interactive_district_sheets_name_the_district(self):
        book = load_workbook(
            BytesIO(self._interactive("export/", sheet_by="district").content)
        )
        self.assertEqual(
            book["DD Patna"]["A1"].value, "Interactive Excel Report - DD Patna - 1 project"
        )

    def test_interactive_single_sheet_keeps_every_group_together(self):
        response = self._interactive("export/", sheet_by="district", file="xlsx_single")
        book = load_workbook(BytesIO(response.content))
        self.assertEqual(book.sheetnames, ["All projects"])
        sheet = book.active
        self.assertEqual(sheet["A1"].value, "Interactive Excel Report")
        self.assertEqual(sheet.max_row, 7)
        self.assertEqual([sheet.cell(row, 1).value for row in (3, 7)], [1, 5])

    def test_interactive_single_sheet_uses_the_saved_report_name(self):
        response = self._interactive(
            "export/", sheet_by="district", file="xlsx_single", title="Other Major Projects"
        )
        self.assertIn("Other Major Projects-", response["Content-Disposition"])
        book = load_workbook(BytesIO(response.content))
        self.assertEqual(book.sheetnames, ["Other Major Projects"])
        self.assertEqual(book.active["A1"].value, "Other Major Projects")

    def test_interactive_single_sheet_with_summary(self):
        response = self._interactive(
            "export/",
            sheet_by="district",
            file="xlsx_single",
            include_district_summary=True,
        )
        book = load_workbook(BytesIO(response.content))
        self.assertEqual(book.sheetnames, ["Summary", "All projects"])
        # Titles may end with "as on <date>", so match the start only.
        titles = [
            cell
            for row in book["Summary"].values
            for cell in row
            if isinstance(cell, str) and cell.startswith("Summary of ")
        ]
        self.assertEqual(len(titles), 2)
        self.assertTrue(titles[0].startswith("Summary of DD Gaya"))
        self.assertTrue(titles[1].startswith("Summary of DD Patna"))

    def test_interactive_pdf_download(self):
        cases = (
            {"sheet_by": ""},
            {"sheet_by": "district"},
            {"register_view": {"status_key": "tender"}},
        )
        for payload in cases:
            with self.subTest(**payload):
                response = self._interactive("export/", file="pdf", **payload)
                self.assertEqual(response["Content-Type"], "application/pdf")
                self.assertTrue(response.content.startswith(b"%PDF"))

    def test_interactive_pdf_with_summary_is_refused(self):
        response = self.client.post(
            f"{INTERACTIVE_URL}export/",
            data=json.dumps(
                {
                    "sheet_by": "district",
                    "columns": ["project_name"],
                    "file": "pdf",
                    "include_district_summary": True,
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("summary", response.json()["error"])

    def test_customize_report_counts_only_the_opened_list(self):
        response = self._interactive(
            "setup/", register_view={"scheme_id": self.nhm.id, "district": "DD Gaya"}
        )
        self.assertEqual(response.json()["row_count"], 1)

    def test_no_register_view_keeps_every_project(self):
        self.assertEqual(self._interactive("setup/").json()["row_count"], 5)

    def test_register_view_stays_inside_the_district_scope(self):
        response = self._interactive(
            "preview/",
            query=f"?scope_district={self.gaya.id}",
            register_view={"status_key": "completed"},
        )
        self.assertEqual(response.json()["total"], 0)

    def test_register_names_the_filters_in_use(self):
        data = self._register(
            scheme_id=self.nhm.id, status_key="tender", physical_band="p76_99"
        )
        self.assertEqual(
            data["dashboard_filters"],
            [
                {"param": "scheme_id", "label": "NHM"},
                {"param": "status_key", "label": "In-Tender"},
                {"param": "physical_band", "label": "Physical progress 76–99%"},
            ],
        )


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
        self.assertEqual(sum(row.completed + row.others for row in rows), 2)

    def test_other_months_are_kept(self):
        capture_status_snapshot(date(2026, 8, 1))
        capture_status_snapshot(date(2026, 9, 1))
        self.assertEqual(
            SchemeStatusSnapshot.objects.filter(month=date(2026, 8, 1)).count(), 2
        )


class SchemeExportCellTests(SimpleTestCase):
    """The shared Excel / PDF writer behind the Projects and Interactive downloads."""

    def test_zero_is_written_not_blank(self):
        row = {"aa_amount": 0, "physical_pct": 0, "beds": 0, "remarks": None}
        self.assertEqual(_cell_text(row, "aa_amount", 1), "0")
        self.assertEqual(_cell_text(row, "physical_pct", 1), "0")
        self.assertEqual(_cell_text(row, "beds", 1), "0")
        self.assertEqual(_cell_text(row, "remarks", 1), "")

        columns = scheme_columns(
            [
                ("aa_amount", "A. A Amount (Cr)"),
                ("beds", "Number of Beds"),
                ("remarks", "Remarks"),
            ]
        )
        workbook = Workbook()
        write_scheme_sheet(workbook, set(), "Zero", "Zero", [row], columns)
        sheet = workbook["Zero"]
        self.assertEqual(sheet["A3"].value, 0)
        self.assertEqual(sheet["B3"].value, "0")
        self.assertIn(sheet["C3"].value, (None, ""))

    def test_pdf_wraps_long_text_in_an_extra_column(self):
        columns = scheme_columns([("project_name", "Name"), ("issue_note", "Issue Note")])
        rows = [{"project_name": "PHC Gaya", "issue_note": "Pending land dispute " * 60}]
        pdf = scheme_pdf_bytes([("All", "Long text", rows)], columns, "Report")
        self.assertTrue(pdf.startswith(b"%PDF"))

    def test_pdf_builds_with_very_many_columns(self):
        headers = [(f"extra_{n}", f"Extra column {n}") for n in range(40)]
        columns = scheme_columns(headers)
        self.assertAlmostEqual(sum(column[3] for column in columns), 27.7)
        rows = [{key: f"value {key} " * 3 for key, _label in headers}] * 5
        pdf = scheme_pdf_bytes([("All", "Wide", rows)], columns, "Report")
        self.assertTrue(pdf.startswith(b"%PDF"))
