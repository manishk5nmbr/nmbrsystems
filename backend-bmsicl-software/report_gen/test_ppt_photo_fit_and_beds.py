"""Whole-photo fitting, the Number of Beds indicator, and clean (unstamped) photo uploads."""

import tempfile
from decimal import Decimal
from io import BytesIO
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from PIL import Image
from pptx import Presentation
from pptx.util import Emu

from report_gen import presentations
from report_gen.models import District, FactType, Project, UnitMaster
from report_gen.pptx_design import REVIEW_TEMPLATE
from report_gen.presentations import _add_picture_fit, fit_inside
from report_gen.schema_models import PhysicalProgressPhoto, ProjectKeyFact
from report_gen.test_presentation_design import (_deck, _kpi_slide, _preview,
                                                 _project, _settings, _table)


def _stream(size, color="blue"):
    stream = BytesIO()
    Image.new("RGB", size, color).save(stream, format="JPEG")
    stream.seek(0)
    return stream


class FitInsideTests(SimpleTestCase):
    def test_a_wide_image_is_limited_by_the_box_width(self):
        self.assertEqual(fit_inside(4000, 2000, 6, 5), (6, 3))

    def test_a_tall_image_is_limited_by_the_box_height(self):
        self.assertEqual(fit_inside(2000, 4000, 6, 5), (2.5, 5))

    def test_an_image_with_the_boxs_shape_fills_it(self):
        self.assertEqual(fit_inside(600, 500, 6, 5), (6, 5))

    def test_a_small_image_is_scaled_up_to_the_box(self):
        self.assertEqual(fit_inside(60, 40, 6, 4), (6, 4))

    def test_a_zero_sized_image_falls_back_to_the_box(self):
        self.assertEqual(fit_inside(0, 0, 6, 5), (6, 5))


class AddPictureFitTests(SimpleTestCase):
    BOX = (1.0, 2.0, 5.0, 4.0)

    def _placed(self, size):
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        return _add_picture_fit(slide, _stream(size), *self.BOX)

    def _assert_whole_inside_and_centred(self, picture, size):
        left, top, width, height = self.BOX
        self.assertEqual(
            (picture.crop_left, picture.crop_right, picture.crop_top, picture.crop_bottom),
            (0, 0, 0, 0),
        )
        self.assertAlmostEqual(picture.width / picture.height, size[0] / size[1], places=2)
        pic_left, pic_top = Emu(picture.left).inches, Emu(picture.top).inches
        pic_width, pic_height = Emu(picture.width).inches, Emu(picture.height).inches
        self.assertGreaterEqual(pic_left, left - 0.001)
        self.assertGreaterEqual(pic_top, top - 0.001)
        self.assertLessEqual(pic_left + pic_width, left + width + 0.001)
        self.assertLessEqual(pic_top + pic_height, top + height + 0.001)
        self.assertAlmostEqual(pic_left + pic_width / 2, left + width / 2, places=2)
        self.assertAlmostEqual(pic_top + pic_height / 2, top + height / 2, places=2)

    def test_a_landscape_photo_is_whole_and_centred(self):
        picture = self._placed((1600, 600))
        self._assert_whole_inside_and_centred(picture, (1600, 600))
        self.assertAlmostEqual(Emu(picture.width).inches, self.BOX[2], places=2)

    def test_a_portrait_photo_is_whole_and_centred(self):
        picture = self._placed((600, 1600))
        self._assert_whole_inside_and_centred(picture, (600, 1600))
        self.assertAlmostEqual(Emu(picture.height).inches, self.BOX[3], places=2)

    def test_a_photo_with_the_boxs_shape_fills_it_exactly(self):
        picture = self._placed((500, 400))
        self._assert_whole_inside_and_centred(picture, (500, 400))
        self.assertAlmostEqual(Emu(picture.width).inches, self.BOX[2], places=2)
        self.assertAlmostEqual(Emu(picture.height).inches, self.BOX[3], places=2)

    def test_the_review_photo_slide_shows_a_wide_photo_whole(self):
        photos = {1: {"id": 7, "project_id": 1}}
        preview = _preview([_project(0)], _settings(_kpi_slide()), photos=photos)
        with mock.patch.object(presentations, "_photo_stream", return_value=_stream((1600, 400))):
            slide = _deck(preview).slides[0]
        picture = next(s for s in slide.shapes if s.shape_type == 13)
        self.assertEqual((picture.crop_left, picture.crop_right), (0, 0))
        self.assertAlmostEqual(picture.width / picture.height, 4, places=2)


