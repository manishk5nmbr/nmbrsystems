from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import NamedTemporaryFile

from django.test import SimpleTestCase, TestCase
from openpyxl import Workbook

from report_gen.models import (Agency, Block, Constituency, Contract, District,
                               FacilityType, ImportIssue, Project, Scheme)
from report_gen.official_geo import suggest_block, suggest_constituency
from report_gen.parser import parse_district_wise
from report_gen.services import (apply_import_batch, create_import_batch,
                                 get_or_create_district, get_or_create_scheme)
from report_gen.views import _unused_master_qs


class ParseMergedCellsTests(SimpleTestCase):
    def test_vertical_merges_copy_value_to_every_row(self):
        wb = Workbook()
        ws = wb.active
        ws.title = "Araria"
        ws.append(
            [
                "Sl. No.",
                "District Name",
                "Block",
                "Location",
                "Name of Project",
                "Source of Fund",
                "A. A Amount (Cr)",
                "Name of Agency",
                "Agreement Amount (Cr.)",
                "Current Status",
            ]
        )
        ws.append(
            [
                1,
                "Araria",
                "Raniganj",
                "Hansa",
                "HWC",
                "PM-ABHIM",
                0.428,
                "Sunshine Construction & Developers Pvt. Ltd.",
                "3,45,67,752 Cr (Package) 05.12.2024",
                "steel Structure/ Truss Erection",
            ]
        )
        ws.append(
            [
                2,
                "Araria",
                "Raniganj",
                "Gunbanti",
                None,
                None,
                None,
                "Sunshine Construction & Developers Pvt. Ltd.",
                None,
                None,
            ]
        )
        ws.merge_cells("E2:E3")
        ws.merge_cells("F2:F3")
        ws.merge_cells("G2:G3")
        ws.merge_cells("I2:I3")
        ws.merge_cells("J2:J3")
        with NamedTemporaryFile(suffix=".xlsx") as tmp:
            wb.save(tmp.name)
            parsed = parse_district_wise(tmp.name)

        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0].location_raw, "Hansa")
        self.assertEqual(parsed[1].location_raw, "Gunbanti")
        for row in parsed:
            self.assertEqual(row.project_name, "HWC")
            self.assertEqual(row.fund_raw, "PM-ABHIM")
            self.assertEqual(row.aa_value, Decimal("0.428"))
            self.assertEqual(row.agreement_raw, "3,45,67,752 Cr (Package) 05.12.2024")
            self.assertEqual(row.status_text, "steel Structure/ Truss Erection")
            self.assertTrue(
                any(issue.issue_type == "PACKAGE_AMOUNT" for issue in row.issues)
            )


class UnusedMasterQueryTests(TestCase):
    def test_constituencies_with_projects_are_kept(self):
        district = District.objects.create(name_en="Test District")
        unused = Constituency.objects.create(district=district, name_en="Unused VS")
        used = Constituency.objects.create(district=district, name_en="Used VS")
        Project.objects.create(
            natural_key="nk-used-vs",
            project_name="PHC",
            district=district,
            constituency=used,
        )
        ids = set(_unused_master_qs("constituencies").values_list("id", flat=True))
        self.assertEqual(ids, {unused.id})

    def test_district_filter_scopes_unused_blocks(self):
        first = District.objects.create(name_en="District One")
        second = District.objects.create(name_en="District Two")
        keep = Block.objects.create(district=first, name_en="Block One")
        Block.objects.create(district=second, name_en="Block Two")
        ids = set(
            _unused_master_qs("blocks", district_id=first.id).values_list(
                "id", flat=True
            )
        )
        self.assertEqual(ids, {keep.id})

    def test_official_districts_are_not_unused(self):
        official = District.objects.create(name_en="Araria")
        extra = District.objects.create(name_en="Typo District")
        ids = set(_unused_master_qs("districts").values_list("id", flat=True))
        self.assertIn(extra.id, ids)
        self.assertNotIn(official.id, ids)


