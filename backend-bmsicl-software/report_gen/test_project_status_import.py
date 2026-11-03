"""Status column: Excel import sets the project form status, the Projects
grid / exports / reports show it. Status and Current Status are separate:
Current Status text never sets Status."""

from datetime import date

from django.test import SimpleTestCase
from openpyxl import Workbook

from report_gen.models import (ImportIssue, IssueSeverity, Project,
                               ProjectStatus)
from report_gen.parser import propose_header_mapping
from report_gen.services import parse_status_text
from report_gen.test_project_code import HEADERS, _ExportImportTestCase
from report_gen.views import _status_label

STATUS_HEADERS = [*HEADERS[:-1], "Status", "Current Status"]


def _row(status, current_status="", name="HWC Alpha"):
    return [
        1,
        "Patna",
        "Patna Sadar",
        "Loc A",
        name,
        "PM-ABHIM",
        1.5,
        40,
        status,
        current_status,
    ]


class ParseStatusTextTests(SimpleTestCase):
    def test_every_form_label_maps_to_its_code(self):
        for code in ProjectStatus.values:
            with self.subTest(code=code):
                self.assertEqual(parse_status_text(_status_label(code)), code)

    def test_case_spaces_and_codes_are_accepted(self):
        self.assertEqual(parse_status_text("COMPLETED"), "COMPLETED")
        self.assertEqual(parse_status_text("  in   progress "), "IN_PROGRESS")
        self.assertEqual(parse_status_text("In-Progress"), "IN_PROGRESS")
        self.assertEqual(parse_status_text("land issue"), "LAND_ISSUE")
        self.assertEqual(parse_status_text("loa/agreement"), "LOA_ISSUED")
        self.assertEqual(parse_status_text("others"), "OTHERS")

    def test_earlier_labels_still_map(self):
        self.assertEqual(parse_status_text("Not started"), "NOT_STARTED")
        self.assertEqual(parse_status_text("LOA issued"), "LOA_ISSUED")

    def test_retired_statuses_map_to_the_eight(self):
        cases = {
            "Handed over": "COMPLETED",
            "To be dropped": "DROPPED",
            "Tender finalised": "IN_TENDER",
            "On hold": "OTHERS",
            "on_hold": "OTHERS",
        }
        for text, code in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_status_text(text), code)

    def test_form_offers_exactly_eight_statuses(self):
        self.assertEqual(
            [_status_label(code) for code in ProjectStatus.values],
            [
                "Completed",
                "Dropped",
                "In-Progress",
                "In-Tender",
                "LoA/Agreement",
                "Others",
                "Work Not Started",
                "Land Issue",
            ],
        )

    def test_unknown_or_blank_text_is_never_guessed(self):
        for text in ("", "   ", "Complete", "Ongoing", "Chal raha hai", "Inprogress"):
            with self.subTest(text=text):
                self.assertEqual(parse_status_text(text), "")


class StatusHeaderMappingTests(SimpleTestCase):
    def _suggested(self, headers):
        return {
            item["header"]: item["suggested_key"]
            for item in propose_header_mapping(headers)
        }

    def test_status_and_current_status_map_to_separate_fields(self):
        mapped = self._suggested(
            ["District Name", "Name of Project", "Status", "Current Status"]
        )
        self.assertEqual(mapped["Status"], "status_label")
        self.assertEqual(mapped["Current Status"], "current_status")

    def test_other_status_headers_are_not_read_as_project_status(self):
        mapped = self._suggested(
            ["District Name", "Name of Project", "Current Status", "Resolution status"]
        )
        self.assertNotIn("status_label", mapped.values())
    def test_physical_and_other_status_headers_keep_their_fields(self):
        mapped = self._suggested(
            [
                "District Name",
                "Name of Project",
                "Physical Status with %age.",
                "Financial Progress (%)",
                "Fuctionality Status",
                "Status of Project",
            ]
        )
        self.assertEqual(mapped["Physical Status with %age."], "physical_pct")
        self.assertEqual(mapped["Financial Progress (%)"], "financial_pct")
        self.assertNotIn("status_label", mapped.values())
        
