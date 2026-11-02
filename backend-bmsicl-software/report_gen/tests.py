from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from django.test import (SimpleTestCase, TestCase, TransactionTestCase,
                         override_settings)
from openpyxl import Workbook

from report_gen.models import (Agency, AgencyStatus, AgencyStatusEvent,
                               AgencyType, Block, Constituency,
                               ConsultantMaster, ConsultantType, Contract,
                               EventType, FactType, IssueCategory, UnitMaster,
                               Country, District, FacilityType,
                               FinancialForecast, FinancialReport, ImportBatch,
                               ImportBatchStatus, ImportIssue,
                               Panchayat, Project, Scheme, Subdivision)
from report_gen.official_geo import suggest_block, suggest_constituency
from report_gen.parser import parse_district_wise
from report_gen.services import (AgencyProfileError, apply_agency_profile,
                                 apply_import_batch, create_import_batch,
                                 get_or_create_district, get_or_create_scheme,
                                 remap_import_batch, resolve_district,
                                 seed_reference_data)
from report_gen.subset_copy import fill_lifecycle_subset_tables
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

    def test_district_filter_scopes_unused_subdivisions(self):
        first = District.objects.create(name_en="District One")
        second = District.objects.create(name_en="District Two")
        keep = Subdivision.objects.create(district=first, name_en="Sadar")
        Subdivision.objects.create(district=second, name_en="Other")
        ids = set(
            _unused_master_qs("subdivisions", district_id=first.id).values_list(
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
    def test_clearing_projects_removes_unused_masters_and_keeps_official_districts(
        self,
    ):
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


@override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)
class IngestClearPasswordTests(TestCase):
    def setUp(self):
        from authentication.models import User

        self.admin = User.objects.create_user(
            username="clear-admin",
            email="clear-admin@example.com",
            password="correct-password",
            role=User.Role.ADMIN,
        )
        Project.objects.create(
            natural_key="nk-clear-register",
            project_name="Clear HWC",
        )
        self.client.force_login(self.admin)

    def test_missing_password_does_not_clear(self):
        response = self.client.post(
            "/api/app/report-gen/ingest/clear/",
            {"confirm": "DELETE"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertTrue(
            Project.objects.filter(natural_key="nk-clear-register").exists()
        )

    def test_wrong_password_does_not_clear(self):
        response = self.client.post(
            "/api/app/report-gen/ingest/clear/",
            {"password": "wrong-password"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertTrue(
            Project.objects.filter(natural_key="nk-clear-register").exists()
        )

    def test_correct_password_clears_register(self):
        response = self.client.post(
            "/api/app/report-gen/ingest/clear/",
            {"password": "correct-password"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(
            Project.objects.filter(natural_key="nk-clear-register").exists()
        )


@override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)
class ImportHistoryDownloadTests(TestCase):
    def setUp(self):
        from authentication.models import User
        from django.core.files.base import ContentFile

        self.user = User.objects.create_user(
            username="ingest-dl",
            email="ingest-dl@example.com",
            password="x",
            role=User.Role.ADMIN,
        )
        self.client.force_login(self.user)
        self.present = ImportBatch.objects.create(
            source_filename="present.xlsx",
            file_sha256="a" * 64,
            as_on_date=date(2026, 9, 18),
            imported_by=self.user,
            row_count=1,
            status=ImportBatchStatus.PENDING,
        )
        self.present.upload.save(
            "present.xlsx", ContentFile(b"pk\x03\x04present"), save=True
        )
        self.missing = ImportBatch.objects.create(
            source_filename="missing.xlsx",
            file_sha256="b" * 64,
            as_on_date=date(2026, 9, 18),
            imported_by=self.user,
            row_count=1,
            status=ImportBatchStatus.PENDING,
        )
        # DB path set, but file never written to storage.
        ImportBatch.objects.filter(pk=self.missing.pk).update(
            upload="imports/does-not-exist-on-disk.xlsx"
        )
        self.missing.refresh_from_db()

    def test_history_upload_url_only_when_file_on_storage(self):
        response = self.client.get("/api/app/report-gen/ingest/")
        self.assertEqual(response.status_code, 200)
        by_id = {row["id"]: row for row in response.json()["batches"]}
        self.assertTrue(by_id[self.present.id]["upload_url"])
        self.assertEqual(by_id[self.missing.id]["upload_url"], "")

    def test_download_endpoint_404_when_file_missing(self):
        gone = self.client.get(f"/api/app/report-gen/ingest/{self.missing.id}/file/")
        self.assertEqual(gone.status_code, 404)
        ok = self.client.get(f"/api/app/report-gen/ingest/{self.present.id}/file/")
        self.assertEqual(ok.status_code, 200)


class DistrictImportTests(TestCase):
    def test_unknown_district_is_created(self):
        created = get_or_create_district("Gaya Ji", "Gaya Ji")
        self.assertIsNotNone(created)
        self.assertEqual(created.name_en, "Gaya Ji")
        again = get_or_create_district("gaya ji", "Gaya Ji")
        self.assertEqual(again.id, created.id)

    def test_gaya_resolves_to_gaya_ji(self):
        created = get_or_create_district("Gaya Ji", "Gaya Ji")
        hit = resolve_district("Gaya", "Gaya")
        self.assertEqual(hit.id, created.id)
        again = get_or_create_district("Gaya", "Gaya")
        self.assertEqual(again.id, created.id)

    def test_seed_renames_gaya_to_gaya_ji(self):
        old = District.objects.create(name_en="Gaya", division="Magadh", region="South")
        seed_reference_data()
        old.refresh_from_db()
        self.assertEqual(old.name_en, "Gaya Ji")
        self.assertEqual(District.objects.filter(name_en__iexact="Gaya").count(), 0)
        self.assertTrue(District.objects.filter(name_en="Gaya Ji").exists())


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


class ImportApplyFacilityTypeTests(TestCase):
    def test_apply_uses_excel_facility_type_column(self):
        FacilityType.objects.create(
            code="CHC",
            name_en="CHC",
            major_project_class="CHC",
            name_aliases=["Community Health Centre"],
        )
        wb = Workbook()
        ws = wb.active
        ws.title = "All Projects"
        ws.append(
            [
                "Sl. No.",
                "District Name",
                "Block",
                "Location",
                "Facility Type",
                "Name of Project",
                "Source of Fund",
                "A. A Amount (Cr)",
                "Current Status",
            ]
        )
        ws.append(
            [
                1,
                "Patna",
                "Patna Sadar",
                "Sample location",
                "Community Health Centre",
                "Building works near HWC campus",
                "PM-ABHIM",
                0.5,
                "In Progress",
            ]
        )
        with NamedTemporaryFile(suffix=".xlsx") as tmp:
            wb.save(tmp.name)
            parsed = parse_district_wise(tmp.name)
            self.assertEqual(parsed[0].facility_type_raw, "Community Health Centre")
            batch = create_import_batch(
                path=Path(tmp.name),
                as_on_date=date(2026, 9, 5),
                user=None,
                parsed_rows=parsed,
            )
            result = apply_import_batch(batch)

        self.assertEqual(result["created"], 1)
        project = Project.objects.get()
        self.assertEqual(project.facility_type.code, "CHC")
        self.assertEqual(project.facility_type.name_en, "CHC")
        self.assertEqual(FacilityType.objects.count(), 1)

    def test_apply_falls_back_to_classifier_when_facility_type_blank(self):
        wb = Workbook()
        ws = wb.active
        ws.title = "All Projects"
        ws.append(
            [
                "Sl. No.",
                "District Name",
                "Block",
                "Location",
                "Facility Type",
                "Name of Project",
                "Source of Fund",
                "A. A Amount (Cr)",
                "Current Status",
            ]
        )
        ws.append(
            [
                1,
                "Patna",
                "Patna Sadar",
                "Sample location",
                "",
                "HWC Belaganj",
                "PM-ABHIM",
                0.5,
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
            result = apply_import_batch(batch)

        self.assertEqual(result["created"], 1)
        project = Project.objects.get()
        self.assertEqual(project.facility_type.code, "HWC")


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

    def test_gaya_ji_uses_gaya_official_list(self):
        hit = suggest_block("Gaya Ji", "Belaganj")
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
        hit = suggest_block("Araria", "Nowhere")
        self.assertFalse(hit.ok)
        self.assertEqual(hit.issue, "unknown")
        self.assertIn("In data: Nowhere", hit.note)

    def test_sadar_in_araria_is_alias_for_araria_block(self):
        hit = suggest_block("Araria", "Sadar")
        self.assertFalse(hit.ok)
        self.assertEqual(hit.issue, "alias")
        self.assertEqual(hit.stored, "Sadar")
        self.assertEqual(hit.suggested, "Araria")
        self.assertEqual(hit.note, "In data: Sadar. Official list: Araria.")

    def test_sadar_alias_is_limited_to_araria(self):
        hit = suggest_block("Munger", "Sadar")
        self.assertFalse(hit.ok)
        self.assertEqual(hit.issue, "unknown")


class FieldSaveKeepsValuesTests(TestCase):
    def test_unknown_masters_are_created_on_save(self):
        from report_gen.views import apply_project_field

        project = Project.objects.create(project_name="HWC", natural_key="nk-save-1")
        apply_project_field(project, "district", "Gaya Ji")
        apply_project_field(project, "subdivision", "Tekari")
        apply_project_field(project, "block", "Sadar")
        apply_project_field(project, "panchayat", "Sample GP")
        apply_project_field(project, "constituency", "Tikari")
        apply_project_field(project, "gps_location", "24.79, 84.99")
        apply_project_field(project, "latitude", "24.79")
        apply_project_field(project, "longitude", "84.99")
        apply_project_field(project, "fund", "Brand New Fund")
        apply_project_field(project, "agency", "New Build Agency")
        project.refresh_from_db()
        self.assertEqual(project.district.name_en, "Gaya Ji")
        self.assertEqual(project.subdivision.name_en, "Tekari")
        self.assertEqual(project.block.name_en, "Sadar")
        self.assertEqual(project.panchayat.name_en, "Sample GP")
        self.assertEqual(project.constituency.name_en, "Tikari")
        self.assertEqual(project.gps_location, "24.79, 84.99")
        self.assertEqual(project.latitude, "24.79")
        self.assertEqual(project.longitude, "84.99")
        self.assertEqual(project.scheme.name_en, "Brand New Fund")
        self.assertTrue(Agency.objects.filter(name="New Build Agency").exists())

    def test_agency_notes_and_agreement_amount_comments_save_on_contract(self):
        from report_gen.views import apply_project_field

        project = Project.objects.create(
            project_name="HWC", natural_key="nk-save-notes"
        )
        apply_project_field(project, "agency_notes", "JV with local firm")
        apply_project_field(
            project, "agreement_amount_comments", "Work allotted in package"
        )
        contract = project.contracts.get()
        self.assertEqual(contract.agency_notes, "JV with local firm")
        self.assertEqual(contract.agreement_amount_comments, "Work allotted in package")

    def test_district_change_keeps_block_and_vidhan_sabha_names(self):
        from report_gen.views import apply_project_field

        araria = District.objects.create(name_en="Araria")
        block = Block.objects.create(district=araria, name_en="Sadar")
        seat = Constituency.objects.create(district=araria, name_en="Jokihat")
        subdivision = Subdivision.objects.create(district=araria, name_en="Forbesganj")
        panchayat = Panchayat.objects.create(district=araria, name_en="Hansa")
        project = Project.objects.create(
            project_name="HWC",
            natural_key="nk-save-2",
            district=araria,
            block=block,
            constituency=seat,
            subdivision=subdivision,
            panchayat=panchayat,
        )
        apply_project_field(project, "district", "Patna")
        project.refresh_from_db()
        self.assertEqual(project.district.name_en, "Patna")
        self.assertEqual(project.block.name_en, "Sadar")
        self.assertEqual(project.block.district.name_en, "Patna")
        self.assertEqual(project.constituency.name_en, "Jokihat")
        self.assertEqual(project.constituency.district.name_en, "Patna")
        self.assertEqual(project.subdivision.name_en, "Forbesganj")
        self.assertEqual(project.subdivision.district.name_en, "Patna")
        self.assertEqual(project.panchayat.name_en, "Hansa")
        self.assertEqual(project.panchayat.district.name_en, "Patna")
        self.assertTrue(Block.objects.filter(district=araria, name_en="Sadar").exists())

    def test_current_status_not_started_sets_project_status(self):
        from report_gen.models import ProjectStatus
        from report_gen.views import apply_project_field

        project = Project.objects.create(project_name="HWC", natural_key="nk-save-ns")
        apply_project_field(project, "current_status", "Not Started")
        project.refresh_from_db()
        self.assertEqual(project.status, ProjectStatus.NOT_STARTED)


class InferStatusTests(SimpleTestCase):
    def test_not_started_is_coded_before_in_progress(self):
        from report_gen.services import infer_status

        self.assertEqual(infer_status("Not Started"), "NOT_STARTED")
        self.assertEqual(infer_status("Work not started"), "NOT_STARTED")
        self.assertEqual(infer_status("Yet to start"), "NOT_STARTED")
        self.assertEqual(infer_status("Not yet started"), "NOT_STARTED")
        self.assertEqual(infer_status("In progress"), "IN_PROGRESS")
        self.assertEqual(
            infer_status("Land not available, work not started"), "LAND_ISSUE"
        )
        self.assertEqual(infer_status("Tender not started"), "IN_TENDER")


class ParseMixedValuesTests(SimpleTestCase):
    def test_parse_number_reads_units_and_skips_plain_text(self):
        from report_gen.parser import parse_number

        self.assertEqual(parse_number("12.5 Cr")[0], Decimal("12.5"))
        self.assertEqual(parse_number("Rs. 12.50 (approx)")[0], Decimal("12.50"))
        self.assertEqual(parse_number("45%")[0], Decimal("45"))
        self.assertEqual(parse_number("1 Cr")[0], Decimal("1"))
        self.assertEqual(
            parse_number("3,45,67,752 Cr (Package) 05.12.2024")[0],
            Decimal("34567752"),
        )
        self.assertIsNone(parse_number("NA")[0])
        self.assertIsNone(parse_number("Under process")[0])

    def test_parse_money_blank_zero_and_skips_double_crore_conversion(self):
        from report_gen.parser import parse_money

        self.assertEqual(parse_money(None), (Decimal("0"), "0", ""))
        self.assertEqual(parse_money(""), (Decimal("0"), "0", ""))
        self.assertEqual(parse_money("   "), (Decimal("0"), "0", ""))

        crore, raw, comment = parse_money(2.5)
        self.assertEqual(crore, Decimal("2.5"))
        self.assertEqual(comment, "")

        crore, raw, comment = parse_money(25_000_000)
        self.assertEqual(crore, Decimal("2.5"))
        self.assertEqual(comment, "")

        crore, raw, comment = parse_money("1,46,26,708 ")
        self.assertEqual(crore, Decimal("1.4626708"))
        self.assertEqual(comment, "")

        crore, raw, comment = parse_money("2.5 Cr Land not free")
        self.assertEqual(crore, Decimal("2.5"))
        self.assertIn("Land not free", comment)

        crore, raw, comment = parse_money("Under process")
        self.assertEqual(crore, Decimal("0"))
        self.assertEqual(comment, "Under process")

        crore, raw, comment = parse_money("0.6485")
        self.assertEqual(crore, Decimal("0.6485"))

        crore, raw, comment = parse_money("23.75")
        self.assertEqual(crore, Decimal("23.75"))
        # Downstream × 1 Cr keeps paisa-accurate rupees.
        self.assertEqual(crore * Decimal("10000000"), Decimal("237500000"))

        crore, raw, comment = parse_money("3 Lakh")
        self.assertEqual(crore, Decimal("0.03"))

    def test_parse_date_reads_embedded_and_named_dates(self):
        from report_gen.parser import parse_date

        self.assertEqual(parse_date("17-12-2026 (tentative)"), date(2026, 12, 17))
        self.assertEqual(parse_date("Completed on 31/03/2025"), date(2025, 3, 31))
        self.assertEqual(parse_date("05.12.2024"), date(2024, 12, 5))
        self.assertEqual(parse_date("Dec 2026"), date(2026, 12, 1))
        self.assertIsNone(parse_date("Not yet started"))
        self.assertIsNone(parse_date("NA"))

    def test_parse_date_fixes_swapped_day_month(self):
        from report_gen.parser import clean_date_raw, parse_date

        # US-style month-day when day > 12 in the second place.
        self.assertEqual(parse_date("3-21-2025"), date(2025, 3, 21))
        self.assertEqual(parse_date("03/21/2025"), date(2025, 3, 21))
        # Ambiguous day-first preference for Indian sheets.
        self.assertEqual(parse_date("05-06-2024"), date(2024, 6, 5))
        self.assertEqual(parse_date("25-09-2025"), date(2025, 9, 25))
        self.assertEqual(clean_date_raw("3-21-2025"), "21/03/2025")
        self.assertEqual(clean_date_raw("Yes"), "Yes")

    def test_all_projects_sheet_cleans_amounts_and_dates(self):
        from report_gen.parser import parse_district_wise

        wb = Workbook()
        ws = wb.active
        ws.title = "All Projects"
        ws.append(
            [
                "Sl. No.",
                "District Name",
                "Name of Project",
                "A. A Amount (Cr)",
                "A.A Comments",
                "Agreement Amount (Cr.)",
                "Agreement Amount Comments",
                "Date of Start",
                "LoA Issued",
            ]
        )
        ws.append(
            [
                1,
                "Araria",
                "Drug Warehouse",
                "",
                "Existing note",
                "1,46,26,708 ",
                "",
                "3-21-2025",
                "Yes",
            ]
        )
        ws.append(
            [
                2,
                "Patna",
                "HWC Sample",
                "2.5 Cr pending land",
                "",
                25_000_000,
                "",
                "25-09-2025",
                "Yes",
            ]
        )
        other = wb.create_sheet("Patna")
        other.append(["District Name", "Name of Project", "A. A Amount (Cr)"])
        other.append(["Patna", "Should Skip", 9])

        with TemporaryDirectory() as folder:
            path = Path(folder) / "all-projects.xlsx"
            wb.save(path)
            parsed = parse_district_wise(path)

        self.assertEqual(len(parsed), 2)
        self.assertTrue(all(row.source_sheet == "All Projects" for row in parsed))

        blank_aa = parsed[0]
        self.assertEqual(blank_aa.aa_value, Decimal("0"))
        self.assertEqual(blank_aa.agreement_value, Decimal("1.4626708"))
        self.assertEqual(blank_aa.start_raw, "21/03/2025")
        self.assertEqual(blank_aa.loa_issued_raw, "Yes")

        crore_and_rupees = parsed[1]
        self.assertEqual(crore_and_rupees.aa_value, Decimal("2.5"))
        self.assertIn("pending land", crore_and_rupees.aa_amount_comments)
        self.assertEqual(crore_and_rupees.agreement_value, Decimal("2.5"))
        self.assertEqual(crore_and_rupees.start_raw, "25/09/2025")

    def test_amount_filter_uses_number_inside_mixed_text(self):
        from report_gen.interactive import _apply_setup_filters

        rows = [
            {"aa_amount": "12.5 Cr (revised)"},
            {"aa_amount": "0.4 Cr"},
            {"aa_amount": "NA"},
            {"aa_amount": "Under process"},
        ]
        matched = _apply_setup_filters(
            rows, {"number": {"aa_amount": {"op": "gte", "value": "1"}}}
        )
        self.assertEqual([row["aa_amount"] for row in matched], ["12.5 Cr (revised)"])

    def test_between_filter_is_inclusive_and_allows_open_end(self):
        from report_gen.interactive import (
            _apply_setup_filters,
            _normalize_setup_filters,
        )

        rows = [{"aa_amount": value} for value in ("1", "5", "10", "12", "")]
        closed = _normalize_setup_filters(
            {"number": {"aa_amount": {"op": "between", "value": "10", "value_to": "5"}}}
        )
        self.assertEqual(
            [row["aa_amount"] for row in _apply_setup_filters(rows, closed)],
            ["5", "10"],
        )
        open_end = _normalize_setup_filters(
            {"number": {"aa_amount": {"op": "between", "value": "10", "value_to": ""}}}
        )
        self.assertEqual(
            [row["aa_amount"] for row in _apply_setup_filters(rows, open_end)],
            ["10", "12"],
        )
        blank = _normalize_setup_filters({"number": {"aa_amount": {"op": "blank"}}})
        self.assertEqual(len(_apply_setup_filters(rows, blank)), 1)

    def test_negative_ops_keep_blank_and_non_numeric_rows(self):
        from report_gen.interactive import (
            _apply_setup_filters,
            _normalize_setup_filters,
        )

        rows = [{"aa_amount": value} for value in ("1", "5", "10", "", "N/A")]

        def run(rule):
            filters = _normalize_setup_filters({"number": {"aa_amount": rule}})
            return [row["aa_amount"] for row in _apply_setup_filters(rows, filters)]

        self.assertEqual(run({"op": "neq", "value": "5"}), ["1", "10", "", "N/A"])
        self.assertEqual(
            run({"op": "not_between", "value": "4", "value_to": "6"}),
            ["1", "10", "", "N/A"],
        )
        # Positive comparisons still exclude cells that aren't numbers.
        self.assertEqual(run({"op": "eq", "value": "5"}), ["5"])
        self.assertEqual(run({"op": "gt", "value": "3"}), ["5", "10"])

    def test_multiple_conditions_on_one_field(self):
        from report_gen.interactive import (
            _apply_setup_filters,
            _normalize_setup_filters,
            _rule_summary,
        )

        rows = [{"aa_amount": value} for value in ("20", "50", "75", "100", "150")]
        and_rule = _normalize_setup_filters(
            {
                "number": {
                    "aa_amount": {
                        "join": "and",
                        "conditions": [
                            {"op": "gt", "value": "50"},
                            {"op": "lt", "value": "100"},
                            {"op": "gt", "value": ""},  # incomplete, dropped
                        ],
                    }
                }
            }
        )
        stored = and_rule["number"]["aa_amount"]
        self.assertEqual(len(stored["conditions"]), 2)
        self.assertEqual(stored["op"], "gt")  # legacy readers still see the first condition
        self.assertEqual(_rule_summary(stored), "> 50 AND < 100")
        self.assertEqual(
            [row["aa_amount"] for row in _apply_setup_filters(rows, and_rule)], ["75"]
        )
        or_rule = _normalize_setup_filters(
            {
                "number": {
                    "aa_amount": {
                        "join": "or",
                        "conditions": [
                            {"op": "lt", "value": "30"},
                            {"op": "not_between", "value": "40", "value_to": "120"},
                        ],
                    }
                }
            }
        )
        self.assertEqual(
            [row["aa_amount"] for row in _apply_setup_filters(rows, or_rule)],
            ["20", "150"],
        )
        single = _normalize_setup_filters(
            {"number": {"aa_amount": {"conditions": [{"op": "gte", "value": "100"}]}}}
        )
        self.assertEqual(single["number"]["aa_amount"], {"op": "gte", "value": "100"})

    def test_text_match_rules(self):
        from report_gen.interactive import (
            _apply_setup_filters,
            _normalize_setup_filters,
        )

        rows = [
            {"project_name": "Sadar Hospital Patna"},
            {"project_name": "PHC Gaya"},
            {"project_name": ""},
        ]
        contains = _normalize_setup_filters(
            {"text_match": {"project_name": {"op": "contains", "value": "hospital"}}}
        )
        self.assertEqual(len(_apply_setup_filters(rows, contains)), 1)
        starts = _normalize_setup_filters(
            {"text_match": {"project_name": {"op": "starts_with", "value": "phc"}}}
        )
        self.assertEqual(
            _apply_setup_filters(rows, starts)[0]["project_name"], "PHC Gaya"
        )
        not_blank = _normalize_setup_filters(
            {"text_match": {"project_name": {"op": "not_blank"}}}
        )
        self.assertEqual(len(_apply_setup_filters(rows, not_blank)), 2)

    def test_keyword_search_phrases_and_exclusions(self):
        from report_gen.interactive import _keyword_terms

        include, exclude = _keyword_terms('hospital "sadar block" -closed')
        self.assertEqual(include, ["hospital", "sadar block"])
        self.assertEqual(exclude, ["closed"])

    def test_empty_text_filter_is_ignored(self):
        from report_gen.interactive import (
            _apply_setup_filters,
            _normalize_setup_filters,
        )

        rows = [
            {"district": "Araria", "land_issue_details": ""},
            {"district": "Patna", "land_issue_details": ""},
        ]
        filters = _normalize_setup_filters(
            {
                "text": {
                    "district": ["Araria"],
                    "land_issue_details": [],
                }
            }
        )
        self.assertEqual(filters["text"], {"district": ["Araria"]})
        matched = _apply_setup_filters(rows, filters)
        self.assertEqual([row["district"] for row in matched], ["Araria"])

    def test_date_filter_uses_date_inside_mixed_text(self):
        from report_gen.interactive import _apply_setup_filters

        rows = [
            {"completion_date": "17-12-2026 (as per agreement)"},
            {"completion_date": "Not started"},
            {"completion_date": "05.12.2024"},
        ]
        matched = _apply_setup_filters(
            rows,
            {"date": {"completion_date": {"op": "gte", "value": "2025-01-01"}}},
        )
        self.assertEqual(
            [row["completion_date"] for row in matched],
            ["17-12-2026 (as per agreement)"],
        )


class ImportTemplateTests(TestCase):
    def test_sample_workbook_parses_form_fields_and_skips_notes(self):
        from report_gen.parser import (build_import_template_bytes,
                                       parse_district_wise)
        from report_gen.models import (
            AdministrativeApproval,
            ProjectAgreement,
            ProjectIssue,
        )

        with TemporaryDirectory() as folder:
            path = Path(folder) / "revised-import.xlsx"
            path.write_bytes(build_import_template_bytes())
            parsed = parse_district_wise(path)
            batch = create_import_batch(
                path=path,
                as_on_date=date(2026, 9, 7),
                user=None,
                parsed_rows=parsed,
            )
            result = apply_import_batch(batch)

        self.assertEqual(len(parsed), 1)
        row = parsed[0]
        self.assertEqual(row.project_name, "Sample APHC (replace this row)")
        self.assertEqual(row.ward_raw, "12")
        self.assertEqual(row.duration_months_raw, "18")
        self.assertEqual(len(row.monthly_fund_requirements), 7)
        self.assertEqual(result["created"], 1)
        project = Project.objects.get()
        self.assertEqual(project.ward_no, "12")
        self.assertEqual(project.aa_amount_rupees, Decimal("12500000"))
        self.assertEqual(project.duration_tentative_raw, "18")
        contract = project.contracts.get()
        self.assertEqual(contract.agreement_amount_rupees, Decimal("13500000"))
        self.assertEqual(str(contract.agreement_date_raw), "15/09/2025")
        self.assertEqual(contract.start_date, date(2025, 10, 1))
        self.assertEqual(
            AdministrativeApproval.objects.get(project=project).amount,
            Decimal("12500000"),
        )
        self.assertEqual(
            ProjectAgreement.objects.get(project=project).agreement_amount,
            Decimal("13500000"),
        )
        self.assertEqual(ProjectIssue.objects.get(project=project).issue_details, "Sample land issue")
        report = FinancialReport.objects.get(project=project)
        self.assertEqual(str(report.bill_submitted_date), "2026-09-01")
        self.assertEqual(report.bill_amount_hq_rupees, Decimal("4500000.00"))
        forecast = FinancialForecast.objects.get(
            project=project, fund_required_month=date(2026, 9, 1)
        )
        self.assertEqual(str(forecast.fund_required_month), "2026-09-01")
        self.assertEqual(str(forecast.expenditure_as_of_month), "2026-09-01")
        self.assertEqual(forecast.fund_requirement_rupees, Decimal("5000000.00"))
        self.assertEqual(forecast.expenditure_rupees, Decimal("9000000.00"))
        self.assertEqual(
            FinancialForecast.objects.filter(project=project).count(),
            7,
        )

    def test_repeated_identity_rows_create_separate_projects(self):
        wb = Workbook()
        ws = wb.active
        ws.title = "West Champaran"
        ws.append(
            [
                "District Name",
                "Block",
                "Location",
                "Name of Project",
                "Source of Fund",
                "Bill Amount Submitted in (HQ)",
                "Date of Bill Submitted",
            ]
        )
        base = ["West Champaran", "Bagaha", "Bagha", "CHC", "XVFC"]
        ws.append([*base, 0.1, date(2026, 9, 1)])
        ws.append([*base, 0.2, date(2026, 9, 2)])

        with TemporaryDirectory() as folder:
            path = Path(folder) / "repeated-project.xlsx"
            wb.save(path)
            parsed = parse_district_wise(path)
            batch = create_import_batch(
                path=path,
                as_on_date=date(2026, 9, 7),
                user=None,
                parsed_rows=parsed,
            )
            result = apply_import_batch(batch)

        from report_gen.models import ProjectBill

        self.assertEqual(result["created"], 2)
        self.assertEqual(Project.objects.count(), 2)
        self.assertEqual(ProjectBill.objects.count(), 2)
        self.assertEqual(FinancialReport.objects.count(), 2)
        seqs = sorted(
            Project.objects.values_list("natural_key_collision_seq", flat=True)
        )
        self.assertEqual(seqs, [0, 1])
        bills = sorted(
            ProjectBill.objects.values_list("amount_submitted_hq", flat=True)
        )
        self.assertEqual(bills, [Decimal("1000000.00"), Decimal("2000000.00")])


class InteractivePresetTests(TestCase):
    def setUp(self):
        from authentication.models import User

        self.user = User.objects.create_user(
            username="saver",
            email="saver@example.com",
            password="pass12345",
        )
        self.client.force_login(self.user)

    def test_preset_config_requires_title_and_columns(self):
        from report_gen.interactive import preset_config_from_payload

        with self.assertRaises(ValueError):
            preset_config_from_payload({"columns": ["district"]})
        with self.assertRaises(ValueError):
            preset_config_from_payload({"title": "North", "columns": []})

    def test_interactive_preview_keeps_requested_column_order(self):
        from report_gen.interactive import _resolve_columns, build_interactive_preview

        requested = ["project_name", "fund", "district", "aa_amount"]
        resolved = [col["key"] for col in _resolve_columns(requested)]
        self.assertEqual(resolved, requested)

        preview = build_interactive_preview(
            "",
            requested,
            None,
            {"text": {}, "number": {}, "date": {}},
            None,
        )
        self.assertEqual(
            [col["key"] for col in preview["columns"]],
            ["sl_no", *requested],
        )

    def test_create_list_update_and_delete_saved_report(self):
        create = self.client.post(
            "/api/app/report-gen/interactive/presets/",
            data={
                "title": " North health ",
                "description": "District sheets for health projects",
                "sheet_by": "district",
                "columns": ["district", "project_name", "aa_amount"],
                "setup_filters": {
                    "text": {"district": ["Patna", "Nalanda"]},
                    "number": {"aa_amount": {"op": "gte", "value": "1"}},
                    "date": {},
                },
            },
            content_type="application/json",
        )
        self.assertEqual(create.status_code, 201)
        item = create.json()["item"]
        self.assertEqual(item["title"], "North health")
        self.assertEqual(item["sheet_by"], "district")
        self.assertEqual(item["column_count"], 3)
        self.assertEqual(item["filter_count"], 2)
        self.assertEqual(
            item["setup_filters"]["text"]["district"], ["Patna", "Nalanda"]
        )
        self.assertEqual(
            [col["key"] for col in item["column_items"]],
            ["district", "project_name", "aa_amount"],
        )
        self.assertTrue(
            any(col["label"] == "District Name" for col in item["column_items"])
        )
        filter_keys = {row["key"] for row in item["filter_items"]}
        self.assertEqual(filter_keys, {"district", "aa_amount"})
        district_filter = next(
            row for row in item["filter_items"] if row["key"] == "district"
        )
        self.assertEqual(district_filter["values"], ["Patna", "Nalanda"])
        amount_filter = next(
            row for row in item["filter_items"] if row["key"] == "aa_amount"
        )
        self.assertEqual(amount_filter["op"], "gte")
        self.assertIn("1", amount_filter["summary"])

        listed = self.client.get("/api/app/report-gen/interactive/presets/")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()["items"]), 1)

        updated = self.client.post(
            f"/api/app/report-gen/interactive/presets/{item['id']}/",
            data={
                "title": "North health v2",
                "description": "Updated",
                "sheet_by": "block",
                "columns": ["district", "block", "project_name"],
                "setup_filters": {"text": {"district": ["Patna"]}},
            },
            content_type="application/json",
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["item"]["title"], "North health v2")
        self.assertEqual(updated.json()["item"]["sheet_by"], "block")
        self.assertEqual(updated.json()["item"]["filter_count"], 1)

        deleted = self.client.post(
            f"/api/app/report-gen/interactive/presets/{item['id']}/delete/",
            data={},
            content_type="application/json",
        )
        self.assertEqual(deleted.status_code, 200)
        empty = self.client.get("/api/app/report-gen/interactive/presets/")
        self.assertEqual(empty.json()["items"], [])


class AbstractSummaryTests(TestCase):
    def setUp(self):
        from report_gen.models import ProjectStatus

        self.patna = District.objects.create(name_en="Patna")
        self.araria = District.objects.create(name_en="Araria")
        self.scheme = Scheme.objects.create(
            code="NHM", name_en="National Health Mission"
        )
        self.hwc = FacilityType.objects.create(
            code="HWC", name_en="Health & Wellness Centre"
        )
        self.gmch = FacilityType.objects.create(
            code="GMCH_GOI", name_en="GMCH (GoI)", major_project_class="GMCH_GOI"
        )
        Project.objects.create(
            natural_key="abs-1",
            project_name="GMCH Patna",
            district=self.patna,
            scheme=self.scheme,
            facility_type=self.gmch,
            major_project_class="GMCH_GOI",
            project_group_name="GMCH (GoI)",
            aa_amount_rupees=Decimal("200000000"),
            status=ProjectStatus.COMPLETED,
        )
        Project.objects.create(
            natural_key="abs-2",
            project_name="HWC Araria A",
            district=self.araria,
            scheme=self.scheme,
            facility_type=self.hwc,
            project_group_name="HWC",
            aa_amount_rupees=Decimal("4000000"),
            status=ProjectStatus.IN_PROGRESS,
        )
        Project.objects.create(
            natural_key="abs-3",
            project_name="HWC Araria B",
            district=self.araria,
            scheme=self.scheme,
            facility_type=self.hwc,
            project_group_name="HWC",
            aa_amount_rupees=Decimal("6000000"),
            status=ProjectStatus.LAND_ISSUE,
        )
        Project.objects.create(
            natural_key="abs-4",
            project_name="Combined child",
            district=self.patna,
            scheme=self.scheme,
            facility_type=self.hwc,
            project_group_name="HWC",
            aa_amount_rupees=Decimal("10000000"),
            status=ProjectStatus.NOT_STARTED,
            count_in_rollups=False,
        )
        fill_lifecycle_subset_tables()

    def test_buckets_and_costs_are_computed_at_runtime(self):
        from report_gen.abstract import bucket_key, build_abstract_preview

        self.assertEqual(bucket_key("COMPLETED"), "complete")
        self.assertEqual(bucket_key("HANDED_OVER"), "complete")
        self.assertEqual(bucket_key("TO_BE_DROPPED"), "dropped")
        self.assertEqual(bucket_key("ON_HOLD"), "other")
        self.assertEqual(bucket_key(""), "other")

        pack = build_abstract_preview(date(2026, 9, 7))
        project_rows = [
            row
            for row in pack["rows"]
            if row["sheet_code"] == "PROJECTS" and not row["is_total"]
        ]
        by_name = {row["name"]: row for row in project_rows}
        gmch = by_name["GMCH (GoI)"]
        hwc = by_name["HWC"]
        self.assertEqual(gmch["approved"], 1)
        self.assertEqual(gmch["complete"], 1)
        self.assertEqual(gmch["total_cost"], 20)
        self.assertEqual(gmch["unit_cost"], 20)
        self.assertEqual(hwc["approved"], 2)
        self.assertEqual(hwc["progress"], 1)
        self.assertEqual(hwc["land_issue"], 1)
        self.assertEqual(hwc["total_cost"], 1)
        self.assertEqual(hwc["unit_cost"], 0.5)
        total = next(
            row
            for row in pack["rows"]
            if row["sheet_code"] == "PROJECTS" and row["is_total"]
        )
        self.assertEqual(total["approved"], 3)
        self.assertEqual(
            total["complete"]
            + total["progress"]
            + total["tender"]
            + total["land_issue"]
            + total["not_started"]
            + total["dropped"]
            + total["loa"]
            + total["other"],
            total["approved"],
        )
        self.assertNotIn(
            "Combined child",
            {row["name"] for row in project_rows},
        )

    def test_status_comes_from_project_master(self):
        from report_gen.abstract import build_abstract_preview
        from report_gen.models import ProjectStatus

        project = Project.objects.get(natural_key="abs-2")
        project.status = ProjectStatus.COMPLETED
        project.save(update_fields=["status"])
        pack = build_abstract_preview(date(2026, 9, 7))
        hwc = next(
            row
            for row in pack["rows"]
            if row["sheet_code"] == "PROJECTS" and row["name"] == "HWC"
        )
        self.assertEqual(hwc["complete"], 1)
        self.assertEqual(hwc["progress"], 0)

    def test_rollups_flag_is_read_from_project_master(self):
        from report_gen.abstract import build_abstract_preview

        project = Project.objects.get(natural_key="abs-2")
        self.assertTrue(project.count_in_rollups)
        project.count_in_rollups = False
        project.save(update_fields=["count_in_rollups"])
        pack = build_abstract_preview(date(2026, 9, 7))
        hwc = next(
            row
            for row in pack["rows"]
            if row["sheet_code"] == "PROJECTS" and row["name"] == "HWC"
        )
        self.assertEqual(hwc["approved"], 1)
        self.assertEqual(hwc["progress"], 0)
        self.assertEqual(hwc["land_issue"], 1)

    def test_excel_has_legend_and_summary_sheets(self):
        from openpyxl import load_workbook

        from report_gen.abstract import generate_abstract

        run = generate_abstract(date(2026, 9, 7))
        self.assertEqual(run.code, "ABS")
        self.assertGreater(run.row_count, 0)
        wb = load_workbook(run.output_file.path)
        names = wb.sheetnames
        self.assertIn("Column Description", names)
        self.assertIn("Project Summary", names)
        self.assertIn("Scheme Summary", names)
        self.assertIn("District Summary", names)
        self.assertIn("Araria", names)
        self.assertEqual(wb["Column Description"]["A2"].value, "Column Name")
        self.assertTrue(
            wb["Project Summary"]["A1"].value.startswith(
                "Summary of Different Projects"
            )
        )
        self.assertEqual(wb["Project Summary"]["F2"].value, "Nos of Project")
        wb.close()

    def test_sheet_workbook_exports_one_report(self):
        from report_gen.abstract import (build_abstract_preview,
                                         build_abstract_workbook)

        pack = build_abstract_preview(date(2026, 9, 7))
        wb = build_abstract_workbook(pack, date(2026, 9, 7), "PROJECTS")
        self.assertEqual(wb.sheetnames, ["Project Summary"])
        self.assertTrue(
            wb["Project Summary"]["A1"].value.startswith(
                "Summary of Different Projects"
            )
        )
        district = build_abstract_workbook(pack, date(2026, 9, 7), "DISTRICTS")
        self.assertEqual(district.sheetnames, ["District Summary"])
        with self.assertRaises(ValueError):
            build_abstract_workbook(pack, date(2026, 9, 7), "MISSING")

    def test_name_filter_keeps_selected_rows_and_drops_total(self):
        from report_gen.abstract import (_filter_abstract_pack,
                                         build_abstract_preview)

        pack = build_abstract_preview(date(2026, 9, 7))
        filtered = _filter_abstract_pack(pack, {"name": "HWC||GMCH (GoI)"})
        project_rows = [
            row for row in filtered["rows"] if row["sheet_code"] == "PROJECTS"
        ]
        self.assertEqual({row["name"] for row in project_rows}, {"HWC", "GMCH (GoI)"})
        self.assertFalse(any(row.get("is_total") for row in filtered["rows"]))
        untouched = _filter_abstract_pack(pack, {})
        self.assertEqual(untouched["rows"], pack["rows"])

    def test_nested_type_scheme_and_scheme_type_sheets(self):
        from report_gen.abstract import _apply_include_leaf, build_abstract_preview
        from report_gen.models import ProjectStatus

        # Second scheme under HWC so Facility Type > Scheme gets a multi-leaf subtotal.
        state = Scheme.objects.create(code="STATE", name_en="State Fund")
        Project.objects.create(
            natural_key="abs-5",
            project_name="HWC State",
            district=self.araria,
            scheme=state,
            facility_type=self.hwc,
            project_group_name="HWC",
            aa_amount_rupees=Decimal("5000000"),
            status=ProjectStatus.IN_PROGRESS,
        )
        fill_lifecycle_subset_tables()

        pack = build_abstract_preview(date(2026, 9, 7))
        codes = {item["code"] for item in pack["sheets"]}
        self.assertIn("TYPE_SCHEME", codes)
        self.assertIn("SCHEME_TYPE", codes)
        nested_keys = {col["key"] for col in pack["nested_columns"]}
        self.assertEqual({"project", "scheme"} - nested_keys, set())

        type_scheme = [
            row for row in pack["rows"] if row["sheet_code"] == "TYPE_SCHEME"
        ]
        leaves = [row for row in type_scheme if row.get("is_leaf")]
        subtotals = [row for row in type_scheme if row.get("is_subtotal")]
        total = next(row for row in type_scheme if row.get("is_total"))
        self.assertEqual(len(leaves), 3)
        by_pair = {(row["project"], row["scheme"]): row for row in leaves}
        self.assertEqual(by_pair[("HWC", "NHM")]["approved"], 2)
        self.assertEqual(by_pair[("HWC", "State Fund")]["approved"], 1)
        self.assertEqual(by_pair[("GMCH (GoI)", "NHM")]["approved"], 1)
        # Subtotal only for HWC (2 leaf rows); GMCH has a single leaf so no subtotal.
        self.assertEqual([row["project"] for row in subtotals], ["HWC"])
        hwc_sub = subtotals[0]
        self.assertIn("NHM", hwc_sub["scheme"])
        self.assertIn("State Fund", hwc_sub["scheme"])
        self.assertEqual(hwc_sub["approved"], 3)
        self.assertEqual(
            sum(row["approved"] for row in leaves),
            total["approved"],
        )
        self.assertEqual(total["project"], "Total")

        scheme_type = [
            row for row in pack["rows"] if row["sheet_code"] == "SCHEME_TYPE"
        ]
        scheme_leaves = [row for row in scheme_type if row.get("is_leaf")]
        scheme_subs = [row for row in scheme_type if row.get("is_subtotal")]
        scheme_total = next(row for row in scheme_type if row.get("is_total"))
        self.assertEqual(len(scheme_leaves), 3)
        # NHM has HWC + GMCH leaves → subtotal; State Fund is a lone leaf.
        self.assertEqual([row["scheme"] for row in scheme_subs], ["NHM"])
        self.assertEqual(scheme_total["scheme"], "Total")
        self.assertEqual(scheme_total["approved"], 4)

        without_leaf = _apply_include_leaf(pack, include_leaf=False)
        for code in ("TYPE_SCHEME", "SCHEME_TYPE"):
            rows = [
                row for row in without_leaf["rows"] if row["sheet_code"] == code
            ]
            self.assertFalse(any(row.get("is_subtotal") for row in rows))
            leaf_count = sum(
                bool(row.get("is_leaf"))
                for row in pack["rows"]
                if row["sheet_code"] == code
            )
            self.assertEqual(
                sum(bool(row.get("is_leaf")) for row in rows),
                leaf_count,
            )
            self.assertTrue(any(row.get("is_total") for row in rows))

    def test_nested_sheet_excel_export(self):
        from report_gen.abstract import (build_abstract_preview,
                                         build_abstract_workbook)

        pack = build_abstract_preview(date(2026, 9, 7))
        wb = build_abstract_workbook(pack, date(2026, 9, 7), "TYPE_SCHEME")
        self.assertEqual(wb.sheetnames[0], "Facility Type Scheme")
        self.assertIn("HWC", wb.sheetnames)
        self.assertIn("GMCH (GoI)", wb.sheetnames)
        ws = wb["Facility Type Scheme"]
        self.assertEqual(ws["B2"].value, "Project")
        self.assertEqual(ws["C2"].value, "Scheme / Source of Fund")
        scheme_wb = build_abstract_workbook(pack, date(2026, 9, 7), "SCHEME_TYPE")
        self.assertEqual(scheme_wb.sheetnames[0], "Scheme Facility Type")
        self.assertIn("NHM", scheme_wb.sheetnames)


class GeoHeaderMappingTests(SimpleTestCase):
    def test_new_place_headers_map_uniquely(self):
        from report_gen.parser import propose_header_mapping

        headers = [
            "District Name",
            "Vidhan Sabha",
            "Sub Division",
            "Block",
            "Panchayat",
            "Location",
            "GPS Location",
            "Latitude",
            "Longitude",
            "Name of Project",
        ]
        mapping = {
            item["header"]: item["suggested_key"]
            for item in propose_header_mapping(headers)
        }
        self.assertEqual(mapping["Sub Division"], "subdivision")
        self.assertEqual(mapping["Panchayat"], "panchayat")
        self.assertEqual(mapping["Location"], "location")
        self.assertEqual(mapping["GPS Location"], "gps_location")
        self.assertEqual(mapping["Latitude"], "latitude")
        self.assertEqual(mapping["Longitude"], "longitude")
        self.assertTrue(
            all(not item["needs_user"] for item in propose_header_mapping(headers))
        )


class ColumnMappingTests(TestCase):
    def _workbook(self, headers, values):
        wb = Workbook()
        ws = wb.active
        ws.title = "Patna"
        ws.append(headers)
        ws.append(values)
        tmp = NamedTemporaryFile(suffix=".xlsx", delete=False)
        wb.save(tmp.name)
        tmp.close()
        return Path(tmp.name)

    def test_template_headers_are_not_ambiguous(self):
        from report_gen.parser import (build_import_template_bytes,
                                       inspect_workbook_mapping)

        with NamedTemporaryFile(suffix=".xlsx") as tmp:
            Path(tmp.name).write_bytes(build_import_template_bytes())
            mapping = inspect_workbook_mapping(tmp.name)
        self.assertFalse(mapping["needs_mapping"])
        mapped = mapping["suggested_map"]
        self.assertEqual(mapped.get("A.A. Amount Comments"), "aa_amount_comments")
        self.assertEqual(mapped.get("Revised A.A. Comments"), "revised_aa_comments")
        self.assertEqual(mapped.get("Agency Notes"), "agency_notes")
        self.assertEqual(
            mapped.get("Agreement Amount Comments"), "agreement_amount_comments"
        )
        self.assertEqual(mapped.get("Sub Division"), "subdivision")
        self.assertEqual(mapped.get("Panchayat"), "panchayat")
        self.assertEqual(mapped.get("GPS Location"), "gps_location")
        self.assertEqual(mapped.get("Latitude"), "latitude")
        self.assertEqual(mapped.get("Longitude"), "longitude")

    def test_aaamount_comments_header_maps_uniquely(self):
        from report_gen.parser import (inspect_workbook_mapping,
                                       parse_district_wise)

        path = self._workbook(
            [
                "District Name",
                "Name of Project",
                "A. A Amount (Cr)",
                "aaamount_comments",
            ],
            ["Patna", "Sample APHC", "1.25", "Land not available"],
        )
        try:
            mapping = inspect_workbook_mapping(path)
            parsed = parse_district_wise(path)
        finally:
            path.unlink(missing_ok=True)
        self.assertFalse(mapping["needs_mapping"])
        self.assertEqual(parsed[0].aa_amount_comments, "Land not available")
        self.assertEqual(
            mapping["suggested_map"].get("aaamount_comments"), "aa_amount_comments"
        )

    def test_bare_comments_header_needs_mapping(self):
        from report_gen.parser import inspect_workbook_mapping

        path = self._workbook(
            [
                "District Name",
                "Name of Project",
                "A. A Amount (Cr)",
                "Comments",
            ],
            ["Patna", "Sample APHC", "1.25", "Under process"],
        )
        try:
            mapping = inspect_workbook_mapping(path)
        finally:
            path.unlink(missing_ok=True)
        self.assertTrue(mapping["needs_mapping"])
        comments = next(
            item for item in mapping["columns"] if item["header"] == "Comments"
        )
        self.assertTrue(comments["needs_user"])
        self.assertIn("aa_amount_comments", comments["candidates"])
        self.assertIn("revised_aa_comments", comments["candidates"])

    def test_remap_sends_comments_to_aa_amount_comments(self):
        path = self._workbook(
            [
                "District Name",
                "Name of Project",
                "A. A Amount (Cr)",
                "Comments",
            ],
            ["Patna", "Sample APHC", "44.5", "Sanction note"],
        )
        try:
            parsed = parse_district_wise(path)
            batch = create_import_batch(
                path=path,
                as_on_date=date(2026, 9, 7),
                user=None,
                parsed_rows=parsed,
            )
            remap_import_batch(
                batch,
                {"Comments": "aa_amount_comments", "A. A Amount (Cr)": "aa_amount"},
            )
            result = apply_import_batch(batch)
        finally:
            path.unlink(missing_ok=True)
        self.assertEqual(result["created"], 1)
        project = Project.objects.get()
        self.assertEqual(project.aa_amount_comments, "Sanction note")
        self.assertEqual(project.aa_amount_raw, "44.5")

    def test_finance_headers_map_uniquely(self):
        from report_gen.parser import inspect_workbook_mapping

        path = self._workbook(
            [
                "District Name",
                "Name of Project",
                "Bill Amount Submitted in (HQ)",
                "Date of Bill Submitted",
                "Bill date",
                "Up to Date Fund required in current month (In Cr)",
            ],
            [
                "Patna",
                "Sample APHC",
                "0.45",
                "2026-09-01",
                "2026-08-20",
                "1.1",
            ],
        )
        try:
            mapping = inspect_workbook_mapping(path)
            parsed = parse_district_wise(path)
        finally:
            path.unlink(missing_ok=True)
        self.assertFalse(mapping["needs_mapping"])
        mapped = mapping["suggested_map"]
        self.assertEqual(mapped.get("Bill Amount Submitted in (HQ)"), "bill_amount_hq")
        self.assertEqual(mapped.get("Date of Bill Submitted"), "bill_submitted_date")
        self.assertEqual(mapped.get("Bill date"), "bill_date")
        self.assertEqual(
            mapped.get("Up to Date Fund required in current month (In Cr)"),
            "fund_requirement",
        )
        self.assertEqual(parsed[0].bill_amount_hq_value, Decimal("0.45"))
        self.assertEqual(parsed[0].fund_requirement_value, Decimal("1.1"))

    def test_forecast_headers_map_uniquely(self):
        from report_gen.parser import inspect_workbook_mapping

        path = self._workbook(
            [
                "District Name",
                "Name of Project",
                "Financial expenditure incurred (in Cr.)",
                "Expenditure as of month",
                "Up to Date Fund required in current month (In Cr)",
                "Fund required month",
                "Forecast remarks",
            ],
            [
                "Patna",
                "Sample APHC",
                "0.9",
                "2026-09",
                "1.1",
                "2026-09",
                "Need funds",
            ],
        )
        try:
            mapping = inspect_workbook_mapping(path)
            parsed = parse_district_wise(path)
        finally:
            path.unlink(missing_ok=True)
        self.assertFalse(mapping["needs_mapping"])
        mapped = mapping["suggested_map"]
        self.assertEqual(
            mapped.get("Financial expenditure incurred (in Cr.)"), "expenditure"
        )
        self.assertEqual(
            mapped.get("Expenditure as of month"), "expenditure_as_of_month"
        )
        self.assertEqual(
            mapped.get("Up to Date Fund required in current month (In Cr)"),
            "fund_requirement",
        )
        self.assertEqual(mapped.get("Fund required month"), "fund_required_month")
        self.assertEqual(mapped.get("Forecast remarks"), "forecast_remarks")
        self.assertEqual(parsed[0].expenditure_value, Decimal("0.9"))
        self.assertEqual(parsed[0].forecast_remarks, "Need funds")
        groups = {item["key"]: item["group"] for item in mapping["fields"]}
        self.assertEqual(groups["expenditure"], "financial_projection")
        self.assertEqual(groups["fund_requirement"], "financial_projection")
        self.assertEqual(groups["bill_amount_hq"], "project_bill")
        self.assertEqual(groups["current_status"], "physical_progress")
        self.assertEqual(groups["aa_amount"], "administrative_approval")
        self.assertEqual(groups["agreement_amount"], "project_agreement")
        self.assertEqual(groups["project_name"], "project_master")
        self.assertEqual(groups["nit_publish_date"], "tender_detail")
        self.assertEqual(groups["financial_pct"], "financial_progress")
        self.assertEqual(groups["land_issue_details"], "project_issue")
        labels = {item["key"]: item["group_label"] for item in mapping["fields"]}
        self.assertEqual(labels["bill_amount_hq"], "Project bill")
        self.assertEqual(labels["expenditure"], "Financial projection")

    def test_finance_fields_write_report_and_forecast(self):
        path = self._workbook(
            [
                "District Name",
                "Name of Project",
                "Bill Amount Submitted in (HQ)",
                "Date of Bill Submitted",
                "Bill date",
                "Bill reimbursed date",
                "Bill remarks",
                "Financial expenditure incurred (in Cr.)",
                "Expenditure as of month",
                "Up to Date Fund required in current month (In Cr)",
                "Fund required month",
                "Forecast remarks",
            ],
            [
                "Patna",
                "Sample APHC",
                "0.45",
                "2026-09-01",
                "2026-08-20",
                "2026-09-15",
                "At HQ",
                "0.9",
                "2026-09-01",
                "1.1",
                "2026-09-01",
                "Need funds",
            ],
        )
        try:
            parsed = parse_district_wise(path)
            batch = create_import_batch(
                path=path,
                as_on_date=date(2026, 9, 7),
                user=None,
                parsed_rows=parsed,
            )
            result = apply_import_batch(batch)
        finally:
            path.unlink(missing_ok=True)
        self.assertEqual(result["created"], 1)
        project = Project.objects.get()
        report = FinancialReport.objects.get(project=project)
        self.assertEqual(str(report.bill_submitted_date), "2026-09-01")
        self.assertEqual(str(report.bill_date), "2026-08-20")
        self.assertEqual(str(report.bill_reimbursed_date), "2026-09-15")
        self.assertEqual(report.bill_amount_hq_rupees, Decimal("4500000.00"))
        self.assertEqual(report.remarks, "At HQ")
        forecast = FinancialForecast.objects.get(project=project)
        self.assertEqual(str(forecast.fund_required_month), "2026-09-01")
        self.assertEqual(str(forecast.expenditure_as_of_month), "2026-09-01")
        self.assertEqual(forecast.fund_requirement_rupees, Decimal("11000000.00"))
        self.assertEqual(forecast.expenditure_rupees, Decimal("9000000.00"))
        self.assertEqual(forecast.remarks, "Need funds")


class AgencyProfileTests(TestCase):
    def setUp(self):
        seed_reference_data()
        self.india = Country.objects.get(code="IN")

    def test_new_agency_defaults_country_to_india(self):
        agency = Agency.objects.create(name="Default Country Agency")
        self.assertEqual(agency.country_id, self.india.id)

    def test_active_status_copies_registration_window(self):
        agency = Agency.objects.create(
            name="Active Window Agency",
            registration_valid_from=date(2024, 1, 1),
            registration_valid_to=date(2026, 12, 31),
        )
        self.assertEqual(agency.current_status, AgencyStatus.ACTIVE)
        self.assertEqual(agency.status_effected_from, date(2024, 1, 1))
        self.assertEqual(agency.status_effected_to, date(2026, 12, 31))

    def test_blacklisted_window_is_left_to_the_user(self):
        agency = Agency(
            name="Blacklisted Agency",
            registration_valid_from=date(2020, 1, 1),
            registration_valid_to=date(2030, 1, 1),
        )
        apply_agency_profile(
            agency,
            {
                "name": "Blacklisted Agency",
                "current_status": "Blacklisted",
                "status_effected_from": "2025-04-01",
                "status_effected_to": "2027-03-31",
                "remarks": "Failed to mobilise",
            },
        )
        agency.refresh_from_db()
        self.assertEqual(agency.current_status, AgencyStatus.BLACKLISTED)
        self.assertEqual(agency.status_effected_from, date(2025, 4, 1))
        self.assertEqual(agency.status_effected_to, date(2027, 3, 31))
        event = AgencyStatusEvent.objects.get(agency=agency)
        self.assertEqual(event.to_status, AgencyStatus.BLACKLISTED)
        self.assertEqual(event.remarks, "Failed to mobilise")

    def test_lifting_blacklist_records_optional_order_fields(self):
        agency = Agency.objects.create(name="Restored Agency")
        apply_agency_profile(
            agency,
            {"name": agency.name, "current_status": "BLACKLISTED"},
        )
        apply_agency_profile(
            agency,
            {
                "name": agency.name,
                "current_status": "Active",
                "registration_valid_from": "2026-01-01",
                "registration_valid_to": "2028-01-01",
                "order_no": "HQ/BL/12",
                "order_date": "2026-06-01",
                "remarks": "Restored after hearing",
            },
        )
        agency.refresh_from_db()
        self.assertEqual(agency.current_status, AgencyStatus.ACTIVE)
        self.assertEqual(agency.status_effected_from, date(2026, 1, 1))
        lift = AgencyStatusEvent.objects.get(
            agency=agency, to_status=AgencyStatus.ACTIVE
        )
        self.assertEqual(lift.from_status, AgencyStatus.BLACKLISTED)
        self.assertEqual(lift.order_no, "HQ/BL/12")
        self.assertEqual(lift.order_date, date(2026, 6, 1))
        self.assertEqual(lift.remarks, "Restored after hearing")
        self.assertEqual(
            AgencyStatusEvent.objects.filter(
                agency=agency, to_status=AgencyStatus.BLACKLISTED
            ).count(),
            1,
        )

    def test_india_is_not_unused(self):
        extra = Country.objects.create(code="ZZ", name="Unused Land")
        unused = _unused_master_qs("countries")
        self.assertIn(extra.id, set(unused.values_list("id", flat=True)))
        self.assertNotIn(self.india.id, set(unused.values_list("id", flat=True)))

    def test_seeded_countries_except_india_are_inactive(self):
        self.assertTrue(self.india.is_active)
        inactive = Country.objects.exclude(code="IN")
        self.assertTrue(inactive.exists())
        self.assertFalse(inactive.filter(is_active=True).exists())

    def test_email_and_unique_registration_are_enforced(self):
        apply_agency_profile(
            Agency(name="Mail Agency"),
            {
                "name": "Mail Agency",
                "registration_number": "REG-100",
                "email_id": "Desk@Example.com",
                "state": "Bihar",
            },
        )
        agency = Agency.objects.get(name="Mail Agency")
        self.assertEqual(agency.email_id, "desk@example.com")
        self.assertEqual(agency.state, "Bihar")
        with self.assertRaises(AgencyProfileError):
            apply_agency_profile(
                Agency(name="Copy Agency"),
                {"name": "Copy Agency", "registration_number": "reg-100"},
            )
        with self.assertRaises(AgencyProfileError):
            apply_agency_profile(
                agency,
                {"name": agency.name, "email_id": "not-an-email"},
            )

    def test_status_history_records_each_change(self):
        agency = Agency.objects.create(name="History Agency")
        apply_agency_profile(
            agency,
            {
                "name": agency.name,
                "current_status": "BLACKLISTED",
                "order_no": "BL/1",
                "remarks": "First blacklist",
            },
        )
        apply_agency_profile(
            agency,
            {
                "name": agency.name,
                "current_status": "ACTIVE",
                "order_no": "BL/1-REV",
                "remarks": "Restored",
            },
        )
        events = list(AgencyStatusEvent.objects.filter(agency=agency).order_by("id"))
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0].to_status, AgencyStatus.BLACKLISTED)
        self.assertEqual(events[0].order_no, "BL/1")
        self.assertEqual(events[1].from_status, AgencyStatus.BLACKLISTED)
        self.assertEqual(events[1].to_status, AgencyStatus.ACTIVE)

    def test_company_type_is_saved_from_seeded_list(self):
        proprietorship = AgencyType.objects.get(code="PROPRIETORSHIP")
        apply_agency_profile(
            Agency(name="Typed Agency"),
            {
                "name": "Typed Agency",
                "company_type_id": proprietorship.id,
            },
        )
        agency = Agency.objects.get(name="Typed Agency")
        self.assertEqual(agency.company_type_id, proprietorship.id)
        with self.assertRaises(AgencyProfileError):
            apply_agency_profile(
                agency,
                {"name": agency.name, "company_type_id": 999999},
            )

    def test_inactive_company_type_cannot_be_assigned(self):
        proprietorship = AgencyType.objects.get(code="PROPRIETORSHIP")
        private_limited = AgencyType.objects.get(code="PRIVATE_LIMITED")
        private_limited.is_active = False
        private_limited.save(update_fields=["is_active"])
        with self.assertRaises(AgencyProfileError):
            apply_agency_profile(
                Agency(name="Inactive Type Agency"),
                {
                    "name": "Inactive Type Agency",
                    "company_type_id": private_limited.id,
                },
            )
        apply_agency_profile(
            Agency(name="Kept Type Agency"),
            {
                "name": "Kept Type Agency",
                "company_type_id": proprietorship.id,
            },
        )
        agency = Agency.objects.get(name="Kept Type Agency")
        proprietorship.is_active = False
        proprietorship.save(update_fields=["is_active"])
        apply_agency_profile(
            agency,
            {"name": agency.name, "company_type_id": proprietorship.id},
        )
        agency.refresh_from_db()
        self.assertEqual(agency.company_type_id, proprietorship.id)
        with self.assertRaises(AgencyProfileError):
            apply_agency_profile(
                agency,
                {"name": agency.name, "company_type_id": private_limited.id},
            )


@override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)
class AgencyTypeApiTests(TestCase):
    def setUp(self):
        from authentication.models import User

        seed_reference_data()
        self.su = User.objects.create_user(
            username="type-su",
            email="type-su@example.com",
            password="pass12345",
            role=User.Role.SU,
        )
        self.editor = User.objects.create_user(
            username="type-editor",
            email="type-editor@example.com",
            password="pass12345",
            role=User.Role.EDITOR,
        )

    def test_list_includes_seeded_types(self):
        self.client.force_login(self.editor)
        response = self.client.get("/api/app/report-gen/agency-types/")
        self.assertEqual(response.status_code, 200)
        names = [item["name"] for item in response.json()["items"]]
        self.assertIn("Proprietorship", names)
        self.assertIn("Private Limited Company", names)
        self.assertFalse(response.json()["can_edit"])

    def test_su_can_add_and_rename_type(self):
        self.client.force_login(self.su)
        created = self.client.post(
            "/api/app/report-gen/agency-types/",
            data={"name": "Limited Liability Partnership"},
            content_type="application/json",
        )
        self.assertEqual(created.status_code, 201)
        pk = created.json()["item"]["id"]
        renamed = self.client.post(
            f"/api/app/report-gen/agency-types/{pk}/",
            data={"name": "LLP"},
            content_type="application/json",
        )
        self.assertEqual(renamed.status_code, 200)
        self.assertEqual(renamed.json()["item"]["name"], "LLP")

    def test_su_can_deactivate_type(self):
        self.client.force_login(self.su)
        row = AgencyType.objects.get(code="PROPRIETORSHIP")
        response = self.client.post(
            f"/api/app/report-gen/agency-types/{row.id}/",
            data={"name": row.name, "is_active": False},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["item"]["is_active"])
        row.refresh_from_db()
        self.assertFalse(row.is_active)

    def test_cannot_delete_type_in_use(self):
        self.client.force_login(self.su)
        row = AgencyType.objects.get(code="PROPRIETORSHIP")
        Agency.objects.create(name="In Use Type Agency", company_type=row)
        blocked = self.client.post(f"/api/app/report-gen/agency-types/{row.id}/delete/")
        self.assertEqual(blocked.status_code, 409)
        unused = AgencyType.objects.create(
            name="Joint Venture", code="JOINT_VENTURE", sort_order=9
        )
        removed = self.client.post(
            f"/api/app/report-gen/agency-types/{unused.id}/delete/"
        )
        self.assertEqual(removed.status_code, 200)

    def test_editor_cannot_change_types(self):
        self.client.force_login(self.editor)
        response = self.client.post(
            "/api/app/report-gen/agency-types/",
            data={"name": "Partnership"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)


@override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)
class ConsultantTypeApiTests(TestCase):
    def setUp(self):
        from authentication.models import User

        seed_reference_data()
        self.su = User.objects.create_user(
            username="consultant-type-su",
            email="consultant-type-su@example.com",
            password="pass12345",
            role=User.Role.SU,
        )
        self.editor = User.objects.create_user(
            username="consultant-type-editor",
            email="consultant-type-editor@example.com",
            password="pass12345",
            role=User.Role.EDITOR,
        )

    def test_list_includes_seeded_types(self):
        self.client.force_login(self.editor)
        response = self.client.get("/api/app/report-gen/consultant-types/")
        self.assertEqual(response.status_code, 200)
        names = [item["name"] for item in response.json()["items"]]
        self.assertIn("Design Consultant", names)
        self.assertIn("Supervision Consultant", names)
        self.assertFalse(response.json()["can_edit"])

    def test_su_can_add_rename_and_deactivate_type(self):
        self.client.force_login(self.su)
        created = self.client.post(
            "/api/app/report-gen/consultant-types/",
            data={"name": "Structural Consultant"},
            content_type="application/json",
        )
        self.assertEqual(created.status_code, 201)
        pk = created.json()["item"]["id"]
        renamed = self.client.post(
            f"/api/app/report-gen/consultant-types/{pk}/",
            data={"name": "PMC Consultant", "is_active": False},
            content_type="application/json",
        )
        self.assertEqual(renamed.status_code, 200)
        self.assertEqual(renamed.json()["item"]["name"], "PMC Consultant")
        self.assertFalse(renamed.json()["item"]["is_active"])

    def test_cannot_delete_type_in_use(self):
        self.client.force_login(self.su)
        row = ConsultantType.objects.get(name="Design Consultant")
        ConsultantMaster.objects.create(name="In Use Consultant", consultant_type=row)
        blocked = self.client.post(
            f"/api/app/report-gen/consultant-types/{row.id}/delete/"
        )
        self.assertEqual(blocked.status_code, 409)
        unused = ConsultantType.objects.create(name="Quality Consultant")
        removed = self.client.post(
            f"/api/app/report-gen/consultant-types/{unused.id}/delete/"
        )
        self.assertEqual(removed.status_code, 200)


@override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)
class ConsultantMasterNamesTests(TestCase):
    def setUp(self):
        from authentication.models import User

        seed_reference_data()
        self.admin = User.objects.create_user(
            username="consultant-admin",
            email="consultant-admin@example.com",
            password="pass12345",
            role=User.Role.ADMIN,
        )
        self.client.force_login(self.admin)
        self.design = ConsultantType.objects.get(name="Design Consultant")

    def test_create_update_and_delete_consultant(self):
        created = self.client.post(
            "/api/app/report-gen/names/consultants/",
            {
                "name": "ABC Design",
                "consultant_type_id": self.design.id,
                "city": "Patna",
                "state": "Bihar",
                "is_active": True,
            },
            content_type="application/json",
        )
        self.assertEqual(created.status_code, 201, created.content)
        row = created.json()["item"]
        self.assertEqual(row["name"], "ABC Design")
        self.assertEqual(row["consultant_type"], "Design Consultant")
        self.assertEqual(row["city"], "Patna")
        pk = row["id"]
        listed = self.client.get("/api/app/report-gen/names/consultants/")
        self.assertEqual(listed.status_code, 200)
        self.assertTrue(any(item["id"] == pk for item in listed.json()["items"]))
        updated = self.client.post(
            f"/api/app/report-gen/names/consultants/{pk}/",
            {
                "name": "ABC Design Pvt Ltd",
                "consultant_type_id": self.design.id,
                "city": "Gaya",
            },
            content_type="application/json",
        )
        self.assertEqual(updated.status_code, 200, updated.content)
        self.assertEqual(updated.json()["item"]["city"], "Gaya")
        removed = self.client.post(
            f"/api/app/report-gen/names/consultants/{pk}/delete/"
        )
        self.assertEqual(removed.status_code, 200, removed.content)
        self.assertFalse(ConsultantMaster.objects.filter(pk=pk).exists())

    def test_create_requires_consultant_type(self):
        created = self.client.post(
            "/api/app/report-gen/names/consultants/",
            {"name": "Missing Type Consultant"},
            content_type="application/json",
        )
        self.assertEqual(created.status_code, 400)


class ColumnLayoutHelperTests(SimpleTestCase):
    def test_apply_column_items_pins_sl_no_then_saved_then_new(self):
        from report_gen.column_layouts import apply_column_items

        items = [
            {"key": "district", "label": "District"},
            {"key": "sl_no", "label": "Sl. No."},
            {"key": "project_name", "label": "Name of Project"},
            {"key": "panchayat", "label": "Panchayat"},
        ]
        ordered = apply_column_items(items, ["project_name", "district"])
        # Missing default columns insert after their nearest earlier neighbor.
        self.assertEqual(
            [item["key"] for item in ordered],
            ["sl_no", "project_name", "panchayat", "district"],
        )

    def test_apply_column_items_inserts_new_column_after_default_neighbor(self):
        from report_gen.column_layouts import apply_column_items

        items = [
            {"key": "sl_no", "label": "Sl. No."},
            {"key": "completion_date", "label": "Date of Completion"},
            {"key": "expected_completion", "label": "Expected date of Completion"},
            {"key": "actual_completion_date", "label": "Actual Date of Completion"},
            {"key": "created_date", "label": "Created"},
        ]
        ordered = apply_column_items(
            items,
            ["completion_date", "expected_completion", "created_date"],
        )
        self.assertEqual(
            [item["key"] for item in ordered],
            [
                "sl_no",
                "completion_date",
                "expected_completion",
                "actual_completion_date",
                "created_date",
            ],
        )

    def test_validate_hidden_keys_keeps_at_least_one_visible(self):
        from report_gen.column_layouts import validate_hidden_keys

        # Layouts without a pinned column must keep at least one visible.
        with self.assertRaises(ValueError):
            validate_hidden_keys(
                "ABS",
                ["district", "project_name"],
                ["district", "project_name"],
            )
        # Pinned sl_no always stays visible, so hiding every other column is allowed.
        hidden = validate_hidden_keys(
            "project-master",
            ["sl_no", "district", "project_name"],
            ["sl_no", "district", "project_name"],
        )
        self.assertEqual(hidden, ["district", "project_name"])
        partial = validate_hidden_keys(
            "project-master",
            ["district"],
            ["sl_no", "district", "project_name"],
        )
        self.assertEqual(partial, ["district"])

    def test_validate_column_keys_rejects_unknown_report(self):
        from report_gen.column_layouts import validate_column_keys

        with self.assertRaises(ValueError):
            validate_column_keys("not-a-report", ["district"])

    def test_master_export_columns_match_new_query(self):
        from report_gen.column_layouts import master_register_pairs
        from report_gen.interactive import (FILTER_DATE, FILTER_NUMBER,
                                            FILTER_TEXT, SKIP_DATA_KEYS,
                                            raw_interactive_columns)
        from report_gen.parser import IMPORT_TEMPLATE_COLUMNS
        from report_gen.views import (MASTER_EXPORT_COLUMNS,
                                      PROJECT_EXPORT_COLUMNS)

        keys = [key for key, _label in MASTER_EXPORT_COLUMNS]
        excel_keys = [
            "ward_no" if key == "ward" else key
            for key, _label in IMPORT_TEMPLATE_COLUMNS
            if key != "sl_no"
        ]
        from report_gen.master_grid import STAGE_COLUMNS

        # Lifecycle-only columns are on the master register but not the Excel import template.
        lifecycle_only = {"actual_completion_date", *(col.key for col in STAGE_COLUMNS)}
        self.assertEqual(
            [key for key in keys if key not in lifecycle_only],
            excel_keys,
        )
        self.assertEqual(keys[keys.index("panchayat") + 1], "ward_no")
        self.assertIn("agency_notes", keys)
        self.assertIn("agreement_amount_comments", keys)
        self.assertIn("revised_amount", keys)
        self.assertIn("previous_physical_pct", keys)
        self.assertIn("land_issue_details", keys)
        self.assertIn("actual_completion_date", keys)
        self.assertEqual(
            keys[keys.index("expected_completion") + 1],
            "actual_completion_date",
        )
        self.assertIn("fund_requirement_2026_12", keys)
        self.assertNotIn("region", keys)
        self.assertIn("facility_type", keys)
        self.assertEqual(keys[keys.index("location") + 1], "facility_type")
        self.assertNotIn("project_letter_date", keys)
        self.assertEqual(keys, [key for key, _label in master_register_pairs()])

        old_keys = {key for key, _label in PROJECT_EXPORT_COLUMNS}
        self.assertIn("agency_notes", old_keys)
        self.assertIn("revised_amount", old_keys)
        project_keys = [key for key, _label in PROJECT_EXPORT_COLUMNS]
        self.assertEqual(project_keys[project_keys.index("panchayat") + 1], "ward_no")

        interactive_keys = [col["key"] for col in raw_interactive_columns()]
        self.assertEqual(
            interactive_keys,
            [key for key in keys if key not in SKIP_DATA_KEYS],
        )

        filter_keys = {
            key for key, _label, _group in FILTER_TEXT + FILTER_NUMBER + FILTER_DATE
        }
        self.assertTrue(filter_keys <= set(interactive_keys))
        self.assertIn("duration_tentative", filter_keys)
        self.assertIn("loa_issued", filter_keys)
        self.assertIn("bill_amount_hq", filter_keys)
        self.assertNotIn("project_letter_date", filter_keys)
        self.assertNotIn("region", filter_keys)


@override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)
class ColumnLayoutApiTests(TestCase):
    def setUp(self):
        from authentication.models import User

        self.admin = User.objects.create_user(
            username="layout-admin",
            email="layout-admin@example.com",
            password="pass12345",
            role=User.Role.ADMIN,
        )
        self.editor = User.objects.create_user(
            username="layout-editor",
            email="layout-editor@example.com",
            password="pass12345",
            role=User.Role.EDITOR,
        )
        self.su = User.objects.create_user(
            username="layout-su",
            email="layout-su@example.com",
            password="pass12345",
            role=User.Role.SU,
        )

    def test_reports_admin_includes_su(self):
        from report_gen.views import _is_reports_admin, _is_reports_su

        self.assertTrue(_is_reports_admin(self.su))
        self.assertTrue(_is_reports_su(self.su))
        self.assertTrue(_is_reports_admin(self.admin))
        self.assertFalse(_is_reports_su(self.admin))
        self.assertFalse(_is_reports_admin(self.editor))

    def test_editor_can_read_layouts(self):
        self.client.force_login(self.editor)
        response = self.client.get("/api/app/report-gen/column-layouts/")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertFalse(payload["can_edit"])
        codes = [item["code"] for item in payload["items"]]
        self.assertNotIn("projects", codes)
        self.assertIn("project-master", codes)
        self.assertIn("interactive", codes)
        self.assertIn("ABS", codes)
        self.assertNotIn("R1", codes)
        self.assertFalse(any(code.startswith("R") and code[1:].isdigit() for code in codes))
        master = next(
            item for item in payload["items"] if item["code"] == "project-master"
        )
        self.assertEqual(master["name"], "Projects")
        self.assertIn("ward_no", master["column_keys"])
        self.assertIn("agency_notes", master["column_keys"])
        self.assertIn("revised_amount", master["column_keys"])
        self.assertIn("previous_physical_pct", master["column_keys"])
        self.assertIn("land_issue_details", master["column_keys"])
        self.assertIn("fund_requirement_2026_09", master["column_keys"])
        self.assertIn("fund_requirement_2026_12", master["column_keys"])
        self.assertNotIn("fund_requirement_2026_06", master["column_keys"])
        self.assertNotIn("project_letter_date", master["column_keys"])
        self.assertIn("facility_type", master["column_keys"])
        self.assertEqual(
            master["column_keys"][master["column_keys"].index("location") + 1],
            "facility_type",
        )
        interactive = next(
            item for item in payload["items"] if item["code"] == "interactive"
        )
        self.assertIn("ward_no", interactive["column_keys"])
        self.assertIn("revised_amount", interactive["column_keys"])
        self.assertNotIn("project_letter_date", interactive["column_keys"])

    def test_admin_saves_only_own_layout(self):
        # Layouts are per login: an Admin may save their own Project View layout, but the
        # save never touches the global default or another login's layout, and shared
        # (ABS) layouts stay Super User only.
        from report_gen.models import ReportColumnLayout

        global_row = ReportColumnLayout.objects.create(
            code="project-master", column_keys=["district", "project_name"]
        )
        editor_row = ReportColumnLayout.objects.create(
            code="project-master",
            user=self.editor,
            column_keys=["district", "project_name"],
        )
        self.client.force_login(self.admin)
        response = self.client.post(
            "/api/app/report-gen/column-layouts/project-master/",
            # user_id must be ignored: an Admin cannot write someone else's layout
            data={"column_keys": ["project_name", "district"], "user_id": self.editor.id},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        own = ReportColumnLayout.objects.get(code="project-master", user=self.admin)
        self.assertLess(
            own.column_keys.index("project_name"), own.column_keys.index("district")
        )
        global_row.refresh_from_db()
        editor_row.refresh_from_db()
        self.assertIsNone(global_row.user_id)
        self.assertEqual(global_row.column_keys, ["district", "project_name"])
        self.assertEqual(editor_row.column_keys, ["district", "project_name"])
        self.assertEqual(ReportColumnLayout.objects.filter(code="project-master").count(), 3)

        shared = self.client.post(
            "/api/app/report-gen/column-layouts/ABS/",
            data={"column_keys": ["project_name"]},
            content_type="application/json",
        )
        self.assertEqual(shared.status_code, 403)
        self.assertFalse(ReportColumnLayout.objects.filter(code="ABS").exists())

    def test_su_can_save_and_read_layout(self):
        self.client.force_login(self.su)
        response = self.client.post(
            "/api/app/report-gen/column-layouts/project-master/",
            data={"column_keys": ["project_name", "district"]},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        keys = response.json()["column_keys"]
        self.assertEqual(keys[0], "sl_no")
        self.assertLess(keys.index("project_name"), keys.index("district"))

        listed = self.client.get("/api/app/report-gen/column-layouts/project-master/")
        self.assertEqual(listed.status_code, 200)
        self.assertTrue(listed.json()["can_edit"])
        self.assertEqual(listed.json()["name"], "Projects")
        self.assertEqual(listed.json()["column_keys"][0], "sl_no")
        self.assertIn("project_name", listed.json()["column_keys"])

        master = self.client.post(
            "/api/app/report-gen/column-layouts/project-master/",
            data={
                "column_keys": ["land_issue_details", "project_name"],
                "hidden_keys": ["land_issue_details"],
            },
            content_type="application/json",
        )
        self.assertEqual(master.status_code, 200)
        master_keys = master.json()["column_keys"]
        self.assertEqual(master_keys[0], "sl_no")
        self.assertLess(
            master_keys.index("land_issue_details"),
            master_keys.index("project_name"),
        )
        self.assertEqual(master.json()["hidden_keys"], ["land_issue_details"])
        land = next(
            col for col in master.json()["columns"] if col["key"] == "land_issue_details"
        )
        self.assertFalse(land["visible"])
        self.assertIn("previous_physical_pct", master.json()["column_keys"])
        self.assertIn("fund_requirement_2026_12", master.json()["column_keys"])
        self.assertNotIn("project_letter_date", master.json()["column_keys"])


@override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)
class SchemaAndAuditTests(TestCase):
    def setUp(self):
        from authentication.models import User
        from report_gen.models import TechnicalApproval

        self.project = Project.objects.create(
            project_name="Audit HWC",
            natural_key="nk-audit-hwc",
        )
        self.su = User.objects.create_user(
            username="schema-su",
            email="schema-su@example.com",
            password="pass12345",
            role=User.Role.SU,
        )
        self.editor = User.objects.create_user(
            username="schema-editor",
            email="schema-editor@example.com",
            password="pass12345",
            role=User.Role.EDITOR,
        )
        self.row = TechnicalApproval.objects.create(
            project=self.project,
            letter_no="TA/1",
            amount=Decimal("100000.00"),
        )

    def test_update_keeps_previous_row_snapshot(self):
        from report_gen.audit import RecordAudit

        self.row.amount = Decimal("150000.00")
        self.row.save()
        audit = RecordAudit.objects.get(
            table_name="rg_technical_approvals", record_id=self.row.id
        )
        self.assertEqual(audit.action, "update")
        self.assertEqual(audit.snapshot["amount"], "100000.00")
        self.assertEqual(audit.snapshot["project_id"], self.project.id)

    def test_delete_snapshot_can_be_restored_by_su(self):
        from report_gen.audit import RecordAudit
        from report_gen.models import TechnicalApproval

        row_id = self.row.id
        self.row.delete()
        self.assertFalse(TechnicalApproval.objects.filter(pk=row_id).exists())
        audit = RecordAudit.objects.get(action="delete", record_id=row_id)

        self.client.force_login(self.editor)
        denied = self.client.post(f"/api/app/report-gen/audits/{audit.id}/restore/")
        self.assertEqual(denied.status_code, 403)

        self.client.force_login(self.su)
        restored = self.client.post(f"/api/app/report-gen/audits/{audit.id}/restore/")
        self.assertEqual(restored.status_code, 200)
        row = TechnicalApproval.objects.get(pk=row_id)
        self.assertEqual(row.letter_no, "TA/1")
        self.assertEqual(row.amount, Decimal("100000.00"))
        self.assertEqual(row.project_id, self.project.id)
        audit.refresh_from_db()
        self.assertIsNotNone(audit.restored_on)


@override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)
class LifecycleApiTests(TestCase):
    def setUp(self):
        from authentication.access import ensure_access
        from authentication.models import User

        self.district = District.objects.create(name_en="Lifecycle District")
        self.project = Project.objects.create(
            project_name="Lifecycle HWC",
            natural_key="nk-lifecycle-hwc",
            district=self.district,
        )
        self.su = User.objects.create_user(
            username="life-su",
            email="life-su@example.com",
            password="pass12345",
            role=User.Role.SU,
        )
        self.editor = User.objects.create_user(
            username="life-editor",
            email="life-editor@example.com",
            password="pass12345",
            role=User.Role.EDITOR,
        )
        self.reader = User.objects.create_user(
            username="life-reader",
            email="life-reader@example.com",
            password="pass12345",
            role=User.Role.READER,
        )
        ensure_access(self.editor).districts.add(self.district)
        ensure_access(self.reader).districts.add(self.district)

    def test_bundle_lists_every_module(self):
        self.client.force_login(self.su)
        response = self.client.get(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/"
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["can_add"])
        for kind in (
            "project-key-facts",
            "project-issues",
            "project-events",
            "technical-approvals",
            "administrative-approvals",
            "technical-sanctions",
            "boq-details",
            "preliminary-project-details",
            "project-consultants",
            "project-dpr",
            "administrative-revisions",
            "tender-details",
            "technical-revisions",
            "supplementary-details",
            "project-milestones",
            "physical-progress",
            "physical-progress-work",
            "financial-progress",
            "extension-of-time",
            "project-bills",
            "project-bill-payments",
        ):
            self.assertIn(kind, payload["modules"])

    def test_agreement_deposit_mode_and_bid_check_choices(self):
        from datetime import date

        from report_gen.models import ProjectAgreement

        self.client.force_login(self.editor)
        url = f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-agreements/"
        base = {
            "agreement_date": "01/04/2026",
            "agreement_amount": "1000000",
            "start_date": "02/04/2026",
            "duration_months": "12",
        }
        created = self.client.post(
            url,
            data={
                **base,
                "mode_of_deposit": "BG",
                "bg_maturity_date": "31/03/2027",
                "bid_check": "SBD",
                "bid_check_remarks": "Standard bidding document",
            },
        )
        self.assertEqual(created.status_code, 201, created.content)
        item = created.json()["item"]
        self.assertEqual(item["bg_maturity_date"], "31/03/2027")
        self.assertEqual(item["bid_check"], "SBD")
        rejected = self.client.post(url, data={**base, "mode_of_deposit": "NSC"})
        self.assertEqual(rejected.status_code, 400, rejected.content)
        rejected = self.client.post(url, data={**base, "bid_check": "Tender"})
        self.assertEqual(rejected.status_code, 400, rejected.content)

        # A legacy mode stored before the change can be kept when editing.
        legacy = ProjectAgreement.objects.create(
            project=self.project,
            mode_of_deposit="DD",
            agreement_date=date(2026, 4, 1),
            agreement_amount=1000000,
            start_date=date(2026, 4, 2),
            duration_months=12,
        )
        kept = self.client.post(
            f"{url}{legacy.id}/", data={**base, "mode_of_deposit": "DD"}
        )
        self.assertEqual(kept.status_code, 200, kept.content)

    def test_extension_of_time_crud(self):
        self.client.force_login(self.editor)
        url = f"/api/app/report-gen/projects/{self.project.id}/lifecycle/extension-of-time/"
        missing = self.client.post(url, data={"extension_days": "30"})
        self.assertEqual(missing.status_code, 400, missing.content)
        created = self.client.post(
            url,
            data={
                "extension_granted": "Yes",
                "reason": "Monsoon delay",
                "extension_days": "45",
                "expected_completion_date": "15/12/2026",
            },
        )
        self.assertEqual(created.status_code, 201, created.content)
        item = created.json()["item"]
        self.assertEqual(item["extension_granted"], "Yes")
        self.assertEqual(item["extension_days"], 45)
        self.assertEqual(item["expected_completion_date"], "15/12/2026")

    def test_event_pdf_only_for_utilization_certificate(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        uc, _ = EventType.objects.get_or_create(name="Utilization Certificate")
        other = EventType.objects.create(name="Foundation Laid")
        self.client.force_login(self.editor)
        url = f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-events/"

        def pdf():
            return SimpleUploadedFile(
                "UC.pdf", b"%PDF-1.4\n%uc", content_type="application/pdf"
            )

        blocked = self.client.post(
            url, data={"event_type_id": other.id, "attachment": pdf()}
        )
        self.assertEqual(blocked.status_code, 400, blocked.content)
        created = self.client.post(url, data={"event_type_id": uc.id, "attachment": pdf()})
        self.assertEqual(created.status_code, 201, created.content)
        self.assertEqual(created.json()["item"]["attachment"], "UC.pdf")

    def test_project_dpr_drawing_and_reuse_from_other_project(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from report_gen.models import ProjectDpr

        source_project = Project.objects.create(
            project_name="Standard Design HWC",
            natural_key="nk-standard-design-hwc",
            district=self.district,
        )
        outside = Project.objects.create(
            project_name="Outside District HWC",
            natural_key="nk-outside-hwc",
            district=District.objects.create(name_en="Outside District"),
        )
        self.client.force_login(self.editor)
        created = self.client.post(
            f"/api/app/report-gen/projects/{source_project.id}/lifecycle/project-dpr/",
            data={
                "report_date": "17/09/2026",
                "amount": "1000000",
                "attachment": SimpleUploadedFile(
                    "DPR.pdf", b"%PDF-1.4\n%dpr", content_type="application/pdf"
                ),
                "drawing_attachment": SimpleUploadedFile(
                    "Drawing.pdf", b"%PDF-1.4\n%drawing", content_type="application/pdf"
                ),
            },
        )
        self.assertEqual(created.status_code, 201, created.content)
        source_item = created.json()["item"]
        self.assertEqual(source_item["drawing_attachment"], "Drawing.pdf")
        outside_row = ProjectDpr.objects.create(
            project=outside,
            attachment=SimpleUploadedFile("Outside.pdf", b"%PDF-1.4\n%x"),
        )

        options = self.client.get(
            f"/api/app/report-gen/projects/{self.project.id}"
            "/lifecycle/project-dpr/reuse-options/"
        )
        self.assertEqual(options.status_code, 200, options.content)
        ids = [item["id"] for item in options.json()["items"]]
        self.assertIn(source_item["id"], ids)
        self.assertNotIn(outside_row.id, ids)

        reused = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-dpr/",
            data={
                "report_date": "18/09/2026",
                "amount": "2000000",
                "attachment_from": source_item["id"],
                "drawing_attachment_from": source_item["id"],
            },
        )
        self.assertEqual(reused.status_code, 201, reused.content)
        item = reused.json()["item"]
        self.assertEqual(item["attachment"], "DPR.pdf")
        self.assertEqual(item["drawing_attachment"], "Drawing.pdf")
        row = ProjectDpr.objects.get(pk=item["id"])
        source_row = ProjectDpr.objects.get(pk=source_item["id"])
        self.assertNotEqual(row.drawing_attachment.name, source_row.drawing_attachment.name)
        self.assertTrue(
            row.drawing_attachment.name.startswith(
                f"projects/proj_{self.project.id}/dpr/drawings/"
            )
        )
        row.drawing_attachment.open("rb")
        self.assertEqual(row.drawing_attachment.read(), b"%PDF-1.4\n%drawing")
        row.drawing_attachment.close()

        blocked = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-dpr/",
            data={
                "report_date": "18/09/2026",
                "amount": "2000000",
                "attachment_from": outside_row.id,
            },
        )
        self.assertEqual(blocked.status_code, 400, blocked.content)

    def test_boq_reuse_from_other_project(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from report_gen.models import BoqDetail

        source_project = Project.objects.create(
            project_name="BOQ Source HWC",
            natural_key="nk-boq-source-hwc",
            district=self.district,
        )
        source = BoqDetail.objects.create(
            project=source_project,
            amount=500000,
            attachment=SimpleUploadedFile("BOQ.pdf", b"%PDF-1.4\n%boq"),
            attachment_name="BOQ.pdf",
        )
        self.client.force_login(self.editor)
        options = self.client.get(
            f"/api/app/report-gen/projects/{self.project.id}"
            "/lifecycle/boq-details/reuse-options/"
        )
        self.assertEqual(options.status_code, 200, options.content)
        match = [item for item in options.json()["items"] if item["id"] == source.id]
        self.assertEqual(match[0]["files"], {"attachment": "BOQ.pdf"})

        reused = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/boq-details/",
            data={"amount": "600000", "attachment_from": source.id},
        )
        self.assertEqual(reused.status_code, 201, reused.content)
        row = BoqDetail.objects.get(pk=reused.json()["item"]["id"])
        self.assertEqual(row.attachment_name, "BOQ.pdf")
        self.assertNotEqual(row.attachment.name, source.attachment.name)

        not_reusable = self.client.get(
            f"/api/app/report-gen/projects/{self.project.id}"
            "/lifecycle/project-issues/reuse-options/"
        )
        self.assertEqual(not_reusable.status_code, 404)

    def test_project_consultant_mapping_crud_and_date_format(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from report_gen.models import ProjectConsultant

        consultant_type = ConsultantType.objects.create(name="Lifecycle Designer")
        consultant = ConsultantMaster.objects.create(
            name="Lifecycle Design Consultant",
            consultant_type=consultant_type,
        )
        self.client.force_login(self.editor)
        created = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-consultants/",
            data={
                "consultant_type_id": consultant_type.id,
                "consultant_id": consultant.id,
                "date_of_appointment": "17/09/2026",
                "appointment_letter_no": "PC/17",
                "appointment_letter_file": SimpleUploadedFile(
                    "Appointment Letter.pdf",
                    b"%PDF-1.4\n%",
                    content_type="application/pdf",
                ),
            },
        )
        self.assertEqual(created.status_code, 201, created.content)
        item = created.json()["item"]
        self.assertEqual(item["consultant_type"], "Lifecycle Designer")
        self.assertEqual(item["consultant_name"], "Lifecycle Design Consultant")
        self.assertEqual(item["date_of_appointment"], "17/09/2026")
        self.assertEqual(item["appointment_letter_no"], "PC/17")
        self.assertEqual(item["appointment_letter_file"], "Appointment Letter.pdf")
        self.assertIn("/stored-file/", item["appointment_letter_file_url"])
        row = ProjectConsultant.objects.get(pk=item["id"])
        self.assertEqual(row.project_id, self.project.id)
        self.assertEqual(row.created_by_id, self.editor.id)
        self.assertEqual(row.updated_by_id, self.editor.id)
        self.assertEqual(row.appointment_letter_file_name, "Appointment Letter.pdf")
        self.assertRegex(
            row.appointment_letter_file.name,
            rf"^projects/proj_{self.project.id}/consultants/appointment_letters/"
            r"[0-9a-f]{32}\.pdf$",
        )

        updated = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-consultants/{row.id}/",
            data={
                "consultant_type_id": consultant_type.id,
                "consultant_id": consultant.id,
                "date_of_appointment": "18/09/2026",
                "appointment_letter_no": "PC/18",
            },
        )
        self.assertEqual(updated.status_code, 200, updated.content)
        self.assertEqual(updated.json()["item"]["date_of_appointment"], "18/09/2026")

        duplicate = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-consultants/",
            data={
                "consultant_type_id": consultant_type.id,
                "consultant_id": consultant.id,
            },
        )
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(
            duplicate.json()["error"],
            "That consultant is already assigned to this project",
        )

        self.client.force_login(self.su)
        deleted = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-consultants/{row.id}/delete/"
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(ProjectConsultant.objects.filter(pk=row.id).exists())

    def _design_setup(self, serials=(10, 20)):
        from report_gen.models import ProjectConsultant  # noqa: F401

        design_type, _ = ConsultantType.objects.get_or_create(
            name="Design Consultant", defaults={"is_active": True}
        )
        consultants = [
            ConsultantMaster.objects.create(
                name=f"Appt Design Consultant {serial}",
                consultant_type=design_type,
                serial_number=serial,
            )
            for serial in serials
        ]
        return design_type, consultants

    def _appointment_url(self):
        return (
            f"/api/app/report-gen/projects/{self.project.id}"
            "/lifecycle/project-consultants/"
        )

    def test_appointment_defaults_to_accepted_design_allocation(self):
        from report_gen.consultant_allocation import (
            allocate_next_design_consultant, decide_consultant_allocation)
        from report_gen.models import ProjectConsultant

        design_type, consultants = self._design_setup()
        allocation = allocate_next_design_consultant(self.project)
        decide_consultant_allocation(
            self.project.id, allocation.id, "ACCEPTED", decided_by=self.editor
        )
        self.client.force_login(self.editor)
        created = self.client.post(
            self._appointment_url(),
            data={"date_of_appointment": "17/09/2026", "appointment_letter_no": "A/1"},
        )
        self.assertEqual(created.status_code, 201, created.content)
        row = ProjectConsultant.objects.get(pk=created.json()["item"]["id"])
        self.assertEqual(row.project_id, self.project.id)
        self.assertEqual(row.consultant_id, allocation.consultant_id)
        self.assertEqual(row.consultant_type_id, design_type.id)

    def test_appointment_follows_reassignment_after_denial(self):
        from report_gen.consultant_allocation import (
            allocate_next_design_consultant, decide_consultant_allocation)
        from report_gen.models import ProjectConsultant

        _, consultants = self._design_setup()
        first = allocate_next_design_consultant(self.project)
        _, second, error = decide_consultant_allocation(
            self.project.id, first.id, "DENIED",
            denial_reason="Busy", decided_by=self.editor,
        )
        self.assertEqual(error, "")
        self.assertNotEqual(second.consultant_id, first.consultant_id)
        self.client.force_login(self.editor)

        pending = self.client.post(self._appointment_url(), data={})
        self.assertEqual(pending.status_code, 400)
        self.assertIn("not been accepted", pending.json()["error"])

        decide_consultant_allocation(
            self.project.id, second.id, "ACCEPTED", decided_by=self.editor
        )
        created = self.client.post(self._appointment_url(), data={})
        self.assertEqual(created.status_code, 201, created.content)
        row = ProjectConsultant.objects.get(pk=created.json()["item"]["id"])
        self.assertEqual(row.consultant_id, second.consultant_id)
        from report_gen.models import ProjectConsultantAllocation

        self.assertEqual(
            ProjectConsultantAllocation.objects.filter(project=self.project).count(), 2
        )

    def test_appointment_without_valid_allocation_is_rejected(self):
        from report_gen.models import ProjectConsultant

        self._design_setup()
        self.client.force_login(self.editor)
        response = self.client.post(self._appointment_url(), data={})
        self.assertEqual(response.status_code, 400)
        self.assertIn("No Design Consultant has been allocated", response.json()["error"])
        self.assertFalse(
            ProjectConsultant.objects.filter(project=self.project).exists()
        )

    def test_appointment_cannot_bypass_accepted_allocation(self):
        from report_gen.consultant_allocation import (
            allocate_next_design_consultant, decide_consultant_allocation)

        _, consultants = self._design_setup()
        allocation = allocate_next_design_consultant(self.project)
        decide_consultant_allocation(
            self.project.id, allocation.id, "ACCEPTED", decided_by=self.editor
        )
        other = next(c for c in consultants if c.id != allocation.consultant_id)
        self.client.force_login(self.editor)
        response = self.client.post(
            self._appointment_url(),
            data={
                "consultant_type_id": other.consultant_type_id,
                "consultant_id": other.id,
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("accepted Design Consultant", response.json()["error"])

    def test_project_event_crud_and_image_upload(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from report_gen.models import EventImage, ProjectEvent

        event_type = EventType.objects.create(name="Trial Run")
        self.client.force_login(self.editor)
        created = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-events/",
            data={
                "event_type_id": event_type.id,
                "event_completed": "true",
                "event_date": "17/09/2026",
            },
        )
        self.assertEqual(created.status_code, 201, created.content)
        item = created.json()["item"]
        self.assertEqual(item["event_type"], "Trial Run")
        self.assertTrue(item["event_completed"])
        self.assertEqual(item["event_date"], "17/09/2026")
        row = ProjectEvent.objects.get(pk=item["id"])

        jpeg = (
            b"\xff\xd8\xff\xdb\x00C\x00"
            + b"\x08" * 64
            + b"\xff\xc0\x00\x11\x08\x00\x01\x00\x01\x01\x01\x11\x00\x02\x11\x01\x03\x11\x01"
            + b"\xff\xda\x00\x08\x01\x01\x00\x00?\x00\x7f\xff\xd9"
        )
        uploaded = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-events/{row.id}/images/",
            data={
                "file": SimpleUploadedFile(
                    "event.jpg", jpeg, content_type="image/jpeg"
                )
            },
        )
        self.assertEqual(uploaded.status_code, 201, uploaded.content)
        self.assertEqual(uploaded.json()["item"]["image_count"], 1)
        image = EventImage.objects.get(event=row)
        self.assertRegex(
            image.image.name,
            rf"^projects/proj_{self.project.id}/events/images/[0-9a-f]{{32}}\.jpg$",
        )

        duplicate = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-events/",
            data={"event_type_id": event_type.id},
        )
        self.assertEqual(duplicate.status_code, 409)

        deleted = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-events/{row.id}/images/{image.id}/delete/"
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(EventImage.objects.filter(pk=image.id).exists())

    def test_project_key_fact_crud_and_duplicate_validation(self):
        from report_gen.models import ProjectKeyFact

        fact_type = FactType.objects.create(name="Number of Operation Theatres")
        unit = UnitMaster.objects.get(name="Nos.")
        self.client.force_login(self.editor)
        created = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-key-facts/",
            data={
                "fact_type_id": fact_type.id,
                "value": "12",
                "unit_id": unit.id,
            },
        )
        self.assertEqual(created.status_code, 201, created.content)
        item = created.json()["item"]
        self.assertEqual(item["fact_type"], "Number of Operation Theatres")
        self.assertEqual(Decimal(item["value"]), Decimal("12"))
        self.assertEqual(item["unit"], "Nos.")
        self.assertTrue(ProjectKeyFact.objects.filter(pk=item["id"]).exists())

        duplicate = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-key-facts/",
            data={"fact_type_id": fact_type.id, "value": "14"},
        )
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(
            duplicate.json()["error"],
            "That fact type already exists for this project",
        )

    def test_project_issue_crud_and_resolution_date_validation(self):
        from report_gen.models import ProjectIssue

        category = IssueCategory.objects.create(name="Utility Shifting")
        self.client.force_login(self.editor)
        created = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-issues/",
            data={
                "issue_type_id": category.id,
                "issue_details": "Electric line crosses the site",
                "reported_on": "17/09/2026",
                "responsible_department": "Fire Department",
                "resolution_status": "OPEN",
            },
        )
        self.assertEqual(created.status_code, 201, created.content)
        item = created.json()["item"]
        self.assertEqual(item["issue_type"], "Utility Shifting")
        self.assertEqual(item["reported_on"], "17/09/2026")
        row = ProjectIssue.objects.get(pk=item["id"])

        invalid = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-issues/{row.id}/",
            data={"resolution_status": "RESOLVED"},
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertIn("Resolved on date is required", invalid.json()["error"])
        row.refresh_from_db()
        self.assertEqual(row.resolution_status, "OPEN")

        resolved = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-issues/{row.id}/",
            data={
                "resolution_status": "RESOLVED",
                "resolution_remarks": "Line shifted",
                "resolved_on": "18/09/2026",
            },
        )
        self.assertEqual(resolved.status_code, 200, resolved.content)
        self.assertEqual(resolved.json()["item"]["resolved_on"], "18/09/2026")

    def test_progress_validation_rejects_percentages_and_excess_expenditure(self):
        from report_gen.models import Contract, ProjectMilestone

        Contract.objects.filter(project=self.project).delete()
        Contract.objects.create(
            project=self.project,
            agreement_amount_rupees=Decimal("100000000"),
            revised_amount_rupees=Decimal("20000000"),
            is_active=True,
        )
        self.client.force_login(self.editor)

        excessive_pct = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-milestones/",
            data={
                "as_on_date": "17/09/2026",
                "physical_pct": "100.01",
                "financial_pct": "50",
                "expenditure_amount": "10",
            },
        )
        self.assertEqual(excessive_pct.status_code, 400)
        self.assertIn("between 0 and 100", excessive_pct.json()["error"])
        self.assertFalse(ProjectMilestone.objects.filter(project=self.project).exists())

        excessive_amount = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-milestones/",
            data={
                "as_on_date": "17/09/2026",
                "physical_pct": "80",
                "financial_pct": "60",
                "expenditure_amount": "120000001",
            },
        )
        self.assertEqual(excessive_amount.status_code, 400)
        self.assertIn(
            "agreement amount plus revised amount",
            excessive_amount.json()["error"],
        )
        self.assertFalse(ProjectMilestone.objects.filter(project=self.project).exists())

        valid = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-milestones/",
            data={
                "as_on_date": "17/09/2026",
                "physical_pct": "100",
                "financial_pct": "100",
                "expenditure_amount": "120000000",
            },
        )
        self.assertEqual(valid.status_code, 201, valid.content)
        row = ProjectMilestone.objects.get(pk=valid.json()["item"]["id"])

        invalid_edit = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-milestones/{row.id}/",
            data={"financial_pct": "101"},
        )
        self.assertEqual(invalid_edit.status_code, 400)
        row.refresh_from_db()
        self.assertEqual(row.financial_pct, Decimal("100"))

    def test_progression_api_rejects_invalid_percent_and_amount_spent(self):
        from report_gen.models import Contract, ProjectProgression

        Contract.objects.filter(project=self.project).delete()
        Contract.objects.create(
            project=self.project,
            agreement_amount_rupees=Decimal("100000000"),
            revised_amount_rupees=Decimal("20000000"),
            is_active=True,
        )
        self.client.force_login(self.editor)
        url = f"/api/app/report-gen/projects/{self.project.id}/progressions/"
        report_date = date.today().isoformat()

        excessive_pct = self.client.post(
            url,
            data={"report_date": report_date, "physical_pct": "101"},
        )
        self.assertEqual(excessive_pct.status_code, 400)
        self.assertFalse(ProjectProgression.objects.filter(project=self.project).exists())

        excessive_spend = self.client.post(
            url,
            data={"report_date": report_date, "amount_spent": "12.01"},
        )
        self.assertEqual(excessive_spend.status_code, 400)
        self.assertIn(
            "agreement amount plus revised amount",
            excessive_spend.json()["error"],
        )
        self.assertFalse(ProjectProgression.objects.filter(project=self.project).exists())

        valid = self.client.post(
            url,
            data={
                "report_date": report_date,
                "physical_pct": "100",
                "financial_pct": "100",
                "amount_spent": "12",
            },
        )
        self.assertEqual(valid.status_code, 201, valid.content)

    def test_empty_planning_forms_are_rejected(self):
        self.client.force_login(self.editor)
        for kind, message in (
            ("preliminary-project-details", "PPR date is required"),
            ("project-dpr", "DPR date is required"),
            ("boq-details", "BOQ amount is required"),
        ):
            response = self.client.post(
                f"/api/app/report-gen/projects/{self.project.id}/lifecycle/{kind}/",
                data={},
            )
            self.assertEqual(response.status_code, 400, kind)
            self.assertIn(message, response.json()["error"])

        missing_amount = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/preliminary-project-details/",
            data={"report_date": "01/09/2026"},
        )
        self.assertEqual(missing_amount.status_code, 400)
        self.assertIn("PPR amount is required", missing_amount.json()["error"])

        valid = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/boq-details/",
            data={"amount": "2500000"},
        )
        self.assertEqual(valid.status_code, 201, valid.content)

        empty_supp = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/supplementary-details/",
            data={},
        )
        self.assertEqual(empty_supp.status_code, 400)
        self.assertIn("Letter no. is required", empty_supp.json()["error"])

        partial_supp = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/supplementary-details/",
            data={"letter_no": "SA/1", "letter_date": "01/09/2026"},
        )
        self.assertEqual(partial_supp.status_code, 400)
        self.assertIn(
            "expected completion or extension",
            partial_supp.json()["error"].lower(),
        )

        valid_supp = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/supplementary-details/",
            data={
                "letter_no": "SA/1",
                "letter_date": "01/09/2026",
                "expected_completion": "01/12/2026",
            },
        )
        self.assertEqual(valid_supp.status_code, 201, valid_supp.content)

    def test_editor_can_create_and_update_approval(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from report_gen.models import TechnicalApproval

        self.client.force_login(self.editor)
        created = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/technical-approvals/",
            data={
                "letter_no": "TA/88",
                "approval_date": "2026-09-01",
                "amount": "125000.50",
                "estimate_attachment": SimpleUploadedFile(
                    "Technical Estimate.pdf",
                    b"%PDF-1.4\n%",
                    content_type="application/pdf",
                ),
            },
        )
        self.assertEqual(created.status_code, 201)
        item = created.json()["item"]
        self.assertEqual(item["letter_no"], "TA/88")
        self.assertTrue(item["can_edit"])
        self.assertEqual(item["estimate_attachment"], "Technical Estimate.pdf")
        self.assertIn("/stored-file/", item["estimate_attachment_url"])
        row_id = item["id"]

        updated = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/technical-approvals/{row_id}/",
            data={"amount": "150000"},
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(Decimal(updated.json()["item"]["amount"]), Decimal("150000"))
        row = TechnicalApproval.objects.get(pk=row_id)
        self.assertEqual(row.letter_no, "TA/88")
        self.assertEqual(row.amount, Decimal("150000.00"))
        self.assertEqual(row.estimate_attachment_name, "Technical Estimate.pdf")

    def test_dpr_upload_uses_project_folder_and_keeps_original_name(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from report_gen.models import ProjectDpr

        self.client.force_login(self.editor)
        created = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-dpr/",
            data={
                "report_date": "2026-09-01",
                "amount": "10",
                "attachment": SimpleUploadedFile(
                    "Site DPR Final.pdf",
                    b"%PDF-1.4\n%",
                    content_type="application/pdf",
                ),
            },
        )
        self.assertEqual(created.status_code, 201, created.content)
        item = created.json()["item"]
        self.assertEqual(item["attachment"], "Site DPR Final.pdf")
        row = ProjectDpr.objects.get(pk=item["id"])
        self.assertEqual(row.attachment_name, "Site DPR Final.pdf")
        self.assertRegex(
            row.attachment.name,
            rf"^projects/proj_{self.project.id}/dpr/[0-9a-f]{{32}}\.pdf$",
        )
        url = item["attachment_url"]
        self.assertIn("/stored-file/", url)
        self.assertNotIn("/media/", url)
        self.assertNotIn(f"proj_{self.project.id}", url)
        opened = self.client.get(url)
        self.assertEqual(opened.status_code, 200)
        self.assertIn("application/pdf", opened["Content-Type"])
        body = b"".join(opened.streaming_content)
        self.assertIn(b"%PDF", body[:16])
        hidden = self.client.get(f"/media/{row.attachment.name}")
        self.assertEqual(hidden.status_code, 404)
        self.client.logout()
        denied = self.client.get(url)
        self.assertEqual(denied.status_code, 401)

    def test_physical_progress_includes_map_url(self):
        from report_gen.models import PhysicalProgress

        self.client.force_login(self.editor)
        created = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/physical-progress/",
            data={
                "report_date": "2026-09-15",
                "physical_pct": "42.5",
                "latitude": "25.5940950",
                "longitude": "85.1375645",
                "address": "Patna, Bihar, India",
            },
        )
        self.assertEqual(created.status_code, 201)
        item = created.json()["item"]
        self.assertEqual(item["address"], "Patna, Bihar, India")
        self.assertEqual(item["latitude"], "25.5940950")
        self.assertIn("25.5940950", item["map_url"])
        self.assertIn("85.1375645", item["map_url"])
        self.assertTrue(item["map_url"].startswith("https://www.google.com/maps?q="))
        row = PhysicalProgress.objects.get(pk=item["id"])
        self.assertEqual(row.address, "Patna, Bihar, India")

    def test_physical_progress_accepts_multiple_photos(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        self.client.force_login(self.editor)
        created = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/physical-progress/",
            data={"report_date": "2026-09-15", "physical_pct": "10"},
        )
        self.assertEqual(created.status_code, 201)
        row_id = created.json()["item"]["id"]
        jpeg = (
            b"\xff\xd8\xff\xdb\x00C\x00"
            + b"\x08" * 64
            + b"\xff\xc0\x00\x11\x08\x00\x01\x00\x01\x01\x01\x11\x00\x02\x11\x01\x03\x11\x01"
            + b"\xff\xda\x00\x08\x01\x01\x00\x00?\x00\x7f\xff\xd9"
        )
        first = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/physical-progress/{row_id}/photos/",
            data={
                "latitude": "25.6",
                "longitude": "85.1",
                "address": "Patna",
                "file": SimpleUploadedFile("one.jpg", jpeg, content_type="image/jpeg"),
            },
        )
        self.assertEqual(first.status_code, 201)
        second = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/physical-progress/{row_id}/photos/",
            data={
                "file": SimpleUploadedFile("two.jpg", jpeg, content_type="image/jpeg"),
            },
        )
        self.assertEqual(second.status_code, 201)
        item = second.json()["item"]
        self.assertEqual(item["photo_count"], 2)
        self.assertEqual(len(item["photos"]), 2)
        self.assertEqual(item["photos"][0]["original_name"], "one.jpg")
        self.assertIn("/stored-file/", item["photos"][0]["url"])
        self.assertNotIn("/media/", item["photos"][0]["url"])
        from report_gen.models import PhysicalProgressPhoto

        stored = PhysicalProgressPhoto.objects.get(pk=item["photos"][0]["id"])
        self.assertRegex(
            stored.image.name,
            rf"^projects/proj_{self.project.id}/physical_progress/[0-9a-f]{{32}}\.jpg$",
        )

    def test_matching_fields_copy_onto_project_metadata(self):
        self.client.force_login(self.su)
        created = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/administrative-approvals/",
            data={"letter_no": "AA/1", "amount": "2.5", "remarks": "AA remarks"},
        )
        self.assertEqual(created.status_code, 201)
        self.project.refresh_from_db()
        self.assertEqual(self.project.aa_amount_raw, "2.5")
        self.assertEqual(self.project.aa_amount_comments, "AA remarks")

        revised = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/administrative-revisions/",
            data={
                "revised_amount": "3.1",
                "letter_date": "2026-09-02",
                "remarks": "Revised AA remarks",
            },
        )
        self.assertEqual(revised.status_code, 201)
        self.project.refresh_from_db()
        self.assertEqual(self.project.revised_aa_amount_raw, "3.1")
        self.assertEqual(str(self.project.aa_amount_revision_date), "2026-09-02")
        self.assertEqual(self.project.revised_aa_comments, "Revised AA remarks")

        agency = Agency.objects.create(name="Test Agency")
        tender = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/tender-details/",
            data={
                "nit_publish_date": "2026-08-01",
                "nit_remarks": "NIT note",
                "financial_bid_completed": "2026-08-15",
                "financial_bid_remarks": "Bid note",
                "loa_issued": "Yes",
            },
        )
        self.assertEqual(tender.status_code, 201)
        self.assertEqual(tender.json()["item"]["loa_issued"], "Yes")
        agreement = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-agreements/",
            data={
                "agency_id": str(agency.id),
                "agreement_date": "01/09/2026",
                "agreement_amount": "2.5",
                "start_date": "10/09/2026",
                "duration_months": "18",
            },
        )
        self.assertEqual(agreement.status_code, 201, agreement.content)
        self.assertEqual(agreement.json()["item"]["agency_id"], agency.id)
        self.assertEqual(agreement.json()["item"]["agency_name"], "Test Agency")
        self.project.refresh_from_db()
        self.assertEqual(self.project.nit_publish_date_raw, "2026-08-01")
        self.assertEqual(self.project.nit_publish_comment, "NIT note")
        self.assertEqual(self.project.financial_complete_raw, "2026-08-15")
        self.assertEqual(self.project.financial_complete_comment, "Bid note")
        self.assertEqual(self.project.loa_issued_note, "Yes")
        self.assertEqual(self.project.duration_tentative_raw, "18")
        contract = self.project.contracts.get(is_active=True)
        self.assertEqual(contract.start_date_raw, "2026-09-10")
        self.assertEqual(contract.agency_id, agency.id)

    def test_reader_cannot_create(self):
        self.client.force_login(self.reader)
        response = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-dpr/",
            data={"amount": "10", "report_date": "2026-09-01"},
        )
        self.assertEqual(response.status_code, 403)

    def test_su_can_delete_and_unknown_kind_is_404(self):
        from report_gen.models import BoqDetail

        row = BoqDetail.objects.create(project=self.project, amount=Decimal("1.00"))
        self.client.force_login(self.su)
        missing = self.client.get(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/not-a-module/"
        )
        self.assertEqual(missing.status_code, 404)
        deleted = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/boq-details/{row.id}/delete/"
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(BoqDetail.objects.filter(pk=row.id).exists())

    def test_payment_rejects_foreign_bill(self):
        from report_gen.models import ProjectBill

        other = Project.objects.create(
            project_name="Other lifecycle",
            natural_key="nk-other-life",
            district=self.district,
        )
        bill = ProjectBill.objects.create(project=other, ra_bill_number="RA-9")
        self.client.force_login(self.su)
        response = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-bill-payments/",
            data={"bill_id": str(bill.id), "amount_paid": "100"},
        )
        self.assertEqual(response.status_code, 400)

    def test_blacklisted_agency_rejected_until_su_enables_it(self):
        blocked = Agency.objects.create(
            name="Blocked Tender Agency",
            current_status=AgencyStatus.BLACKLISTED,
        )
        self.client.force_login(self.su)
        denied = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-agreements/",
            data={
                "agency_id": str(blocked.id),
                "agreement_date": "01/09/2026",
                "agreement_amount": "1",
                "start_date": "10/09/2026",
                "duration_months": "12",
            },
        )
        self.assertEqual(denied.status_code, 400)

        saved = self.client.post(
            "/api/app/report-gen/software-settings/",
            data={"tender_agency_statuses": ["ACTIVE", "BLACKLISTED"]},
            content_type="application/json",
        )
        self.assertEqual(saved.status_code, 200)
        allowed = self.client.post(
            f"/api/app/report-gen/projects/{self.project.id}/lifecycle/project-agreements/",
            data={
                "agency_id": str(blocked.id),
                "agreement_date": "01/09/2026",
                "agreement_amount": "1",
                "start_date": "10/09/2026",
                "duration_months": "12",
            },
        )
        self.assertEqual(allowed.status_code, 201)
        self.assertEqual(allowed.json()["item"]["agency_id"], blocked.id)


