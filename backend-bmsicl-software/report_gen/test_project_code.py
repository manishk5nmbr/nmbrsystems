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
    District,
    ImportIssue,
    IssueSeverity,
    PhysicalProgress,
    Project,
    project_code_for,
)
from report_gen.parser import parse_district_wise
from report_gen.project_export import (
    build_project_export_bytes,
    district_groups,
    export_rows,
)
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


class _ExportImportTestCase(TestCase):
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

    def _download(self, by_district=False):
        path = Path(self.tmp.name) / "download.xlsx"
        path.write_bytes(
            build_project_export_bytes(export_rows(), by_district=by_district)
        )
        return load_workbook(path)

    def _column(self, ws, label):
        for cell in ws[1]:
            if (cell.value or "").replace("\n", " ").split() == label.split():
                return cell.column
        raise AssertionError(f"missing column {label}")


class ProjectCodeRoundTripTests(_ExportImportTestCase):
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


def _project(sl, district, name):
    block = f"{district} Sadar" if district else "Sadar"
    return [sl, district, block, f"Loc {name}", name, "PM-ABHIM", 1.5, 40, "In Progress"]


class DistrictWiseExportTests(_ExportImportTestCase):
    """District-wise download holds exactly the full-data rows, one sheet per
    district, and imports back the same way."""

    def setUp(self):
        super().setUp()
        # As in production, districts already exist before projects are imported.
        for name in ("Patna", "Gaya Ji", "Saran"):
            District.objects.get_or_create(name_en=name)

    def _seed_three_districts(self):
        self._seed(
            [
                _project(1, "Patna", "HWC Alpha"),
                _project(2, "Gaya Ji", "HWC Beta"),
                _project(3, "Patna", "HWC Gamma"),
                _project(4, "Saran", "HWC Delta"),
            ]
        )

    def _rows_by_code(self, ws):
        code_col = self._column(ws, "Project Code")
        sl_col = self._column(ws, "Sl. No.")
        rows = {}
        for row in ws.iter_rows(min_row=2, values_only=True):
            if not any(row):
                continue
            values = list(row)
            values[sl_col - 1] = None  # Sl. No. restarts per sheet
            rows[row[code_col - 1]] = values
        return rows

    def test_sheets_are_districts_a_to_z_then_notes(self):
        self._seed_three_districts()
        wb = self._download(by_district=True)
        self.assertEqual(wb.sheetnames, ["Gaya Ji", "Patna", "Saran", "Notes"])

    def test_same_rows_and_values_as_full_data(self):
        self._seed_three_districts()
        full = self._rows_by_code(self._download()["All Projects"])
        district_wb = self._download(by_district=True)

        seen = {}
        for name in district_wb.sheetnames:
            if name == "Notes":
                continue
            ws = district_wb[name]
            sheet_rows = self._rows_by_code(ws)
            for code in sheet_rows:
                self.assertNotIn(code, seen, f"{code} on two sheets")
            seen.update(sheet_rows)
            district_col = self._column(ws, "District Name")
            for values in sheet_rows.values():
                self.assertEqual(values[district_col - 1], name)

        self.assertEqual(len(full), 4)
        self.assertEqual(seen, full)

    def test_district_wise_round_trip_updates_same_projects(self):
        self._seed_three_districts()
        progress_before = PhysicalProgress.objects.count()
        wb = self._download(by_district=True)
        ws = wb["Patna"]
        ws.cell(2, self._column(ws, "Name of Project"), "HWC Alpha (New Building)")

        _batch, result = self._import(wb, date(2026, 10, 5))

        self.assertEqual(result["created"], 0)
        self.assertEqual(result["skipped"], 0)
        self.assertEqual(result["updated"], 4)
        self.assertEqual(Project.objects.count(), 4)
        self.assertEqual(PhysicalProgress.objects.count(), progress_before)
        self.assertTrue(
            Project.objects.filter(project_name="HWC Alpha (New Building)").exists()
        )

    def test_groups_ignore_case_and_keep_capitalised_name(self):
        rows = [
            {"district": "saran", "project_code": "A"},
            {"district": "Patna", "project_code": "B"},
            {"district": "Saran", "project_code": "C"},
            {"district": "saran", "project_code": "D"},
            {"district": "", "project_code": "E"},
        ]
        groups = district_groups(rows)
        self.assertEqual(
            [(name, [r["project_code"] for r in group]) for name, group in groups],
            [("Patna", ["B"]), ("Saran", ["A", "C", "D"]), ("No District", ["E"])],
        )

    def test_no_district_sheet_name_is_not_read_as_district(self):
        wb = Workbook()
        ws = wb.active
        ws.title = "No District"
        ws.append(HEADERS)
        ws.append(_project(1, None, "HWC Alpha"))
        path = Path(self.tmp.name) / "no-district.xlsx"
        wb.save(path)

        parsed = parse_district_wise(path)

        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0].district_raw, "")
