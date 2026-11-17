import os
import tempfile
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image
from pptx import Presentation
from pptx.util import Emu

from report_gen.models import District, PhysicalWorkType, Project
from report_gen.schema_models import (PhysicalProgressDetails,
                                      PhysicalProgressImage)

# Keep the debug toolbar out of test responses (its URLs are not mounted under test).
NO_TOOLBAR = {"SHOW_TOOLBAR_CALLBACK": lambda request: False}
PICTURE = 13  # MSO_SHAPE_TYPE.PICTURE


def _photo_upload(name, size, color, gps=False):
    """Synthetic JPEG; ``gps`` adds an EXIF GPS block like a geo-tagged phone photo."""
    image = Image.new("RGB", size, color)
    out = BytesIO()
    if gps:
        exif = Image.Exif()
        gps_ifd = exif.get_ifd(0x8825)
        gps_ifd[1], gps_ifd[3] = "N", "E"
        image.save(out, format="JPEG", exif=exif)
    else:
        image.save(out, format="JPEG")
    return SimpleUploadedFile(name, out.getvalue(), content_type="image/jpeg")


def _title_of(slide):
    return next(
        s for s in slide.shapes if s.has_text_frame and s.text_frame.text
    ).text_frame.text


@override_settings(DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR)
class PhysicalProgressBlocksExportTests(TestCase):
    def setUp(self):
        from authentication.models import User

        district = District.objects.create(name_en="Blocks District")
        self.project = Project.objects.create(
            project_name="Blocks HWC", natural_key="nk-blocks-hwc", district=district
        )
        self.su = User.objects.create_user(
            username="blocks-su",
            email="blocks-su@example.com",
            password="pass12345",
            role=User.Role.SU,
        )
        self.url = (
            f"/api/app/report-gen/projects/{self.project.id}"
            "/lifecycle/physical-progress-work/export-blocks/"
        )

    def _add_progress(self, block_name, work_type, percent):
        work, _ = PhysicalWorkType.objects.get_or_create(name=work_type)
        return PhysicalProgressDetails.objects.create(
            project=self.project,
            report_date=date(2026, 5, 10),
            block_name=block_name,
            work_type=work,
            progress_percent=Decimal(percent),
            progress_remarks=f"{work_type} remarks",
        )

    def test_warns_when_no_block_records(self):
        self.client.force_login(self.su)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 400)
        self.assertIn("No block progress data found", response.json()["error"])

    def test_record_without_block_name_does_not_count(self):
        self._add_progress("", "Structure", "10")
        self.client.force_login(self.su)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 400)
        self.assertIn("block/building name", response.json()["error"])

    def test_one_slide_per_block(self):
        self._add_progress("Hospital Block", "Structure", "28")
        self._add_progress("Hospital Block", "Brick work", "8")
        self._add_progress("IPD Ward", "Structure", "24")
        self.client.force_login(self.su)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("presentationml", response["Content-Type"])
        self.assertEqual(len(Presentation(BytesIO(response.content)).slides), 2)

    def test_access_and_method_checks_kept(self):
        self._add_progress("Hospital Block", "Structure", "28")
        self.assertIn(self.client.get(self.url).status_code, (302, 401, 403))
        self.client.force_login(self.su)
        self.assertEqual(self.client.post(self.url).status_code, 405)