@override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)
class SoftwareSettingsApiTests(TestCase):
    def setUp(self):
        from authentication.models import User

        self.su = User.objects.create_user(
            username="set-su",
            email="set-su@example.com",
            password="pass12345",
            role=User.Role.SU,
        )
        self.editor = User.objects.create_user(
            username="set-editor",
            email="set-editor@example.com",
            password="pass12345",
            role=User.Role.EDITOR,
        )
        self.active = Agency.objects.create(name="Active Picker Agency")
        self.blacklisted = Agency.objects.create(
            name="Blacklisted Picker Agency",
            current_status=AgencyStatus.BLACKLISTED,
        )
        self.debarred = Agency.objects.create(
            name="Debarred Picker Agency",
            current_status=AgencyStatus.DEBARRED,
        )

    def test_default_picker_lists_active_agencies_only(self):
        self.client.force_login(self.editor)
        response = self.client.get("/api/app/report-gen/agencies/picker/")
        self.assertEqual(response.status_code, 200)
        names = [item["name"] for item in response.json()["items"]]
        self.assertIn(self.active.name, names)
        self.assertNotIn(self.blacklisted.name, names)
        self.assertNotIn(self.debarred.name, names)
        self.assertEqual(response.json()["tender_agency_statuses"], ["ACTIVE"])

    def test_su_can_include_restricted_statuses(self):
        self.client.force_login(self.su)
        saved = self.client.post(
            "/api/app/report-gen/software-settings/",
            data={"tender_agency_statuses": ["ACTIVE", "DEBARRED", "BLACKLISTED"]},
            content_type="application/json",
        )
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(
            saved.json()["tender_agency_statuses"],
            ["ACTIVE", "DEBARRED", "BLACKLISTED"],
        )
        picker = self.client.get("/api/app/report-gen/agencies/picker/")
        names = [item["name"] for item in picker.json()["items"]]
        self.assertIn(self.active.name, names)
        self.assertIn(self.blacklisted.name, names)
        self.assertIn(self.debarred.name, names)

    def test_editor_cannot_change_settings(self):
        self.client.force_login(self.editor)
        response = self.client.post(
            "/api/app/report-gen/software-settings/",
            data={"tender_agency_statuses": ["ACTIVE", "BLACKLISTED"]},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)

    def test_defaults_include_ten_mb_file_limits(self):
        self.client.force_login(self.editor)
        response = self.client.get("/api/app/report-gen/software-settings/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["max_image_mb"], 10)
        self.assertEqual(response.json()["max_pdf_mb"], 10)
        self.assertEqual(response.json()["image_types"], [".jpg"])
        self.assertEqual(response.json()["document_types"], [".pdf"])
        self.assertFalse(response.json()["presentation_logo_set"])
        self.assertEqual(response.json()["presentation_logo_data_url"], "")

    def test_su_can_set_and_clear_presentation_logo(self):
        self.client.force_login(self.su)
        tiny = (
            "data:image/png;base64,"
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
        )
        saved = self.client.post(
            "/api/app/report-gen/software-settings/",
            data={
                "presentation_logo_data_url": tiny,
                "presentation_logo_name": "bmsicl.png",
            },
            content_type="application/json",
        )
        self.assertEqual(saved.status_code, 200)
        self.assertTrue(saved.json()["presentation_logo_set"])
        self.assertEqual(saved.json()["presentation_logo_name"], "bmsicl.png")
        self.assertTrue(saved.json()["presentation_logo_data_url"].startswith("data:image/png"))

        meta = self.client.get("/api/app/report-gen/presentations/")
        self.assertEqual(meta.status_code, 200)
        self.assertTrue(meta.json()["default_logo"]["logo_set"])
        self.assertEqual(meta.json()["defaults"]["settings"]["logo_name"], "bmsicl.png")

        cleared = self.client.post(
            "/api/app/report-gen/software-settings/",
            data={"clear_presentation_logo": True},
            content_type="application/json",
        )
        self.assertEqual(cleared.status_code, 200)
        self.assertFalse(cleared.json()["presentation_logo_set"])
        self.assertEqual(cleared.json()["presentation_logo_data_url"], "")

    def test_upload_rejects_disallowed_types(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from report_gen.software_settings import upload_error

        png = SimpleUploadedFile("site.png", b"x" * 20, content_type="image/png")
        self.assertEqual(upload_error(png, kind="image"), "Photo must be a .jpg file")
        doc = SimpleUploadedFile(
            "note.docx",
            b"x" * 20,
            content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        self.assertEqual(upload_error(doc, kind="pdf"), "File must be a PDF")
        jpg = SimpleUploadedFile("site.jpg", b"x" * 20, content_type="image/jpeg")
        self.assertIsNone(upload_error(jpg, kind="image"))

    def test_su_can_save_file_limits(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from report_gen.software_settings import upload_size_error

        self.client.force_login(self.su)
        saved = self.client.post(
            "/api/app/report-gen/software-settings/",
            data={"max_image_mb": 1, "max_pdf_mb": 20},
            content_type="application/json",
        )
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json()["max_image_mb"], 1)
        self.assertEqual(saved.json()["max_pdf_mb"], 20)
        photo = SimpleUploadedFile(
            "site.jpg", b"x" * (1024 * 1024 + 1), content_type="image/jpeg"
        )
        self.assertEqual(
            upload_size_error(photo, kind="image"),
            "Photo must be 1 MB or smaller",
        )
        pdf = SimpleUploadedFile(
            "order.pdf", b"x" * (1024 * 1024 + 1), content_type="application/pdf"
        )
        self.assertIsNone(upload_size_error(pdf, kind="pdf"))

    def test_file_limits_must_stay_in_range(self):
        self.client.force_login(self.su)
        response = self.client.post(
            "/api/app/report-gen/software-settings/",
            data={"max_image_mb": 0, "max_pdf_mb": 20},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)


class MergeProjectMasterMigrationTests(TransactionTestCase):
    """0063 folds rg_project_master into rg_projects without losing data."""

    serialized_rollback = True
    before = [("report_gen", "0062_agreement_bid_check_eot_event_attachment")]
    after = [("report_gen", "0063_merge_project_master_into_projects")]

    def setUp(self):
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor

        executor = MigrationExecutor(connection)
        executor.migrate(self.before)
        self.old_apps = executor.loader.project_state(self.before).apps

    def tearDown(self):
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor

        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())

    def _migrate(self, targets):
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor

        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(targets)
        return executor.loader.project_state(targets).apps

    def test_merge_keeps_letter_date_fills_blanks_and_audits_conflicts(self):
        Project = self.old_apps.get_model("report_gen", "Project")
        ProjectMaster = self.old_apps.get_model("report_gen", "ProjectMaster")

        clean = Project.objects.create(natural_key="nk-clean", project_name="Clean")
        ProjectMaster.objects.create(
            project_id=clean.pk,
            natural_key="nk-clean",
            project_name="Clean",
            project_letter_date=date(2026, 3, 15),
        )
        blank = Project.objects.create(natural_key="nk-blank", project_name="Blank")
        ProjectMaster.objects.create(
            project_id=blank.pk,
            natural_key="nk-blank",
            project_name="Blank",
            ward_no="12",
        )
        edited = Project.objects.create(
            natural_key="nk-edited", project_name="Project name"
        )
        ProjectMaster.objects.create(
            project_id=edited.pk,
            natural_key="nk-edited",
            project_name="Edited in admin",
        )

        new_apps = self._migrate(self.after)
        Project = new_apps.get_model("report_gen", "Project")
        RecordAudit = new_apps.get_model("report_gen", "RecordAudit")

        self.assertEqual(
            Project.objects.get(pk=clean.pk).project_letter_date, date(2026, 3, 15)
        )
        self.assertEqual(Project.objects.get(pk=blank.pk).ward_no, "12")
        self.assertEqual(Project.objects.get(pk=edited.pk).project_name, "Project name")
        audits = RecordAudit.objects.filter(table_name="rg_project_master")
        self.assertEqual(list(audits.values_list("record_id", flat=True)), [edited.pk])
        self.assertEqual(audits.get().snapshot["project_name"], "Edited in admin")

    def test_reverse_rebuilds_master_from_projects(self):
        new_apps = self._migrate(self.after)
        Project = new_apps.get_model("report_gen", "Project")
        project = Project.objects.create(
            natural_key="nk-reverse",
            project_name="Reverse",
            ward_no="7",
            project_letter_date=date(2026, 4, 1),
        )

        old_apps = self._migrate(self.before)
        ProjectMaster = old_apps.get_model("report_gen", "ProjectMaster")
        master = ProjectMaster.objects.get(pk=project.pk)
        self.assertEqual(master.project_name, "Reverse")
        self.assertEqual(master.ward_no, "7")
        self.assertEqual(master.project_letter_date, date(2026, 4, 1))


class LifecycleSubsetCopyTests(TestCase):
    def test_copies_aa_tender_progress_and_bill_using_project_id(self):
        from datetime import date

        from report_gen.models import (AdministrativeApproval,
                                       AdministrativeRevision, Agency,
                                       Contract, FinancialProgress,
                                       FinancialReport, PhysicalProgress,
                                       ProjectBill, ProjectBillPayment,
                                       ProjectMilestone, ProjectProgression,
                                       SupplementaryDetail, TenderDetail)

        project = Project.objects.create(
            natural_key="nk-subset-copy",
            project_name="Subset HWC",
            aa_amount_raw="44.5",
            aa_amount_rupees=Decimal("445000000"),
            aa_amount_comments="AA note",
            revised_aa_amount_raw="50",
            revised_aa_amount_rupees=Decimal("500000000"),
            aa_amount_revision_date=date(2026, 1, 15),
            revised_aa_comments="Revised AA",
            nit_publish_date_raw="01-08-2026",
            nit_publish_comment="NIT note",
            loa_issued_raw="10-08-2026",
            loa_issued_note="Yes",
            expected_completion_raw="23-06-2027",
        )
        agency = Agency.objects.create(name="Copy Agency")
        Contract.objects.create(
            project=project,
            agency=agency,
            agreement_amount_raw="27.4",
            start_date_raw="25-09-2025",
            scheduled_completion_raw="24-12-2026",
            is_active=True,
        )
        ProjectProgression.objects.create(
            project=project,
            report_date=date(2026, 7, 29),
            physical_pct=Decimal("25.00"),
            financial_pct=Decimal("10.00"),
            status_text="Column casting",
            comments="WIP",
            amount_spent_rupees=Decimal("1000000"),
        )
        FinancialReport.objects.create(
            project=project,
            bill_submitted_date=date(2026, 6, 1),
            bill_date=date(2026, 5, 20),
            bill_reimbursed_date=date(2026, 6, 15),
            bill_amount_hq_rupees=Decimal("2500000"),
        )

        fill_lifecycle_subset_tables()

        aa = AdministrativeApproval.objects.get(project_id=project.pk)
        self.assertEqual(aa.amount, Decimal("445000000"))
        self.assertEqual(aa.remarks, "AA note")

        revision = AdministrativeRevision.objects.get(project_id=project.pk)
        self.assertEqual(revision.revised_amount, Decimal("500000000"))
        self.assertEqual(revision.letter_date, date(2026, 1, 15))
        self.assertEqual(revision.remarks, "Revised AA")

        tender = TenderDetail.objects.get(project_id=project.pk)
        self.assertEqual(tender.nit_publish_date, date(2026, 8, 1))
        self.assertEqual(tender.nit_remarks, "NIT note")
        self.assertEqual(tender.loa_issue_date, date(2026, 8, 10))
        self.assertEqual(tender.loa_issued, "Yes")
        from report_gen.models import ProjectAgreement

        agreement = ProjectAgreement.objects.get(project_id=project.pk)
        self.assertEqual(agreement.agency_id, agency.id)
        self.assertEqual(agreement.agreement_amount, Decimal("274000000"))
        self.assertEqual(agreement.start_date, date(2025, 9, 25))
        self.assertEqual(agreement.completion_date, date(2026, 12, 24))

        supp = SupplementaryDetail.objects.get(project_id=project.pk)
        self.assertEqual(supp.expected_completion, date(2027, 6, 23))

        physical = PhysicalProgress.objects.get(project_id=project.pk)
        self.assertEqual(physical.report_date, date(2026, 7, 29))
        self.assertEqual(physical.physical_pct, Decimal("25.00"))
        self.assertEqual(physical.remarks, "Column casting")

        financial = FinancialProgress.objects.get(project_id=project.pk)
        self.assertEqual(financial.financial_pct, Decimal("10.00"))

        milestone = ProjectMilestone.objects.get(project_id=project.pk)
        self.assertEqual(milestone.work_details, "Column casting")
        self.assertEqual(milestone.expenditure_amount, Decimal("1000000"))

        bill = ProjectBill.objects.get(project_id=project.pk)
        self.assertEqual(bill.amount_submitted_hq, Decimal("2500000"))
        self.assertEqual(bill.submitted_date, date(2026, 6, 1))
        payment = ProjectBillPayment.objects.get(project_id=project.pk)
        self.assertEqual(payment.bill_id, bill.id)
        self.assertEqual(payment.payment_date, date(2026, 6, 15))

        fill_lifecycle_subset_tables()
        self.assertEqual(
            AdministrativeApproval.objects.filter(project_id=project.pk).count(), 1
        )
        self.assertEqual(TenderDetail.objects.filter(project_id=project.pk).count(), 1)
        self.assertEqual(ProjectBill.objects.filter(project_id=project.pk).count(), 1)

    def test_fill_without_project_agreement_model_writes_tender_agreement(self):
        from report_gen import models as module
        from report_gen.models import Agency, Contract, ProjectAgreement, TenderDetail

        class HistoricalApps:
            def get_model(self, app, name):
                if name == "ProjectAgreement":
                    raise LookupError(
                        "App 'report_gen' doesn't have a 'ProjectAgreement' model."
                    )
                return getattr(module, name)

        project = Project.objects.create(
            natural_key="nk-subset-historical",
            project_name="Historical HWC",
            nit_publish_date_raw="01-08-2026",
        )
        agency = Agency.objects.create(name="Historical Agency")
        Contract.objects.create(
            project=project,
            agency=agency,
            agreement_amount_raw="27.4",
            agreement_amount_rupees=Decimal("274000000"),
            is_active=True,
        )
        fill_lifecycle_subset_tables(HistoricalApps())
        tender = TenderDetail.objects.get(project_id=project.pk)
        self.assertEqual(tender.agency_id, agency.id)
        self.assertEqual(tender.agreement_amount, Decimal("274000000"))
        self.assertFalse(
            ProjectAgreement.objects.filter(project_id=project.pk).exists()
        )


@override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)
class FinancialProjectionTests(TestCase):
    def setUp(self):
        self.project = Project.objects.create(
            natural_key="projection-project",
            project_name="Projection Project",
        )

    def test_projection_redistributes_shortfall_and_extends_schedule(self):
        from report_gen.models import (
            FinancialProjection,
            ProjectAgreement,
            ProjectMilestone,
            SupplementaryDetail,
        )
        from report_gen.projections import recalculate_agreement_projection

        agreement = ProjectAgreement.objects.create(
            project=self.project,
            agreement_date=date(2025, 12, 1),
            start_date=date(2026, 1, 1),
            agreement_amount=Decimal("1200000000"),
            duration_months=3,
        )
        ProjectMilestone.objects.create(
            project=self.project,
            as_on_date=date(2026, 1, 31),
            expenditure_amount=Decimal("200000000"),
        )

        self.assertEqual(recalculate_agreement_projection(agreement.id), 3)
        rows = list(
            FinancialProjection.objects.filter(agreement=agreement).order_by(
                "as_on_date"
            )
        )
        self.assertEqual(
            [row.as_on_date for row in rows],
            [date(2026, 2, 1), date(2026, 3, 1), date(2026, 4, 1)],
        )
        self.assertEqual(
            rows[0].assumed_expenditure_amount, Decimal("400000000.00")
        )
        self.assertEqual(rows[0].actual_expenditure_amount, Decimal("200000000"))
        self.assertEqual(rows[0].difference_amount, Decimal("200000000.00"))
        self.assertEqual(
            rows[1].assumed_expenditure_amount, Decimal("500000000.00")
        )
        self.assertEqual(
            rows[2].assumed_expenditure_amount, Decimal("1000000000.00")
        )

        SupplementaryDetail.objects.create(
            project=self.project,
            extension_till=date(2026, 5, 1),
        )
        self.assertEqual(recalculate_agreement_projection(agreement.id), 4)
        self.assertTrue(
            FinancialProjection.objects.filter(
                agreement=agreement, as_on_date=date(2026, 5, 1)
            ).exists()
        )

    def test_projection_uses_start_date_not_agreement_date(self):
        from report_gen.models import FinancialProjection, ProjectAgreement
        from report_gen.projections import (
            projection_dates,
            recalculate_agreement_projection,
        )

        agreement = ProjectAgreement.objects.create(
            project=self.project,
            agreement_date=date(2025, 10, 15),
            start_date=date(2026, 2, 1),
            agreement_amount=Decimal("300000000"),
            duration_months=2,
        )
        self.assertEqual(
            projection_dates(agreement),
            [date(2026, 3, 1), date(2026, 4, 1)],
        )
        self.assertEqual(recalculate_agreement_projection(agreement.id), 2)
        self.assertEqual(
            list(
                FinancialProjection.objects.filter(agreement=agreement)
                .order_by("as_on_date")
                .values_list("as_on_date", flat=True)
            ),
            [date(2026, 3, 1), date(2026, 4, 1)],
        )

    def test_agreement_create_does_not_auto_build_projections(self):
        from authentication.models import User
        from report_gen.models import FinancialProjection, ProjectAgreement

        district = District.objects.create(name_en="Projection District")
        project = Project.objects.create(
            natural_key="projection-api-project",
            project_name="Projection API Project",
            district=district,
        )
        user = User.objects.create_user(
            username="projection-su",
            email="projection-su@example.com",
            password="pass12345",
            role=User.Role.SU,
        )
        self.client.force_login(user)
        agency = Agency.objects.create(name="Projection Agency")
        created = self.client.post(
            f"/api/app/report-gen/projects/{project.id}/lifecycle/project-agreements/",
            data={
                "agency_id": str(agency.id),
                "agreement_date": "01/01/2026",
                "agreement_amount": "3",
                "start_date": "01/02/2026",
                "duration_months": "2",
            },
        )
        self.assertEqual(created.status_code, 201, created.content)
        agreement_id = created.json()["item"]["id"]
        self.assertFalse(
            FinancialProjection.objects.filter(agreement_id=agreement_id).exists()
        )

        projection = self.client.post(
            f"/api/app/report-gen/projects/{project.id}/lifecycle/financial-projections/",
            data={
                "as_on_date": "01/09/2026",
                "assumed_expenditure_amount": "15000000",
                "actual_expenditure_amount": "5000000",
            },
        )
        self.assertEqual(projection.status_code, 201, projection.content)
        item = projection.json()["item"]
        self.assertEqual(item["as_on_date"], "01/09/2026")
        self.assertEqual(item["assumed_expenditure_amount"], "15000000")
        self.assertEqual(item["actual_expenditure_amount"], "5000000")
        self.assertEqual(item["difference_amount"], "10000000")
        self.assertEqual(item["project_id"], project.id)

        updated = self.client.post(
            f"/api/app/report-gen/projects/{project.id}/lifecycle/financial-projections/{item['id']}/",
            data={
                "as_on_date": "01/10/2026",
                "assumed_expenditure_amount": "20000000",
                "actual_expenditure_amount": "",
                "difference_amount": "20000000",
            },
        )
        self.assertEqual(updated.status_code, 200, updated.content)
        self.assertEqual(updated.json()["item"]["as_on_date"], "01/10/2026")
        self.assertEqual(updated.json()["item"]["assumed_expenditure_amount"], "20000000")
        self.assertEqual(
            list(
                FinancialProjection.objects.filter(project_id=project.id)
                .order_by("as_on_date")
                .values_list("as_on_date", flat=True)
            ),
            [date(2026, 10, 1)],
        )


@override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)
class ProjectMasterGridTests(TestCase):
    def test_list_uses_latest_lifecycle_row_for_same_project_id(self):
        from datetime import date

        from authentication.models import User
        from report_gen.models import (AdministrativeApproval, Agency,
                                       PhysicalProgress, ProjectAgreement,
                                       TenderDetail)

        district = District.objects.create(name_en="Master Grid District")
        project = Project.objects.create(
            natural_key="nk-master-grid",
            project_name="Master Grid HWC",
            district=district,
            status="IN_PROGRESS",
        )
        project.project_letter_date = date(2026, 3, 15)
        project.save(update_fields=["project_letter_date"])
        AdministrativeApproval.objects.create(
            project=project,
            amount=Decimal("100000000"),
            approval_date=date(2024, 1, 1),
            remarks="old",
        )
        AdministrativeApproval.objects.create(
            project=project,
            amount=Decimal("225000000"),
            approval_date=date(2026, 6, 1),
            remarks="latest AA",
        )
        agency = Agency.objects.create(name="Grid Agency")
        TenderDetail.objects.create(
            project=project, nit_publish_date=date(2026, 7, 1)
        )
        TenderDetail.objects.create(
            project=project,
            nit_publish_date=date(2026, 8, 1),
            loa_issued="Yes",
        )
        ProjectAgreement.objects.create(
            project=project,
            agency=agency,
            agreement_amount=Decimal("100000000"),
            agreement_date=date(2026, 1, 1),
        )
        ProjectAgreement.objects.create(
            project=project,
            agency=agency,
            agreement_amount=Decimal("274000000"),
            agreement_date=date(2026, 8, 1),
        )
        PhysicalProgress.objects.create(
            project=project,
            report_date=date(2025, 1, 1),
            physical_pct=Decimal("5"),
        )
        PhysicalProgress.objects.create(
            project=project,
            report_date=date(2026, 7, 29),
            physical_pct=Decimal("25"),
            remarks="Column casting",
        )
        user = User.objects.create_user(
            username="master-grid-su",
            email="master-grid-su@example.com",
            password="pass12345",
            role=User.Role.SU,
        )
        self.client.force_login(user)
        response = self.client.get(
            "/api/app/report-gen/project-master/", {"id": project.pk}
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["count"], 1)
        row = payload["projects"][0]
        self.assertEqual(row["id"], project.pk)
        self.assertEqual(row["project_name"], "Master Grid HWC")
        self.assertEqual(row["district"], "Master Grid District")
        self.assertEqual(row["aa_amount"], "22.5")
        self.assertEqual(row["aa_amount_comments"], "latest AA")
        self.assertEqual(row["agency"], "Grid Agency")
        self.assertEqual(row["agreement_amount"], "27.4")
        self.assertEqual(row["physical_pct"], "25%")
        self.assertEqual(row["current_status"], "Column casting")
        self.assertEqual(row["status_label"], "In progress")
        self.assertEqual(row["project_letter_date"], "15/03/2026")

        search = self.client.get(
            "/api/app/report-gen/project-master/", {"q": "15/03/2026"}
        )
        self.assertEqual(search.status_code, 200)
        self.assertTrue(
            any(item["id"] == project.pk for item in search.json()["projects"])
        )

        sorted_rows = self.client.get(
            "/api/app/report-gen/project-master/",
            {"sort": "project_letter_date", "dir": "desc", "id": project.pk},
        )
        self.assertEqual(sorted_rows.status_code, 200)
        self.assertEqual(
            sorted_rows.json()["projects"][0]["project_letter_date"], "15/03/2026"
        )

    def test_fund_requirement_columns_use_financial_projection_by_month(self):
        from authentication.models import User
        from report_gen.master_grid import _amount
        from report_gen.models import FinancialForecast, FinancialProjection, ProjectAgreement
        from report_gen.projections import recalculate_agreement_projection

        district = District.objects.create(name_en="Fund Req District")
        project = Project.objects.create(
            natural_key="nk-fund-req-grid",
            project_name="Fund Req CCB",
            district=district,
            status="IN_PROGRESS",
        )
        agreement = ProjectAgreement.objects.create(
            project=project,
            agreement_amount=Decimal("274000000"),
            agreement_date=date(2025, 9, 1),
            start_date=date(2025, 9, 25),
            duration_months=15,
            completion_date=date(2026, 12, 25),
        )
        self.assertGreater(recalculate_agreement_projection(agreement.id), 0)
        sept = FinancialProjection.objects.get(
            project=project, as_on_date__year=2026, as_on_date__month=9
        )
        self.assertEqual(sept.as_on_date.day, 25)
        self.assertFalse(FinancialForecast.objects.filter(project=project).exists())

        user = User.objects.create_user(
            username="fund-req-grid-su",
            email="fund-req-grid-su@example.com",
            password="pass12345",
            role=User.Role.SU,
        )
        self.client.force_login(user)
        response = self.client.get(
            "/api/app/report-gen/project-master/", {"id": project.pk}
        )
        self.assertEqual(response.status_code, 200)
        row = response.json()["projects"][0]
        self.assertEqual(
            row["fund_requirement_2026_09"],
            _amount(sept.assumed_expenditure_amount),
        )
        dec = FinancialProjection.objects.get(
            project=project, as_on_date__year=2026, as_on_date__month=12
        )
        self.assertEqual(
            row["fund_requirement_2026_12"],
            _amount(dec.assumed_expenditure_amount),
        )
        self.assertNotIn("fund_requirement_2026_06", row)