class PurgeUnusedMastersTests(TestCase):
    def test_clearing_projects_removes_unused_masters_and_keeps_official_districts(self):
        from report_gen.views import _purge_unused_master_items

        official = District.objects.create(name_en="Araria")
        extra = District.objects.create(name_en="Typo District")
        used_block = Block.objects.create(district=official, name_en="Forbesganj")
        unused_block = Block.objects.create(district=official, name_en="Spare Block")
        used_agency = Agency.objects.create(name="Used Agency")
        unused_agency = Agency.objects.create(name="Spare Agency")
        project = Project.objects.create(
            natural_key="nk-clear-1",
            project_name="HWC",
            district=official,
            block=used_block,
        )
        Contract.objects.create(project=project, agency=used_agency)

        Project.objects.all().delete()
        deleted = _purge_unused_master_items()

        self.assertEqual(deleted["agencies"], 2)
        self.assertEqual(deleted["blocks"], 2)
        self.assertGreaterEqual(deleted["districts"], 1)
        self.assertFalse(Agency.objects.filter(id=used_agency.id).exists())
        self.assertFalse(Agency.objects.filter(id=unused_agency.id).exists())
        self.assertFalse(Block.objects.filter(id=used_block.id).exists())
        self.assertFalse(Block.objects.filter(id=unused_block.id).exists())
        self.assertTrue(District.objects.filter(id=official.id).exists())
        self.assertFalse(District.objects.filter(id=extra.id).exists())


class DistrictImportTests(TestCase):
    def test_unknown_district_is_created(self):
        created = get_or_create_district("Gaya Ji", "Gaya Ji")
        self.assertIsNotNone(created)
        self.assertEqual(created.name_en, "Gaya Ji")
        again = get_or_create_district("gaya ji", "Gaya Ji")
        self.assertEqual(again.id, created.id)


class SchemeImportTests(TestCase):
    def test_unknown_scheme_is_created_from_fund_name(self):
        created = get_or_create_scheme("New State Programme")
        self.assertIsNotNone(created)
        self.assertEqual(created.name_en, "New State Programme")
        self.assertEqual(created.code, "NEW-STATE-PROGRAMME")
        again = get_or_create_scheme("new state programme")
        self.assertEqual(again.id, created.id)

    def test_scheme_reuses_existing_code(self):
        existing = get_or_create_scheme("PM-ABHIM")
        reused = get_or_create_scheme("PM ABHIM")
        self.assertEqual(existing.id, reused.id)


class ImportApplyCreatesMastersTests(TestCase):
    def test_apply_creates_missing_district_scheme_block_and_agency(self):
        wb = Workbook()
        ws = wb.active
        ws.title = "Gaya Ji"
        ws.append(
            [
                "Sl. No.",
                "District Name",
                "Block",
                "Vidhan Sabha",
                "Location",
                "Name of Project",
                "Source of Fund",
                "A. A Amount (Cr)",
                "Name of Agency",
                "Agreement Amount (Cr.)",
                "Current Status",
            ]
        )
        ws.append(
            [
                1,
                "Gaya Ji",
                "Belaganj",
                "Tikari",
                "Hansa",
                "HWC Belaganj",
                "Brand New Fund",
                0.5,
                "New Build Agency",
                "1 Cr",
                "In Progress",
            ]
        )
        with NamedTemporaryFile(suffix=".xlsx") as tmp:
            wb.save(tmp.name)
            parsed = parse_district_wise(tmp.name)
            batch = create_import_batch(
                path=Path(tmp.name),
                as_on_date=date(2026, 9, 5),
                user=None,
                parsed_rows=parsed,
            )
            issue_types = set(batch.issues.values_list("issue_type", flat=True))
            self.assertIn("UNKNOWN_DISTRICT_ALIAS", issue_types)
            self.assertIn("UNKNOWN_SCHEME", issue_types)
            self.assertIn("UNKNOWN_BLOCK", issue_types)
            self.assertIn("UNKNOWN_CONSTITUENCY", issue_types)
            self.assertIn("UNKNOWN_AGENCY", issue_types)
            result = apply_import_batch(batch)

        self.assertEqual(result["skipped"], 0)
        self.assertEqual(result["created"], 1)
        project = Project.objects.get()
        self.assertEqual(project.district.name_en, "Gaya Ji")
        self.assertEqual(project.scheme.name_en, "Brand New Fund")
        self.assertEqual(project.block.name_en, "Belaganj")
        self.assertEqual(project.constituency.name_en, "Tikari")
        self.assertEqual(project.project_name, "HWC Belaganj")
        self.assertTrue(Agency.objects.filter(name="New Build Agency").exists())
        self.assertEqual(Scheme.objects.count(), 1)
        self.assertEqual(District.objects.count(), 1)
        self.assertEqual(FacilityType.objects.count(), 1)
        self.assertEqual(
            list(Scheme.objects.values_list("name_en", flat=True)), ["Brand New Fund"]
        )
        self.assertEqual(FacilityType.objects.get().code, "HWC")
        self.assertFalse(Scheme.objects.filter(code="PM-ABHIM").exists())
        self.assertFalse(District.objects.filter(name_en="Araria").exists())