class StatusImportTests(_ExportImportTestCase):
    def _import_rows(self, rows, headers=STATUS_HEADERS, as_on=date(2026, 9, 5)):
        wb = Workbook()
        ws = wb.active
        ws.title = "All Projects"
        ws.append(headers)
        for row in rows:
            ws.append(row)
        return self._import(wb, as_on)

    def test_status_column_sets_project_status(self):
        self._import_rows([_row("Others", "Work going on")])
        self.assertEqual(Project.objects.get().status, ProjectStatus.OTHERS)

    def test_status_column_wins_over_current_status(self):
        self._import_rows([_row("In-Tender", "Work in progress")])
        self.assertEqual(Project.objects.get().status, ProjectStatus.IN_TENDER)

    def test_retired_status_is_mapped_and_flagged(self):
        batch, _result = self._import_rows([_row("On hold", "Work going on")])
        self.assertEqual(Project.objects.get().status, ProjectStatus.OTHERS)
        issue = ImportIssue.objects.get(batch=batch, issue_type="RETIRED_STATUS")
        self.assertEqual(issue.raw_value, "On hold")
        self.assertEqual(issue.severity, IssueSeverity.WARN)
        self.assertIn("no longer a status", issue.suggested_value)
        self.assertFalse(
            ImportIssue.objects.filter(batch=batch, issue_type="UNKNOWN_STATUS").exists()
        )

    def test_current_status_never_sets_status(self):
        for text in ("Land not available", "NOC awaited", "Work in progress"):
            with self.subTest(text=text):
                Project.objects.all().delete()
                self._import_rows([_row("", text)])
                project = Project.objects.get()
                self.assertEqual(project.status, "")

    def test_blank_status_keeps_saved_status_whatever_current_status_says(self):
        self._import_rows([_row("In-Progress")])
        batch, _result = self._import_rows(
            [_row("", "Work completed")], as_on=date(2026, 10, 5)
        )
        self.assertEqual(Project.objects.get().status, ProjectStatus.IN_PROGRESS)
        issue = ImportIssue.objects.get(batch=batch, issue_type="BLANK_STATUS")
        self.assertEqual(issue.column_name, "Status")
        self.assertEqual(issue.severity, IssueSeverity.WARN)
        self.assertIn("keeps its saved Status", issue.suggested_value)

    def test_filled_status_has_no_blank_warning(self):
        batch, _result = self._import_rows([_row("Completed")])
        self.assertFalse(
            ImportIssue.objects.filter(batch=batch, issue_type="BLANK_STATUS").exists()
        )

    def test_file_without_status_column_leaves_status_blank(self):
        self._seed(
            [
                [
                    1,
                    "Patna",
                    "Patna Sadar",
                    "Loc A",
                    "HWC Alpha",
                    "PM-ABHIM",
                    1.5,
                    40,
                    "In Progress",
                ]
            ]
        )
        self.assertEqual(Project.objects.get().status, "")
        self.assertFalse(
            ImportIssue.objects.filter(issue_type="UNKNOWN_STATUS").exists()
        )

    def test_unknown_status_warns_and_keeps_saved_status(self):
        self._import_rows([_row("Completed")])
        batch, result = self._import_rows(
            [_row("Chal raha hai", "Work in progress")], as_on=date(2026, 10, 5)
        )

        self.assertEqual(result["created"], 0)
        self.assertEqual(Project.objects.get().status, ProjectStatus.COMPLETED)
        issue = ImportIssue.objects.get(batch=batch, issue_type="UNKNOWN_STATUS")
        self.assertEqual(issue.column_name, "Status")
        self.assertEqual(issue.raw_value, "Chal raha hai")
        self.assertEqual(issue.severity, IssueSeverity.WARN)

    def test_unknown_status_on_new_project_stays_blank(self):
        self._import_rows([_row("Ongoing", "Not started")])
        self.assertEqual(Project.objects.get().status, "")

    def test_download_has_status_and_round_trip_keeps_it(self):
        self._import_rows([_row("In-Tender", "Work in progress")])
        wb = self._download()
        ws = wb["All Projects"]
        status_col = self._column(ws, "Status")
        self.assertEqual(ws.cell(2, status_col).value, "In-Tender")
        self.assertEqual(status_col + 1, self._column(ws, "Current Status"))

        _batch, result = self._import(wb, date(2026, 10, 5))

        self.assertEqual(result["updated"], 1)
        self.assertEqual(Project.objects.get().status, ProjectStatus.IN_TENDER)

    def test_edited_status_in_downloaded_file_updates_project(self):
        self._import_rows([_row("In progress")])
        wb = self._download()
        ws = wb["All Projects"]
        ws.cell(2, self._column(ws, "Status")).value = "Dropped"

        self._import(wb, date(2026, 10, 5))

        self.assertEqual(Project.objects.get().status, ProjectStatus.DROPPED)

    def test_blank_status_in_downloaded_file_keeps_saved_status(self):
        self._import_rows([_row("Others")])
        wb = self._download()
        ws = wb["All Projects"]
        ws.cell(2, self._column(ws, "Status")).value = None
        ws.cell(2, self._column(ws, "Current Status")).value = None

        self._import(wb, date(2026, 10, 5))

        self.assertEqual(Project.objects.get().status, ProjectStatus.OTHERS)

    def test_imported_status_reaches_grid_and_reports(self):
        from report_gen.abstract import _collect_facts
        from report_gen.interactive import raw_interactive_columns
        from report_gen.master_grid import _serialize_master, master_report_qs

        self._import_rows(
            [
                _row("Others", "Work going on", name="HWC Alpha"),
                _row("In-Tender", "Work in progress", name="HWC Beta"),
                _row("Completed", "Tender floated", name="HWC Gamma"),
            ]
        )

        grid = {
            row["project_name"]: row["status_label"]
            for row in (_serialize_master(p) for p in master_report_qs())
        }
        self.assertEqual(
            grid,
            {
                "HWC Alpha": "Others",
                "HWC Beta": "In-Tender",
                "HWC Gamma": "Completed",
            },
        )
        self.assertIn("status_label", [col["key"] for col in raw_interactive_columns()])
        buckets = sorted(fact["bucket"] for fact in _collect_facts())
        self.assertEqual(buckets, ["complete", "other", "tender"])