class MasterReportQueryTests(TestCase):
    def setUp(self):
        from report_gen.models import AdministrativeApproval, PhysicalProgress

        self.district = District.objects.create(name_en="Report Query District")
        self.project = Project.objects.create(
            natural_key="nk-report-query",
            project_name="Report Query HWC",
            district=self.district,
            status="IN_PROGRESS",
            aa_amount_rupees=Decimal("50000000"),
        )
        self.project.project_letter_date = date(2026, 3, 15)
        self.project.save(update_fields=["project_letter_date"])
        AdministrativeApproval.objects.create(
            project=self.project,
            amount=Decimal("80000000"),
            approval_date=date(2024, 1, 1),
        )
        AdministrativeApproval.objects.create(
            project=self.project,
            amount=Decimal("125000000"),
            approval_date=date(2026, 6, 1),
        )
        PhysicalProgress.objects.create(
            project=self.project,
            report_date=date(2025, 1, 1),
            physical_pct=Decimal("10"),
        )
        PhysicalProgress.objects.create(
            project=self.project,
            report_date=date(2026, 7, 1),
            physical_pct=Decimal("40"),
            remarks="Latest physical",
        )

    def test_interactive_rows_use_latest_subset(self):
        from report_gen.interactive import _project_rows

        rows = _project_rows()
        row = next(item for item in rows if item["id"] == self.project.pk)
        self.assertEqual(row["aa_amount"], "12.5")
        self.assertEqual(row["physical_pct"], "40%")
        self.assertEqual(row["project_letter_date"], "15/03/2026")
        self.assertEqual(row["current_status"], "Latest physical")

        earlier = next(
            item
            for item in _project_rows(date(2025, 6, 1))
            if item["id"] == self.project.pk
        )
        self.assertEqual(earlier["physical_pct"], "10%")
        self.assertEqual(earlier["aa_amount"], "12.5")


