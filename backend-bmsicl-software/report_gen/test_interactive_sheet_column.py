from importlib import import_module
from unittest.mock import patch

from authentication.models import User
from django.apps import apps
from django.test import TestCase, override_settings
from report_gen.interactive import _group_rows, build_interactive_preview
from report_gen.models import InteractivePreset, ReportColumnLayout

ROWS = [
    {"id": 1, "district": "Patna", "block": "Danapur", "project_name": "A", "status": ""},
    {"id": 2, "district": "Patna", "block": "Phulwari", "project_name": "B", "status": ""},
    {"id": 3, "district": "Gaya", "block": "Tekari", "project_name": "C", "status": ""},
]
TWO_DISTRICTS = {"text": {"district": ["Patna", "Gaya"]}, "number": {}, "date": {}}

NO_TOOLBAR = override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)


def _preview(sheet_by, columns):
    with patch("report_gen.interactive._project_rows", return_value=[dict(r) for r in ROWS]):
        return build_interactive_preview(sheet_by, columns, None, TWO_DISTRICTS, None)


class UntickedSheetColumnTests(TestCase):
    def test_unticked_sheet_and_district_columns_stay_out_of_the_report(self):
        preview = _preview("block", ["project_name"])
        self.assertEqual(
            [col["key"] for col in preview["columns"]], ["sl_no", "project_name"]
        )

    def test_ticked_sheet_column_stays_where_it_was_asked_for(self):
        preview = _preview("block", ["block", "project_name"])
        self.assertEqual(
            [col["key"] for col in preview["columns"]],
            ["sl_no", "block", "project_name"],
        )

    def test_per_district_zip_still_splits_on_an_unticked_sheet_column(self):
        preview = _preview("block", ["project_name"])
        self.assertTrue(preview["split_by_district"])
        patna = [row for row in preview["rows"] if row["district"] == "Patna"]
        names = sorted(bucket["name"] for bucket in _group_rows(patna, "block"))
        self.assertEqual(names, ["Danapur", "Phulwari"])


class SavedReportColumnsMigrationTests(TestCase):
    def migrate(self):
        module = import_module("report_gen.migrations.0080_preset_sheet_columns")
        module.add_sheet_columns(apps, None)

    def test_adds_the_columns_the_preview_used_to_add_last(self):
        child = InteractivePreset.objects.create(
            title="Child", sheet_by="block", columns=["project_name"]
        )
        grouped = InteractivePreset.objects.create(
            title="Grouped", sheet_by="district", columns=["project_name"]
        )
        self.migrate()
        child.refresh_from_db()
        grouped.refresh_from_db()
        self.assertEqual(child.columns, ["project_name", "block", "district"])
        self.assertEqual(grouped.columns, ["project_name", "district"])

    def test_leaves_listed_columns_and_one_sheet_reports_alone(self):
        listed = InteractivePreset.objects.create(
            title="Listed", sheet_by="district", columns=["district", "project_name"]
        )
        single = InteractivePreset.objects.create(
            title="Single", sheet_by="", columns=["project_name"]
        )
        self.migrate()
        listed.refresh_from_db()
        single.refresh_from_db()
        self.assertEqual(listed.columns, ["district", "project_name"])
        self.assertEqual(single.columns, ["project_name"])

    def test_saved_layout_shows_the_columns_too(self):
        preset = InteractivePreset.objects.create(
            title="Layout", sheet_by="district", columns=["project_name"]
        )
        layout = ReportColumnLayout.objects.create(
            code=f"interactive-preset-{preset.id}",
            column_keys=["project_name"],
            hidden_keys=["district", "fund"],
        )
        self.migrate()
        layout.refresh_from_db()
        self.assertEqual(layout.column_keys, ["project_name", "district"])
        self.assertEqual(layout.hidden_keys, ["fund"])


@NO_TOOLBAR
class SavedReportLayoutFollowsSaveTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="layout-owner", email="owner@example.com", password="pass12345"
        )
        self.other = User.objects.create_user(
            username="layout-other", email="other@example.com", password="pass12345"
        )
        self.preset = InteractivePreset.objects.create(
            title="Saved",
            sheet_by="district",
            columns=["project_name", "district"],
            created_by=self.owner,
        )
        self.code = f"interactive-preset-{self.preset.id}"
        self.client.force_login(self.owner)

    def layout(self, user, keys, hidden=()):
        return ReportColumnLayout.objects.create(
            code=self.code, user=user, column_keys=keys, hidden_keys=list(hidden)
        )

    def save(self, columns):
        response = self.client.post(
            f"/api/app/report-gen/interactive/presets/{self.preset.id}/",
            {"title": "Saved", "sheet_by": "district", "columns": columns},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)

    def test_unticked_column_is_hidden_and_a_newly_ticked_one_shows(self):
        mine = self.layout(self.owner, ["district", "project_name", "block"], ["block"])
        self.save(["project_name", "block", "fund"])
        mine.refresh_from_db()
        self.assertEqual(mine.column_keys, ["district", "project_name", "block", "fund"])
        self.assertEqual(mine.hidden_keys, ["district"])

    def test_another_logins_layout_is_left_alone(self):
        self.layout(self.owner, ["district", "project_name"])
        theirs = self.layout(self.other, ["district", "project_name"])
        self.save(["project_name"])
        theirs.refresh_from_db()
        self.assertEqual(theirs.hidden_keys, [])

    def test_a_shared_default_layout_is_copied_not_changed(self):
        shared = self.layout(None, ["district", "project_name"])
        self.save(["project_name"])
        shared.refresh_from_db()
        self.assertEqual(shared.hidden_keys, [])
        mine = ReportColumnLayout.objects.get(code=self.code, user=self.owner)
        self.assertEqual(mine.hidden_keys, ["district"])

    def test_report_without_a_layout_gets_none(self):
        self.save(["project_name"])
        self.assertFalse(ReportColumnLayout.objects.filter(code=self.code).exists())