class OfficialGeoTests(SimpleTestCase):
    def test_official_csv_is_found_without_walking_past_root(self):
        from report_gen.official_geo import _csv_path

        self.assertIsNotNone(_csv_path("block_names.csv"))
        self.assertIsNotNone(_csv_path("vidhan_sabha.csv"))

    def test_exact_block_match(self):
        hit = suggest_block("Araria", "Forbesganj")
        self.assertTrue(hit.ok)

    def test_purnea_uses_purnia_official_list(self):
        hit = suggest_block("Purnea", "Banmankhi")
        self.assertTrue(hit.ok)

    def test_reservation_suffix_is_suggested(self):
        hit = suggest_constituency("Araria", "Raniganj")
        self.assertFalse(hit.ok)
        self.assertEqual(hit.issue, "alias")
        self.assertEqual(hit.suggested, "Raniganj (SC)")

    def test_close_block_spelling_is_suggested(self):
        hit = suggest_block("Araria", "Sikti")
        self.assertEqual(hit.suggested, "Sikty")
        self.assertIn("In data: Sikti", hit.note)

    def test_unknown_value_stays_in_note(self):
        hit = suggest_block("Araria", "Sadar")
        self.assertFalse(hit.ok)
        self.assertEqual(hit.issue, "unknown")
        self.assertIn("In data: Sadar", hit.note)


class FieldSaveKeepsValuesTests(TestCase):
    def test_unknown_masters_are_created_on_save(self):
        from report_gen.views import apply_project_field

        project = Project.objects.create(project_name="HWC", natural_key="nk-save-1")
        apply_project_field(project, "district", "Gaya Ji")
        apply_project_field(project, "block", "Sadar")
        apply_project_field(project, "constituency", "Tikari")
        apply_project_field(project, "fund", "Brand New Fund")
        apply_project_field(project, "agency", "New Build Agency")
        project.refresh_from_db()
        self.assertEqual(project.district.name_en, "Gaya Ji")
        self.assertEqual(project.block.name_en, "Sadar")
        self.assertEqual(project.constituency.name_en, "Tikari")
        self.assertEqual(project.scheme.name_en, "Brand New Fund")
        self.assertTrue(Agency.objects.filter(name="New Build Agency").exists())

    def test_district_change_keeps_block_and_vidhan_sabha_names(self):
        from report_gen.views import apply_project_field

        araria = District.objects.create(name_en="Araria")
        block = Block.objects.create(district=araria, name_en="Sadar")
        seat = Constituency.objects.create(district=araria, name_en="Jokihat")
        project = Project.objects.create(
            project_name="HWC",
            natural_key="nk-save-2",
            district=araria,
            block=block,
            constituency=seat,
        )
        apply_project_field(project, "district", "Patna")
        project.refresh_from_db()
        self.assertEqual(project.district.name_en, "Patna")
        self.assertEqual(project.block.name_en, "Sadar")
        self.assertEqual(project.block.district.name_en, "Patna")
        self.assertEqual(project.constituency.name_en, "Jokihat")
        self.assertEqual(project.constituency.district.name_en, "Patna")
        self.assertTrue(Block.objects.filter(district=araria, name_en="Sadar").exists())