@override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)
class DashboardStatsTests(TestCase):
    def test_stats_count_project_master_rows(self):
        from authentication.models import User
        from report_gen.models import AdministrativeApproval

        district = District.objects.create(name_en="Stats District")
        project = Project.objects.create(
            natural_key="nk-stats",
            project_name="Stats HWC",
            district=district,
            status="IN_PROGRESS",
        )
        AdministrativeApproval.objects.create(
            project=project,
            amount=Decimal("125000000"),
            approval_date=date(2026, 6, 1),
        )
        user = User.objects.create_user(
            username="stats-su",
            email="stats-su@example.com",
            password="pass12345",
            role=User.Role.SU,
        )
        self.client.force_login(user)
        response = self.client.get("/api/app/report-gen/stats/")
        self.assertEqual(response.status_code, 200, response.content)
        payload = response.json()
        self.assertGreaterEqual(payload["projects"], 1)
        self.assertEqual(payload["status"]["in_progress"], 1)
        row = next(
            item
            for item in payload["district_rows"]
            if item["name"] == "Stats District"
        )
        self.assertEqual(row["projects"], 1)
        self.assertEqual(row["in_progress"], 1)
        self.assertEqual(row["aa_cr"], "12.50")


@override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)
class ProjectMasterCrudTests(TestCase):
    def setUp(self):
        from authentication.models import User

        self.district = District.objects.create(name_en="Master CRUD District")
        self.user = User.objects.create_user(
            username="master-crud-su",
            email="master-crud-su@example.com",
            password="pass12345",
            role=User.Role.SU,
        )
        self.client.force_login(self.user)

    def test_create_update_and_delete_project_master(self):
        created = self.client.post(
            "/api/app/report-gen/project-master/create/",
            {
                "district": "Master CRUD District",
                "project_name": "New Master HWC",
                "location": "Sadar",
                "status": "NOT_STARTED",
                "project_letter_num": "PLN-NEW",
                "project_letter_date": "2026-04-01",
                "ward_no": "12",
            },
            content_type="application/json",
        )
        self.assertEqual(created.status_code, 201, created.content)
        row = created.json()["project"]
        project_id = row["id"]
        self.assertEqual(row["project_name"], "New Master HWC")
        self.assertEqual(row["district"], "Master CRUD District")
        self.assertEqual(row["location"], "Sadar")
        self.assertEqual(row["project_letter_num"], "PLN-NEW")
        self.assertEqual(row["project_letter_date"], "01/04/2026")
        self.assertEqual(row["ward_no"], "12")
        created = Project.objects.get(pk=project_id)
        self.assertEqual(created.project_letter_date.isoformat(), "2026-04-01")
        self.assertEqual(created.ward_no, "12")
        self.assertEqual(created.project_name, "New Master HWC")

        updated = self.client.post(
            f"/api/app/report-gen/project-master/{project_id}/",
            {
                "district": "Master CRUD District",
                "project_name": "Renamed Master HWC",
                "location": "Sadar",
                "status": "IN_PROGRESS",
                "project_letter_num": "PLN-NEW",
                "project_letter_date": "2026-05-02",
                "ward_no": "15",
            },
            content_type="application/json",
        )
        self.assertEqual(updated.status_code, 200, updated.content)
        self.assertEqual(
            updated.json()["project"]["project_name"], "Renamed Master HWC"
        )
        self.assertEqual(updated.json()["project"]["status_label"], "In progress")
        self.assertEqual(updated.json()["project"]["project_letter_date"], "02/05/2026")
        self.assertEqual(updated.json()["project"]["ward_no"], "15")
        self.assertEqual(
            Project.objects.get(pk=project_id).project_name, "Renamed Master HWC"
        )

        denied = self.client.post(
            f"/api/app/report-gen/project-master/{project_id}/delete/",
            {},
            content_type="application/json",
        )
        self.assertEqual(denied.status_code, 400)

        removed = self.client.post(
            f"/api/app/report-gen/project-master/{project_id}/delete/",
            {"confirm": "DELETE"},
            content_type="application/json",
        )
        self.assertEqual(removed.status_code, 200, removed.content)
        self.assertFalse(Project.objects.filter(pk=project_id).exists())


