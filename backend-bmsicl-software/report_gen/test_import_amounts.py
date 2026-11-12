from datetime import date
from decimal import Decimal
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory

from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from openpyxl import Workbook

from report_gen.master_grid import _amount
from report_gen.models import (
    AdministrativeApproval,
    AdministrativeRevision,
    ConsultantMaster,
    ConsultantType,
    District,
    Project,
    ProjectAgreement,
    TechnicalRevision,
)
from report_gen.parser import _parse_amount_at, parse_district_wise
from report_gen.services import apply_import_batch, create_import_batch


class ParseAmountCellTests(SimpleTestCase):
    def test_blank_cell_has_no_amount(self):
        for row in ([None], [""], ["   "], []):
            self.assertEqual(_parse_amount_at(row, 0), (None, "", ""))
        self.assertEqual(_parse_amount_at([None], None), (None, "", ""))

    def test_text_cell_has_no_amount_but_keeps_the_wording(self):
        self.assertEqual(
            _parse_amount_at(["Work allotted in package"], 0),
            (None, "", "Work allotted in package"),
        )

    def test_typed_zero_stays_zero(self):
        self.assertEqual(_parse_amount_at([0], 0)[0], Decimal("0"))
        self.assertEqual(_parse_amount_at(["0"], 0)[0], Decimal("0"))


class _ImportTestCase(TestCase):
    """Imports a one-sheet register; each row gets the test district first."""

    HEADERS = [
        "District Name",
        "Name of Project",
        "A. A Amount (Cr)",
        "Name of Agency",
        "Agreement Amount (Cr.)",
    ]

    def setUp(self):
        design_type, _ = ConsultantType.objects.get_or_create(
            name="Design Consultant", defaults={"is_active": True}
        )
        ConsultantMaster.objects.create(
            name="Amount Consultant", consultant_type=design_type, serial_number=77
        )
        self.district = District.objects.create(name_en="Amount District")
        User = get_user_model()
        self.user = User.objects.create_user(
            username="amount-import", email="amount@example.com", role=User.Role.SU
        )

    def _import(self, rows, headers=None):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "All Projects"
        sheet.append(headers or self.HEADERS)
        for row in rows:
            sheet.append([self.district.name_en, *row])
        with TemporaryDirectory() as folder:
            path = Path(folder) / "amounts.xlsx"
            workbook.save(path)
            batch = create_import_batch(
                path=path,
                as_on_date=date(2026, 10, 5),
                user=self.user,
                parsed_rows=parse_district_wise(path),
            )
            apply_import_batch(batch)