def _beds_slide(*extra):
    return {
        **_kpi_slide(),
        "kpi_left": [*extra, *REVIEW_TEMPLATE["kpi_left"]],
        "kpi_right": REVIEW_TEMPLATE["kpi_right"],
    }


class BedsIndicatorTests(SimpleTestCase):
    def _preview(self, counts, *extra):
        with mock.patch.object(presentations, "_bed_counts", return_value=counts):
            return _preview([_project(0)], _settings(_beds_slide(*extra)))

    def test_it_is_offered_in_the_indicator_list_after_all_existing_ones(self):
        keys = [key for key, _label, _kind in presentations.KPI_FIELDS]
        self.assertEqual(keys[-1], "number_of_beds")
        self.assertEqual(keys.count("number_of_beds"), 1)
        self.assertIn(
            ("number_of_beds", "Number of Beds", "text"), presentations.KPI_FIELDS
        )

    def test_it_is_not_selected_by_default(self):
        self.assertNotIn("number_of_beds", REVIEW_TEMPLATE["kpi_left"])
        self.assertNotIn("number_of_beds", REVIEW_TEMPLATE["kpi_right"])
        self.assertNotIn("number_of_beds", presentations.DEFAULT_KPI_LEFT)
        self.assertNotIn("number_of_beds", presentations.DEFAULT_KPI_RIGHT)
        # The page's defaults are the first 14 fields by position; the new one is far past them.
        keys = [key for key, _label, _kind in presentations.KPI_FIELDS]
        self.assertGreater(keys.index("number_of_beds"), 14)

    def test_existing_indicators_keep_their_order_and_labels(self):
        keys = [key for key, _label, _kind in presentations.KPI_FIELDS]
        self.assertEqual(keys[:6], [
            "district", "constituency", "subdivision", "block", "panchayat", "ward_no",
        ])
        self.assertEqual(keys[-7:-1], [
            "aa_with_date", "estimate_nit", "eot_granted",
            "design_consultant", "supervision_consultant", "fund_requirement",
        ])

    def test_unselected_beds_do_not_appear_and_are_not_looked_up(self):
        with mock.patch.object(presentations, "_bed_counts") as lookup:
            preview = _preview([_project(0)], _settings(_kpi_slide()))
        lookup.assert_not_called()
        labels = [row[0] for row in (*preview["slides"][0]["left"], *preview["slides"][0]["right"])]
        self.assertNotIn("Number of Beds", labels)

    def test_selected_beds_show_in_the_preview_and_the_downloaded_ppt(self):
        preview = self._preview({1: "120 Beds"}, "number_of_beds")
        self.assertIn(["Number of Beds", "120 Beds"], preview["slides"][0]["left"])
        slide = _deck(preview).slides[0]
        cells = [
            (table.cell(row, 0).text, table.cell(row, 1).text)
            for table in (_table(slide, 0).table, _table(slide, 1).table)
            for row in range(len(table.rows))
        ]
        self.assertIn(("Number of Beds", "120 Beds"), cells)

    def test_a_project_without_a_bed_count_shows_the_blank_marker(self):
        preview = self._preview({}, "number_of_beds")
        row = next(r for r in preview["slides"][0]["left"] if r[0] == "Number of Beds")
        self.assertIn(row[1], ("", "-", "–", "—"))
        self.assertNotIn("None", row[1])
        _deck(preview)  # still renders