class FileStoragePathTests(SimpleTestCase):
    def test_keys_follow_bmsicl_media_tree(self):
        from utility.file_storage import (agency_order_upload, bills_upload,
                                          dpr_upload, import_upload,
                                          physical_progress_upload,
                                          planning_upload, profile_pic_upload,
                                          run_upload, tender_upload)

        project = type("P", (), {"project_id": 1842})()
        self.assertRegex(
            planning_upload(project, "ppr.pdf"),
            r"^projects/proj_1842/planning/[0-9a-f]{32}\.pdf$",
        )
        self.assertRegex(
            dpr_upload(project, "Detailed Project Report.PDF"),
            r"^projects/proj_1842/dpr/[0-9a-f]{32}\.pdf$",
        )
        self.assertRegex(
            tender_upload(project, "loa.pdf"),
            r"^projects/proj_1842/tender/[0-9a-f]{32}\.pdf$",
        )
        self.assertRegex(
            physical_progress_upload(project, "site.JPEG"),
            r"^projects/proj_1842/physical_progress/[0-9a-f]{32}\.jpg$",
        )
        self.assertRegex(
            bills_upload(project, "ra-bill.pdf"),
            r"^projects/proj_1842/bills/[0-9a-f]{32}\.pdf$",
        )
        unassigned = type("F", (), {"project_id": None, "project": None})()
        self.assertRegex(
            bills_upload(unassigned, "group.pdf"),
            r"^projects/proj_unassigned/bills/[0-9a-f]{32}\.pdf$",
        )
        agency = type("A", (), {"agency_id": 9})()
        self.assertRegex(
            agency_order_upload(agency, "blacklist.pdf"),
            r"^agencies/9/orders/[0-9a-f]{32}\.pdf$",
        )
        self.assertRegex(
            profile_pic_upload(None, "me.png"),
            r"^profile_pics/[0-9a-f]{32}\.png$",
        )
        self.assertRegex(
            import_upload(None, "district.xlsx"),
            r"^imports/[0-9a-f]{32}\.xlsx$",
        )
        self.assertRegex(
            run_upload(None, "R4.xlsx"),
            r"^runs/[0-9a-f]{32}\.xlsx$",
        )