class ImportAmountTests(_ImportTestCase):
    ROWS = [
        ["Blank", None, "Agency", None],
        ["Typed zero", 0, "Agency", 0],
        ["Text", 0.75, "Agency", "Work allotted in package"],
        ["Real", 0.428, "Agency", 2.277],
    ]

    def _agreement(self, project_name):
        return ProjectAgreement.objects.get(project__project_name=project_name)

    def test_blank_and_text_amounts_download_blank(self):
        self._import(self.ROWS)

        self.assertEqual(_amount(self._agreement("Blank").agreement_amount), "")
        self.assertFalse(
            AdministrativeApproval.objects.filter(
                project__project_name="Blank"
            ).exists()
        )
        text = self._agreement("Text")
        self.assertEqual(_amount(text.agreement_amount), "")
        self.assertIn("package", text.agreement_amount_comments)
        self.assertEqual(_amount(self._agreement("Typed zero").agreement_amount), "0")
        self.assertEqual(_amount(self._agreement("Real").agreement_amount), "2.277")

    def test_text_only_revised_cells_keep_their_wording(self):
        self._import(
            [
                ["Revised text", "Revision under process", "Awaited from dept"],
                ["Revised amount text", None, "Sent to HQ"],
            ],
            headers=[
                "District Name",
                "Name of Project",
                "Revised A.A. Amount (In Cr.)",
                "Revised Amount (In Cr.)",
            ],
        )

        revision = AdministrativeRevision.objects.get(
            project__project_name="Revised text"
        )
        self.assertIsNone(revision.revised_amount)
        self.assertIn("Revision under process", revision.remarks)
        self.assertIn("Awaited from dept", revision.remarks)
        # A technical revision has no remarks field, and the form never saves
        # one without an amount, so text alone does not create one.
        self.assertFalse(TechnicalRevision.objects.exists())
        revision = AdministrativeRevision.objects.get(
            project__project_name="Revised amount text"
        )
        self.assertIsNone(revision.revised_amount)
        self.assertEqual(revision.remarks, "Sent to HQ")

    def test_migration_blanks_imported_zeros_only(self):
        self._import(self.ROWS)
        project = Project.objects.get(project_name="Blank")
        approval = AdministrativeApproval.objects.create(project=project, amount=0)
        imported = self._agreement("Blank")
        imported.agreement_amount = 0
        imported.save()
        manual = ProjectAgreement.objects.create(
            project=project, source="manual", agreement_amount=0
        )

        migration = import_module(
            "report_gen.migrations.0081_blank_imported_zero_amounts"
        )
        migration.blank_imported_zero_amounts(apps, None)

        approval.refresh_from_db()
        imported.refresh_from_db()
        manual.refresh_from_db()
        self.assertIsNone(approval.amount)
        self.assertIsNone(imported.agreement_amount)
        self.assertEqual(manual.agreement_amount, 0)
        self.assertEqual(_amount(self._agreement("Real").agreement_amount), "2.277")

    def test_migration_keeps_zero_aa_saved_in_the_form(self):
        project = Project.objects.create(
            natural_key="nk-form-aa", project_name="Form", district=self.district
        )
        saved_in_form = [
            AdministrativeApproval.objects.create(
                project=project, amount=0, letter_no="AA/12"
            ),
            AdministrativeApproval.objects.create(
                project=project, amount=0, approval_date=date(2025, 4, 1)
            ),
            AdministrativeApproval.objects.create(
                project=project, amount=0, attachment="aa/letter.pdf"
            ),
        ]
        imported = AdministrativeApproval.objects.create(
            project=project, amount=0, remarks="Under process"
        )

        migration = import_module(
            "report_gen.migrations.0081_blank_imported_zero_amounts"
        )
        migration.blank_imported_zero_amounts(apps, None)

        for approval in saved_in_form:
            approval.refresh_from_db()
            self.assertEqual(approval.amount, 0)
        imported.refresh_from_db()
        self.assertIsNone(imported.amount)


class ReimportWithoutCodeTests(_ImportTestCase):
    """Rows without a Project Code update the saved project with the same name."""

    HEADERS = [
        "District Name",
        "Name of Project",
        "A. A Amount (Cr)",
        "Revised A.A. Amount (In Cr.)",
        "Name of Agency",
        "Agreement Amount (Cr.)",
    ]
    SAVED = (Decimal("50000000"), Decimal("65000000"), Decimal("30000000"))

    def setUp(self):
        super().setUp()
        self._import([["Saved", 5, 6.5, "Agency", 3]])
        self.assertEqual(self._saved_amounts(), self.SAVED)

    def _saved_amounts(self):
        project = Project.objects.get(project_name="Saved")
        return (
            AdministrativeApproval.objects.get(project=project).amount,
            AdministrativeRevision.objects.get(project=project).revised_amount,
            ProjectAgreement.objects.get(project=project).agreement_amount,
        )

    def test_blank_cells_keep_saved_amounts(self):
        self._import([["Saved", None, None, "Agency", None]])

        self.assertEqual(self._saved_amounts(), self.SAVED)

    def test_text_cells_keep_saved_amounts_and_save_the_wording(self):
        self._import([["Saved", "Under process", "Awaited", "Agency", "In package"]])

        self.assertEqual(self._saved_amounts(), self.SAVED)
        project = Project.objects.get(project_name="Saved")
        self.assertEqual(
            AdministrativeApproval.objects.get(project=project).remarks,
            "Under process",
        )
        self.assertEqual(
            AdministrativeRevision.objects.get(project=project).remarks, "Awaited"
        )
        self.assertEqual(
            ProjectAgreement.objects.get(project=project).agreement_amount_comments,
            "In package",
        )

    def test_typed_zero_replaces_saved_amounts(self):
        self._import([["Saved", 0, 0, "Agency", 0]])

        self.assertEqual(self._saved_amounts(), (0, 0, 0))