@override_settings(DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR)
class BlockSlideLayoutTests(TestCase):
    """Checks the generated slide against the reference block design."""

    SCOPES = [
        "Structure",
        "Brick work",
        "Plastering",
        "Electrical work",
        "Plumbing",
        "Flooring",
        "Fire fighting",
        "HVAC",
        "Painting",
    ]

    def setUp(self):
        from authentication.models import User

        self._media = tempfile.TemporaryDirectory()
        self.addCleanup(self._media.cleanup)
        media = override_settings(MEDIA_ROOT=self._media.name)
        media.enable()
        self.addCleanup(media.disable)
        district = District.objects.create(name_en="Layout District")
        self.project = Project.objects.create(
            project_name="Layout HWC", natural_key="nk-layout-hwc", district=district
        )
        self.su = User.objects.create_user(
            username="layout-su",
            email="layout-su@example.com",
            password="pass12345",
            role=User.Role.SU,
        )
        self.url = (
            f"/api/app/report-gen/projects/{self.project.id}"
            "/lifecycle/physical-progress-work/export-blocks/"
        )

    def _record(self, block, work_type, percent, remarks="", photos=()):
        work, _ = PhysicalWorkType.objects.get_or_create(name=work_type)
        row = PhysicalProgressDetails.objects.create(
            project=self.project,
            report_date=date(2026, 5, 10),
            block_name=block,
            work_type=work,
            progress_percent=Decimal(percent),
            progress_remarks=remarks,
        )
        for upload in photos:
            PhysicalProgressImage.objects.create(
                progress=row, image=upload, original_name=upload.name
            )
        return row

    def _deck(self):
        self.client.force_login(self.su)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.content[:300])
        out = os.environ.get("BLOCKS_PPT_OUT")
        if out:  # optional: keep the file for a visual check in PowerPoint
            Path(out).write_bytes(response.content)
        return Presentation(BytesIO(response.content))

    def _build(self):
        site = Path(os.environ.get("BLOCKS_TEST_PHOTO_DIR", "-"))
        if (site / "1.jpg").exists():
            first = SimpleUploadedFile("1.jpg", (site / "1.jpg").read_bytes(), "image/jpeg")
            second = SimpleUploadedFile("2.jpg", (site / "2.jpg").read_bytes(), "image/jpeg")
        else:
            first = _photo_upload("site.jpg", (1600, 900), "#6D8FB5")
            second = _photo_upload("gps.jpg", (900, 1600), "#8A9B6E", gps=True)
        self._record(
            "Hospital Block",
            "Structure",
            "28",
            "First floor slab concreting Completed. Column above 2nd floor Concreting "
            "work is in progress. Brick work also in progress.",
            photos=[first, second],
        )
        self._record("Hospital Block", "Brick work", "8", "Ground floor brickwork in progress.")
        self._record(
            "Hospital Block", "Plastering", "2", "60% of the Basement R.C.C wall plastering completed."
        )
        self._record(
            "IPD Ward",
            "Structure",
            "24",
            "G.F roof slab RCC Completed & First Floor roof slab 30 % RCC Completed & "
            "Balance area shuttering & Reinf. 90 % completed .",
        )

    def test_slide_structure_matches_reference(self):
        self._build()
        deck = self._deck()
        self.assertEqual(len(deck.slides), 2)
        slide_w, slide_h = deck.slide_width, deck.slide_height
        by_title = {}
        for slide in deck.slides:
            title = next(s for s in slide.shapes if s.has_text_frame and s.text_frame.text)
            by_title[title.text_frame.text] = slide
            run = title.text_frame.paragraphs[0].runs[0]
            self.assertTrue(run.font.bold)
            self.assertEqual(str(run.font.color.rgb), "3465B2")
            self.assertEqual(title.text_frame.paragraphs[0].alignment, 2)  # centred
            self.assertLess(title.top, Emu(914400))
            for shape in slide.shapes:  # everything stays on the slide
                self.assertGreaterEqual(shape.left, 0)
                self.assertGreaterEqual(shape.top, 0)
                self.assertLessEqual(shape.left + shape.width, slide_w + 10)
                self.assertLessEqual(shape.top + shape.height, slide_h + 10)
        self.assertEqual(set(by_title), {"Hospital Block", "IPD Ward"})

        hospital = by_title["Hospital Block"]
        table_shape = next(s for s in hospital.shapes if s.has_table)
        table = table_shape.table
        self.assertEqual((len(table.rows), len(table.columns)), (10, 4))
        self.assertEqual(
            [c.text for c in table.rows[0].cells],
            ["Sl. No.", "Work Scope", "Status", "Percentage Completion"],
        )
        self.assertEqual([table.cell(i, 1).text for i in range(1, 10)], self.SCOPES)
        self.assertEqual(
            [table.cell(i, 0).text for i in range(1, 10)], [str(i) for i in range(1, 10)]
        )
        # Actual progress where saved; 0% and blank status where not.
        self.assertEqual(table.cell(1, 3).text, "28%")
        self.assertIn("First floor slab", table.cell(1, 2).text)
        self.assertEqual(table.cell(2, 3).text, "8%")
        self.assertEqual(table.cell(3, 3).text, "2%")
        for row in range(4, 10):
            self.assertEqual(table.cell(row, 3).text, "0%")
            self.assertEqual(table.cell(row, 2).text, "")
        # Header fill and alternating pale row fills.
        self.assertEqual(str(table.cell(0, 0).fill.fore_color.rgb), "4472C4")
        fills = [str(table.cell(i, 1).fill.fore_color.rgb) for i in range(1, 10)]
        self.assertEqual(fills, ["CFD5EA", "E9EBF5"] * 4 + ["CFD5EA"])
        # Photos on the left, stacked; table on the right; nothing overlaps.
        pictures = [s for s in hospital.shapes if s.shape_type == PICTURE]
        self.assertEqual(len(pictures), 2)
        for picture in pictures:
            self.assertLessEqual(picture.left + picture.width, table_shape.left)
        self.assertLess(pictures[0].top + pictures[0].height, pictures[1].top)
        self.assertLessEqual(table_shape.top + table_shape.height, slide_h)

        ipd = by_title["IPD Ward"]
        self.assertEqual(len([s for s in ipd.shapes if s.shape_type == PICTURE]), 0)
        ipd_table = next(s for s in ipd.shapes if s.has_table).table
        self.assertEqual(ipd_table.cell(1, 3).text, "24%")
        self.assertEqual(ipd_table.cell(9, 3).text, "0%")

    def test_photos_are_shown_whole_not_cropped_or_stretched(self):
        self._build()
        deck = self._deck()
        hospital = next(s for s in deck.slides if _title_of(s) == "Hospital Block")
        pictures = [s for s in hospital.shapes if s.shape_type == PICTURE]
        self.assertEqual(len(pictures), 2)
        for picture in pictures:
            self.assertEqual(
                (picture.crop_left, picture.crop_right, picture.crop_top, picture.crop_bottom),
                (0, 0, 0, 0),
            )
            source_w, source_h = picture.image.size
            self.assertAlmostEqual(
                source_w / source_h, picture.width / picture.height, places=2
            )

    def test_gps_tagged_photo_is_preferred_as_second(self):
        plain = _photo_upload("a.jpg", (1600, 900), "#6D8FB5")
        also_plain = _photo_upload("b.jpg", (1600, 900), "#112233")
        tagged = _photo_upload("c.jpg", (1600, 900), "#8A9B6E", gps=True)
        self._record("Geo Block", "Structure", "10", "x", photos=[plain, also_plain, tagged])
        deck = self._deck()
        pictures = [s for s in deck.slides[0].shapes if s.shape_type == PICTURE]
        self.assertEqual(len(pictures), 2)
        # Second slot holds the geo-tagged (green) photo, not the second upload.
        second = Image.open(BytesIO(pictures[1].image.blob)).convert("RGB")
        self.assertGreater(second.getpixel((10, 10))[1], second.getpixel((10, 10))[2])

    def test_single_photo_is_whole_and_centred_in_left_column(self):
        self._record(
            "Solo Block", "Structure", "10", "x",
            photos=[_photo_upload("only.jpg", (1200, 800), "#445566")],
        )
        deck = self._deck()
        pictures = [s for s in deck.slides[0].shapes if s.shape_type == PICTURE]
        self.assertEqual(len(pictures), 1)
        picture = pictures[0]
        self.assertEqual((picture.crop_left, picture.crop_right), (0, 0))
        self.assertEqual((picture.crop_top, picture.crop_bottom), (0, 0))
        # A 3:2 photo fills the column's width (5.04 in) and is centred in its height.
        self.assertAlmostEqual(Emu(picture.width).inches, 5.04, places=2)
        self.assertAlmostEqual(picture.width / picture.height, 1200 / 800, places=2)
        self.assertAlmostEqual(
            Emu(picture.top + picture.height / 2).inches, (0.80 + 6.45) / 2, places=2
        )

    def test_long_remarks_stay_inside_slide(self):
        long_text = "Work in progress at the site, " * 40
        for scope in self.SCOPES:
            self._record("Long Block", scope, "50", long_text)
        deck = self._deck()
        table_shape = next(s for s in deck.slides[0].shapes if s.has_table)
        self.assertLessEqual(table_shape.top + table_shape.height, deck.slide_height)

    def test_unreadable_photo_does_not_break_export(self):
        bad = SimpleUploadedFile("bad.jpg", b"not an image", "image/jpeg")
        self._record("Bad Photo Block", "Structure", "10", "x", photos=[bad])
        deck = self._deck()
        self.assertEqual(len(deck.slides), 1)
        self.assertEqual(len([s for s in deck.slides[0].shapes if s.shape_type == PICTURE]), 0)

    def test_presentations_tab_export_matches_project_export(self):
        self._build()
        project_deck = self._deck()
        response = self.client.post(
            "/api/app/report-gen/presentations/export/",
            data={"export_mode": "blocks", "template": "custom_deck", "setup_filters": {}},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content[:300])
        tab_deck = Presentation(BytesIO(response.content))

        def describe(deck):
            out = []
            for slide in deck.slides:
                shapes = []
                for shape in slide.shapes:
                    cells = (
                        [[c.text for c in row.cells] for row in shape.table.rows]
                        if shape.has_table
                        else None
                    )
                    text = shape.text_frame.text if shape.has_text_frame else None
                    shapes.append(
                        (shape.shape_type, shape.left, shape.top, shape.width, shape.height, text, cells)
                    )
                out.append(shapes)
            return out

        self.assertEqual(describe(project_deck), describe(tab_deck))
