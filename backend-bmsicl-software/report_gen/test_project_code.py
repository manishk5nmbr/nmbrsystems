"""Project Code round trip: Download full data -> edit -> Import updates the
same projects, keeps blank cells, and never duplicates snapshots."""

from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import TestCase
from openpyxl import Workbook, load_workbook

from report_gen.models import (
    AdministrativeApproval,
    ConsultantMaster,
    ConsultantType,
    ImportIssue,
    IssueSeverity,
    PhysicalProgress,
    Project,
    project_code_for,
)
from report_gen.parser import parse_district_wise
from report_gen.project_export import build_project_export_bytes, export_rows
from report_gen.services import apply_import_batch, create_import_batch

HEADERS = [
    "Sl. No.",
    "District Name",
    "Block",
    "Location",
    "Name of Project",
    "Source of Fund",
    "A. A Amount (Cr)",
    "Present Physical (%)",
    "Current Status",
]


class ProjectCodeRoundTripTests(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # Import allots a Design Consultant to every new project.
        design_type, _ = ConsultantType.objects.get_or_create(
            name="Design Consultant", defaults={"is_active": True}
        )
        ConsultantMaster.objects.create(
            name="Project Code Test Consultant",
            consultant_type=design_type,
            serial_number=1,
        )

    def _import(self, workbook, as_on):
        path = Path(self.tmp.name) / f"upload-{as_on.isoformat()}.xlsx"
        workbook.save(path)
        parsed = parse_district_wise(path)
        batch = create_import_batch(
            path=path, as_on_date=as_on, user=None, parsed_rows=parsed
        )
        return batch, apply_import_batch(batch)

    def _seed(self, rows):
        wb = Workbook()
        ws = wb.active
        ws.title = "All Projects"
        ws.append(HEADERS)
        for row in rows:
            ws.append(row)
        self._import(wb, date(2026, 9, 5))

    def _download(self):
        path = Path(self.tmp.name) / "download.xlsx"
        path.write_bytes(build_project_export_bytes(export_rows()))
        return load_workbook(path)

    def _column(self, ws, label):
        for cell in ws[1]:
            if (cell.value or "").replace("\n", " ").split() == label.split():
                return cell.column
        raise AssertionError(f"missing column {label}")

    def test_import_assigns_project_code(self):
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
        project = Project.objects.get()
        self.assertEqual(project.project_code, project_code_for(project.pk))

    def test_unchanged_round_trip_adds_nothing(self):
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
        progress_before = PhysicalProgress.objects.count()

        _batch, result = self._import(self._download(), date(2026, 10, 5))

        self.assertEqual(result["created"], 0)
        self.assertEqual(result["updated"], 1)
        self.assertEqual(Project.objects.count(), 1)
        self.assertEqual(PhysicalProgress.objects.count(), progress_before)

    def test_rename_updates_same_project(self):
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
        original = Project.objects.get()
        wb = self._download()
        ws = wb["All Projects"]
        ws.cell(2, self._column(ws, "Name of Project"), "HWC Alpha (New Building)")

        self._import(wb, date(2026, 10, 5))

        self.assertEqual(Project.objects.count(), 1)
        renamed = Project.objects.get()
        self.assertEqual(renamed.pk, original.pk)
        self.assertEqual(renamed.project_name, "HWC Alpha (New Building)")

    def test_blank_cell_keeps_saved_value(self):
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
        wb = self._download()
        ws = wb["All Projects"]
        ws.cell(2, self._column(ws, "A. A Amount (Cr)")).value = None
        ws.cell(2, self._column(ws, "Block")).value = None

        self._import(wb, date(2026, 10, 5))

        project = Project.objects.get()
        self.assertEqual(project.block.name_en, "Patna Sadar")
        aa = AdministrativeApproval.objects.get(project=project)
        self.assertEqual(aa.amount, Decimal("15000000"))

    def test_one_percent_is_not_read_as_hundred(self):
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
        wb = self._download()
        ws = wb["All Projects"]
        ws.cell(2, self._column(ws, "Present Physical (%)"), 1)

        self._import(wb, date(2026, 10, 5))

        latest = PhysicalProgress.objects.order_by("-report_date", "-id").first()
        self.assertEqual(latest.physical_pct, Decimal("1"))

    def test_duplicate_and_unknown_codes_are_skipped(self):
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
        wb = self._download()
        ws = wb["All Projects"]
        code_col = self._column(ws, "Project Code")
        name_col = self._column(ws, "Name of Project")
        ws.append([cell.value for cell in ws[2]])  # copy-pasted row, same code
        ws.cell(3, name_col, "HWC Copy")
        ws.append([cell.value for cell in ws[2]])
        ws.cell(4, code_col, "PRJ-999999")
        ws.cell(4, name_col, "HWC Ghost")

        batch, result = self._import(wb, date(2026, 10, 5))

        self.assertEqual(result["skipped"], 3)
        self.assertEqual(result["created"], 0)
        self.assertEqual(Project.objects.count(), 1)
        self.assertEqual(Project.objects.get().project_name, "HWC Alpha")
        types = sorted(
            ImportIssue.objects.filter(
                batch=batch, severity=IssueSeverity.BLOCKER
            ).values_list("issue_type", flat=True)
        )
        self.assertEqual(
            types,
            [
                "DUPLICATE_PROJECT_CODE",
                "DUPLICATE_PROJECT_CODE",
                "UNKNOWN_PROJECT_CODE",
            ],
        )

    def test_blank_code_row_still_creates_new_project(self):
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
        wb = self._download()
        ws = wb["All Projects"]
        ws.append([cell.value for cell in ws[2]])
        ws.cell(3, self._column(ws, "Project Code")).value = None
        ws.cell(3, self._column(ws, "Name of Project"), "HWC Beta")
        ws.cell(3, self._column(ws, "Location"), "Loc B")

        _batch, result = self._import(wb, date(2026, 10, 5))

        self.assertEqual(result["created"], 1)
        self.assertEqual(Project.objects.count(), 2)
        self.assertTrue(
            Project.objects.filter(
                project_name="HWC Beta", project_code__isnull=False
            ).exists()
        )
