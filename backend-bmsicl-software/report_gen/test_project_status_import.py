"""Status column: Excel import sets the project form status, the Projects
grid / exports / reports show it, and old files without the column still
import the way they did before."""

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
        self.assertEqual(parse_status_text("land issue"), "LAND_ISSUE")
        self.assertEqual(parse_status_text("on_hold"), "ON_HOLD")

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
        self._import_rows([_row("On hold", "Work going on")])
        self.assertEqual(Project.objects.get().status, ProjectStatus.ON_HOLD)

    def test_status_column_wins_over_current_status(self):
        self._import_rows([_row("Tender finalised", "Work in progress")])
        self.assertEqual(Project.objects.get().status, ProjectStatus.TENDER_FINALISED)

    def test_blank_status_falls_back_to_current_status(self):
        self._import_rows([_row("", "Land not available")])
        self.assertEqual(Project.objects.get().status, ProjectStatus.LAND_ISSUE)

    def test_file_without_status_column_imports_as_before(self):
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
        self.assertEqual(Project.objects.get().status, ProjectStatus.IN_PROGRESS)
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

    def test_unknown_status_on_new_project_uses_current_status(self):
        self._import_rows([_row("Ongoing", "Not started")])
        self.assertEqual(Project.objects.get().status, ProjectStatus.NOT_STARTED)

    def test_download_has_status_and_round_trip_keeps_it(self):
        self._import_rows([_row("Tender finalised", "Work in progress")])
        wb = self._download()
        ws = wb["All Projects"]
        status_col = self._column(ws, "Status")
        self.assertEqual(ws.cell(2, status_col).value, "Tender finalised")
        self.assertEqual(status_col + 1, self._column(ws, "Current Status"))

        _batch, result = self._import(wb, date(2026, 10, 5))

        self.assertEqual(result["updated"], 1)
        self.assertEqual(Project.objects.get().status, ProjectStatus.TENDER_FINALISED)

    def test_edited_status_in_downloaded_file_updates_project(self):
        self._import_rows([_row("In progress")])
        wb = self._download()
        ws = wb["All Projects"]
        ws.cell(2, self._column(ws, "Status")).value = "Handed over"

        self._import(wb, date(2026, 10, 5))

        self.assertEqual(Project.objects.get().status, ProjectStatus.HANDED_OVER)

    def test_blank_status_in_downloaded_file_keeps_saved_status(self):
        self._import_rows([_row("On hold")])
        wb = self._download()
        ws = wb["All Projects"]
        ws.cell(2, self._column(ws, "Status")).value = None
        ws.cell(2, self._column(ws, "Current Status")).value = None

        self._import(wb, date(2026, 10, 5))

        self.assertEqual(Project.objects.get().status, ProjectStatus.ON_HOLD)

    def test_imported_status_reaches_grid_and_reports(self):
        from report_gen.abstract import _collect_facts
        from report_gen.interactive import raw_interactive_columns
        from report_gen.master_grid import _serialize_master, master_report_qs

        self._import_rows(
            [
                _row("On hold", "Work going on", name="HWC Alpha"),
                _row("Tender finalised", "Work in progress", name="HWC Beta"),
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
                "HWC Alpha": "On hold",
                "HWC Beta": "Tender finalised",
                "HWC Gamma": "Completed",
            },
        )
        self.assertIn("status_label", [col["key"] for col in raw_interactive_columns()])
        buckets = sorted(fact["bucket"] for fact in _collect_facts())
        self.assertEqual(buckets, ["complete", "other", "tender"])