class BedCountTests(TestCase):
    def setUp(self):
        district = District.objects.create(name_en="Patna")
        self.first = Project.objects.create(project_name="A", natural_key="nk-a", district=district)
        self.second = Project.objects.create(project_name="B", natural_key="nk-b", district=district)
        self.third = Project.objects.create(project_name="C", natural_key="nk-c", district=district)
        self.beds_type, _ = FactType.objects.get_or_create(name="Number of Beds")
        self.beds_unit, _ = UnitMaster.objects.get_or_create(name="Beds")

    def _fact(self, project, fact_type, value, unit=None):
        return ProjectKeyFact.objects.create(
            project=project, fact_type=fact_type, value=value, unit=unit
        )

    def test_value_and_unit_are_joined_without_trailing_zeros(self):
        self._fact(self.first, self.beds_type, Decimal("120.000"), self.beds_unit)
        self.assertEqual(presentations._bed_counts([self.first.id]), {self.first.id: "120 Beds"})

    def test_a_fractional_value_keeps_its_decimals(self):
        self._fact(self.first, self.beds_type, Decimal("12.500"), self.beds_unit)
        self.assertEqual(presentations._bed_counts([self.first.id])[self.first.id], "12.5 Beds")

    def test_a_missing_unit_leaves_just_the_number(self):
        self._fact(self.first, self.beds_type, Decimal("30.000"))
        self.assertEqual(presentations._bed_counts([self.first.id])[self.first.id], "30")

    def test_other_facts_empty_values_and_other_projects_are_ignored(self):
        area, _ = FactType.objects.get_or_create(name="Total Area")
        self._fact(self.first, area, Decimal("500"))
        self._fact(self.second, self.beds_type, None, self.beds_unit)
        self._fact(self.third, self.beds_type, Decimal("10"), self.beds_unit)
        self.assertEqual(presentations._bed_counts([self.first.id, self.second.id]), {})

    def test_many_projects_are_read_in_one_query(self):
        self._fact(self.first, self.beds_type, Decimal("100"), self.beds_unit)
        self._fact(self.second, self.beds_type, Decimal("50"), self.beds_unit)
        ids = [self.first.id, self.second.id, self.third.id]
        with CaptureQueriesContext(connection) as queries:
            counts = presentations._bed_counts(ids)
        self.assertEqual(len(queries), 1)
        self.assertEqual(counts, {self.first.id: "100 Beds", self.second.id: "50 Beds"})

    def test_extras_attach_the_count_only_when_asked_for(self):
        self._fact(self.first, self.beds_type, Decimal("120"), self.beds_unit)
        rows = [{"id": self.first.id}, {"id": self.second.id}]
        with_beds = presentations._with_kpi_extras(rows, ["number_of_beds"])
        self.assertEqual([row["number_of_beds"] for row in with_beds], ["120 Beds", ""])
        self.assertIs(presentations._with_kpi_extras(rows, ["district"]), rows)


class CleanPhotoUploadTests(TestCase):
    """The server keeps the uploaded file as sent (the browser no longer stamps it) with its
    location metadata beside it."""

    def setUp(self):
        from authentication.access import ensure_access
        from authentication.models import User

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.enterContext(override_settings(MEDIA_ROOT=folder.name))
        district = District.objects.create(name_en="Upload District")
        self.project = Project.objects.create(
            project_name="Upload HWC", natural_key="nk-upload", district=district
        )
        self.editor = User.objects.create_user(
            username="upload-editor", email="upload-editor@example.com",
            password="pass12345", role=User.Role.EDITOR,
        )
        ensure_access(self.editor).districts.add(district)
        self.client.force_login(self.editor)
        self.base = f"/api/app/report-gen/projects/{self.project.id}/lifecycle/physical-progress/"

    def test_the_stored_photo_is_the_uploaded_file_and_metadata_is_saved(self):
        created = self.client.post(
            self.base, data={"report_date": "2026-09-15", "physical_pct": "10"}
        )
        self.assertEqual(created.status_code, 201)
        row_id = created.json()["item"]["id"]
        pixels = Image.effect_noise((64, 48), 80).convert("RGB")
        stream = BytesIO()
        pixels.save(stream, format="JPEG")
        original = stream.getvalue()
        uploaded = self.client.post(
            f"{self.base}{row_id}/photos/",
            data={
                "latitude": "25.5940950",
                "longitude": "85.1375645",
                "address": "Patna, Bihar, India",
                "file": SimpleUploadedFile("site.jpg", original, content_type="image/jpeg"),
            },
        )
        self.assertEqual(uploaded.status_code, 201)
        stored = PhysicalProgressPhoto.objects.get(progress_id=row_id)
        with stored.image.open("rb") as handle:
            self.assertEqual(handle.read(), original)
        self.assertEqual(
            (str(stored.latitude), str(stored.longitude), stored.address, stored.original_name),
            ("25.5940950", "85.1375645", "Patna, Bihar, India", "site.jpg"),
        )
