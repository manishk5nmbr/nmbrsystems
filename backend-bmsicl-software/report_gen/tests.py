from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import NamedTemporaryFile

from django.test import SimpleTestCase, TestCase
from openpyxl import Workbook

from report_gen.models import (Agency, Block, Constituency, Contract, District,
                               FacilityType, FinancialForecast, FinancialReport,
                               ImportIssue, Project, Scheme)
from report_gen.official_geo import suggest_block, suggest_constituency
from report_gen.parser import parse_district_wise
from report_gen.services import (apply_import_batch, create_import_batch,
                                 get_or_create_district, get_or_create_scheme,
                                 remap_import_batch, resolve_district,
                                 seed_reference_data)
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
        self.assertEqual(
            contract.agreement_amount_comments, "Work allotted in package"
        )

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

    def test_current_status_not_started_sets_project_status(self):
        from report_gen.models import ProjectStatus
        from report_gen.views import apply_project_field

        project = Project.objects.create(
            project_name="HWC", natural_key="nk-save-ns"
        )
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
        self.assertEqual(infer_status("Land not available, work not started"), "LAND_ISSUE")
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

    def test_parse_date_reads_embedded_and_named_dates(self):
        from report_gen.parser import parse_date

        self.assertEqual(parse_date("17-12-2026 (tentative)"), date(2026, 12, 17))
        self.assertEqual(parse_date("Completed on 31/03/2025"), date(2025, 3, 31))
        self.assertEqual(parse_date("05.12.2024"), date(2024, 12, 5))
        self.assertEqual(parse_date("Dec 2026"), date(2026, 12, 1))
        self.assertIsNone(parse_date("Not yet started"))
        self.assertIsNone(parse_date("NA"))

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

        with NamedTemporaryFile(suffix=".xlsx") as tmp:
            Path(tmp.name).write_bytes(build_import_template_bytes())
            parsed = parse_district_wise(tmp.name)
            batch = create_import_batch(
                path=Path(tmp.name),
                as_on_date=date(2026, 9, 7),
                user=None,
                parsed_rows=parsed,
            )
            result = apply_import_batch(batch)

        self.assertEqual(len(parsed), 1)
        row = parsed[0]
        self.assertEqual(row.project_name, "Sample APHC (replace this row)")
        self.assertEqual(row.project_group_raw, "APHC")
        self.assertEqual(row.sanction_raw, "SAMPLE/AA/001")
        self.assertEqual(row.nit_publish_comment, "Published on website")
        self.assertEqual(row.loa_issued_note, "Yes")
        self.assertEqual(row.duration_months_raw, "18")
        self.assertEqual(result["created"], 1)
        project = Project.objects.get()
        self.assertEqual(project.project_group_name, "APHC")
        self.assertEqual(project.project_letter_num, "SAMPLE/AA/001")
        self.assertEqual(project.nit_publish_comment, "Published on website")
        self.assertEqual(project.loa_issued_note, "Yes")
        self.assertEqual(project.duration_tentative_raw, "18")
        self.assertEqual(str(project.aa_amount_revision_date), "2025-06-15")
        self.assertEqual(row.aa_amount_comments, "Sanctioned for APHC building")
        self.assertEqual(project.aa_amount_comments, "Sanctioned for APHC building")
        self.assertTrue(
            Agency.objects.filter(name="Sample Construction Pvt. Ltd.").exists()
        )
        contract = project.contracts.get()
        self.assertEqual(contract.agency_notes, "Selected after re-tender")
        self.assertEqual(contract.agreement_amount_comments, "Work allotted in package")
        self.assertEqual(row.agency_notes, "Selected after re-tender")
        self.assertEqual(row.agreement_amount_comments, "Work allotted in package")
        self.assertEqual(str(row.bill_submitted_date_raw), "2026-09-01")
        report = FinancialReport.objects.get(project=project)
        self.assertEqual(str(report.bill_submitted_date), "2026-09-01")
        self.assertEqual(str(report.bill_date), "2026-08-20")
        self.assertEqual(str(report.bill_reimbursed_date), "2026-09-15")
        self.assertEqual(report.bill_amount_hq_rupees, Decimal("4500000.00"))
        self.assertEqual(report.remarks, "Bill at HQ")
        forecast = FinancialForecast.objects.get(project=project)
        self.assertEqual(str(forecast.fund_required_month), "2026-09-01")
        self.assertEqual(str(forecast.expenditure_as_of_month), "2026-09-01")
        self.assertEqual(forecast.fund_requirement_rupees, Decimal("11000000.00"))
        self.assertEqual(forecast.expenditure_rupees, Decimal("9000000.00"))
        self.assertEqual(forecast.remarks, "Fund needed this month")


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

    def test_as_on_date_uses_latest_progression(self):
        from report_gen.abstract import build_abstract_preview
        from report_gen.models import ProjectProgression, ProjectStatus

        project = Project.objects.get(natural_key="abs-2")
        ProjectProgression.objects.create(
            project=project,
            report_date=date(2026, 6, 1),
            status=ProjectStatus.COMPLETED,
        )
        before = build_abstract_preview(date(2026, 5, 1))
        after = build_abstract_preview(date(2026, 9, 7))
        hwc_before = next(
            row
            for row in before["rows"]
            if row["sheet_code"] == "PROJECTS" and row["name"] == "HWC"
        )
        hwc_after = next(
            row
            for row in after["rows"]
            if row["sheet_code"] == "PROJECTS" and row["name"] == "HWC"
        )
        self.assertEqual(hwc_before["progress"], 1)
        self.assertEqual(hwc_before["complete"], 0)
        self.assertEqual(hwc_after["complete"], 1)
        self.assertEqual(hwc_after["progress"], 0)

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
        self.assertEqual(
            mapped.get("Bill Amount Submitted in (HQ)"), "bill_amount_hq"
        )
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
        self.assertEqual(groups["expenditure"], "financial_forecast")
        self.assertEqual(groups["fund_requirement"], "financial_forecast")
        self.assertEqual(groups["bill_amount_hq"], "financial_report")
        self.assertEqual(groups["current_status"], "project_report")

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
