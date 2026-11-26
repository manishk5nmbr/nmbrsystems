"""Register grid: a newer photo-only Physical Progress record must not blank the
last real Current Status / Remarks text. Numeric/date fields stay strictly latest."""

from datetime import date
from decimal import Decimal

from django.test import TestCase

from report_gen.master_grid import _annotate_latest_subset
from report_gen.models import District, Project, Scheme
from report_gen.schema_models import PhysicalProgress


class PhysicalRemarksLatestNonBlankTests(TestCase):
    def setUp(self):
        district = District.objects.create(name_en="PR Patna")
        scheme = Scheme.objects.create(code="PR-NHM", name_en="NHM")
        self.project = Project.objects.create(
            project_name="PR project",
            natural_key="nk-pr-1",
            scheme=scheme,
            district=district,
        )

    def _row(self):
        return _annotate_latest_subset(
            Project.objects.filter(pk=self.project.pk)
        ).get()

    def test_blank_newer_record_keeps_previous_text(self):
        PhysicalProgress.objects.create(
            project=self.project,
            report_date=date(2026, 1, 1),
            physical_pct=Decimal("20"),
            remarks="Work in Progress",
            update_remarks="Slab done",
        )
        PhysicalProgress.objects.create(
            project=self.project,
            report_date=date(2026, 2, 1),
            physical_pct=Decimal("25"),
            remarks="",
            update_remarks="",
        )
        row = self._row()
        self.assertEqual(row.latest_physical_remarks, "Work in Progress")
        self.assertEqual(row.latest_physical_update, "Slab done")
        # numeric/date stay strictly the newest record
        self.assertEqual(row.latest_physical, Decimal("25"))
        self.assertEqual(row.latest_physical_on, date(2026, 2, 1))

    def test_new_non_blank_text_wins(self):
        PhysicalProgress.objects.create(
            project=self.project, report_date=date(2026, 1, 1), remarks="Old"
        )
        PhysicalProgress.objects.create(
            project=self.project, report_date=date(2026, 2, 1), remarks="New"
        )
        self.assertEqual(self._row().latest_physical_remarks, "New")

    def test_no_text_anywhere_stays_blank(self):
        PhysicalProgress.objects.create(
            project=self.project, report_date=date(2026, 1, 1), remarks=""
        )
        self.assertFalse(self._row().latest_physical_remarks)
