"""Default "Status priority" order: In Progress (highest A.A. Amount first) →
Work Not Started → Land Issue → Dropped → Others → LoA / Agreement →
Completed → In-tender, the same on the register, its Excel and the
Interactive report."""

import json
from decimal import Decimal
from io import BytesIO

from django.test import SimpleTestCase, TestCase, override_settings
from openpyxl import load_workbook

from report_gen.abstract import status_priority_row_key
from report_gen.models import District, Project, ProjectStatus
from report_gen.schema_models import AdministrativeApproval

REGISTER_URL = "/api/app/report-gen/project-master/"
EXPORT_URL = "/api/app/report-gen/project-master/export/"
INTERACTIVE_URL = "/api/app/report-gen/interactive/"
CRORE = Decimal("10000000")
NO_TOOLBAR = {"SHOW_TOOLBAR_CALLBACK": lambda request: False}


class StatusPriorityRowKeyTests(SimpleTestCase):
    def _order(self, rows):
        return [row["project_name"] for row in sorted(rows, key=status_priority_row_key)]

    def test_full_sequence_and_in_progress_by_amount(self):
        rows = [
            {"project_name": "tender", "status": "IN_TENDER"},
            {"project_name": "done", "status": "COMPLETED", "aa_amount": "999"},
            {"project_name": "loa", "status": "LOA_ISSUED"},
            {"project_name": "others", "status": "OTHERS"},
            {"project_name": "dropped", "status": "DROPPED"},
            {"project_name": "land", "status": "LAND_ISSUE"},
            {"project_name": "not started", "status": "NOT_STARTED"},
            {"project_name": "ip blank", "status": "IN_PROGRESS", "aa_amount": ""},
            {"project_name": "ip small", "status": "IN_PROGRESS", "aa_amount": "2"},
            {"project_name": "ip big", "status": "IN_PROGRESS", "aa_amount": "50"},
        ]
        self.assertEqual(
            self._order(rows),
            [
                "ip big",
                "ip small",
                "ip blank",
                "not started",
                "land",
                "dropped",
                "others",
                "loa",
                "done",
                "tender",
            ],
        )

    def test_blank_status_sits_with_others(self):
        rows = [
            {"project_name": "b blank", "status": ""},
            {"project_name": "loa", "status": "LOA_ISSUED"},
            {"project_name": "a others", "status": "OTHERS"},
            {"project_name": "dropped", "status": "DROPPED"},
        ]
        self.assertEqual(self._order(rows), ["dropped", "a others", "b blank", "loa"])

    def test_amount_text_with_commas_and_bad_text(self):
        rows = [
            {"project_name": "bad", "status": "IN_PROGRESS", "aa_amount": "n/a"},
            {"project_name": "small", "status": "IN_PROGRESS", "aa_amount": "99.5"},
            {"project_name": "comma", "status": "IN_PROGRESS", "aa_amount": "1,250.5"},
        ]
        self.assertEqual(self._order(rows), ["comma", "small", "bad"])


@override_settings(DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR)
class StatusPriorityEndpointTests(TestCase):
    """One district, so district grouping never changes the order under test."""

    EXPECTED = [
        "SP Z Big",  # In Progress 50 Cr: the amount beats the name
        "SP A Small",  # In Progress 2 Cr
        "SP B No AA",  # In Progress, no A.A.: last of In Progress
        "SP Not Started",
        "SP Land Issue",
        "SP Dropped",
        "SP Others",
        "SP Status Blank",  # blank status sits with Others
        "SP LoA",
        "SP Completed",  # 100 Cr does not lift it
        "SP In Tender",
    ]

    def setUp(self):
        from authentication.models import User

        self.district = District.objects.create(name_en="SP Patna")
        # Created in a jumbled order so the primary key cannot fake the result.
        self._project("SP In Tender", ProjectStatus.IN_TENDER)
        self._project("SP Completed", ProjectStatus.COMPLETED, crore=100)
        self._project("SP A Small", ProjectStatus.IN_PROGRESS, crore=2)
        self._project("SP Status Blank", "")
        self._project("SP LoA", ProjectStatus.LOA_ISSUED)
        self._project("SP B No AA", ProjectStatus.IN_PROGRESS)
        self._project("SP Others", ProjectStatus.OTHERS)
        self._project("SP Dropped", ProjectStatus.DROPPED)
        self._project("SP Z Big", ProjectStatus.IN_PROGRESS, crore=50)
        self._project("SP Land Issue", ProjectStatus.LAND_ISSUE)
        self._project("SP Not Started", ProjectStatus.NOT_STARTED)
        su = User.objects.create_user(
            username="sp-su",
            email="sp-su@example.com",
            password="pass12345",
            role=User.Role.SU,
        )
        self.client.force_login(su)

    def _project(self, name, status, crore=None):
        project = Project.objects.create(
            project_name=name,
            natural_key=f"nk-{name}",
            district=self.district,
            status=status,
        )
        if crore is not None:
            AdministrativeApproval.objects.create(
                project=project, amount=Decimal(crore) * CRORE
            )
        return project

    def _register_names(self, **params):
        response = self.client.get(REGISTER_URL, params)
        self.assertEqual(response.status_code, 200)
        return [row["project_name"] for row in response.json()["projects"]]

    def _sheet_names(self, content):
        names = set(self.EXPECTED)
        sheet = load_workbook(BytesIO(content)).worksheets[0]
        return [cell for row in sheet.values for cell in row if cell in names]

    def _interactive(self, path, **payload):
        response = self.client.post(
            f"{INTERACTIVE_URL}{path}",
            data=json.dumps(payload),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        return response

    def test_register_default_order(self):
        self.assertEqual(self._register_names(), self.EXPECTED)

    def test_register_with_column_filter_still_sorts_by_amount(self):
        # Filters annotate only the columns they need; the order must add A.A. itself.
        filters = json.dumps({"district": [self.district.name_en]})
        self.assertEqual(self._register_names(filters=filters), self.EXPECTED)

    def test_register_excel_export(self):
        response = self.client.get(EXPORT_URL, {"file": "xlsx_single"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._sheet_names(response.content), self.EXPECTED)

    def test_interactive_excel_with_aa_column_unticked(self):
        response = self._interactive(
            "export/", sheet_by="", columns=["project_name", "status"]
        )
        self.assertEqual(self._sheet_names(response.content), self.EXPECTED)

    def test_interactive_preview_rows(self):
        rows = self._interactive(
            "preview/", sheet_by="", columns=["project_name"]
        ).json()["rows"]
        self.assertEqual([row["project_name"] for row in rows], self.EXPECTED)

    def test_user_sort_overrides_status_priority(self):
        self.assertEqual(
            self._register_names(sort="project_name", dir="asc"),
            sorted(self.EXPECTED, key=str.lower),
        )
