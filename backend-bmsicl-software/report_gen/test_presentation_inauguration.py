"""Inauguration photos design: a cover, then one slide per project with two photos side by side
over a Name of Project / A.A. / Status table. Deck tests patch project rows and photos in; the
photo tests use the real photo tables."""

import json
import tempfile
from datetime import date
from io import BytesIO
from types import SimpleNamespace
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from PIL import Image
from pptx import Presentation
from pptx.util import Emu

from report_gen import pptx_inauguration as inauguration
from report_gen import presentations, views
from report_gen.models import District, PhysicalWorkType, Project
from report_gen.pptx_design import REVIEW_KEY
from report_gen.pptx_inauguration import INAUGURATION_KEY, latest_report_photos, photo_boxes
from report_gen.schema_models import (PhysicalProgress, PhysicalProgressDetails,
                                      PhysicalProgressImage, PhysicalProgressPhoto)

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
TITLE = "Photographs of Projects to be Inaugurated on 21-11-2026"
GLANCE_SLIDE = {"id": "glance", "layout": "full_table", "title": "Glance", "sources": [{"type": "live_filters"}]}
SWITCHED_OFF = [{**GLANCE_SLIDE, "enabled": False}]
LONG_NAME = (
    "150 Capacity Ayurvedic College, 200 Bedded Hospital, Hostel and Residence at Rajkiya "
    "Ayodhya Shivkumari Ayurved College and Hospital"
)
PICTURE, SHAPE = 13, 1  # python-pptx shape types


def _project(index, **extra):
    row = {
        "id": index + 1,
        "project_name": "Trauma Centre, Bikaram",
        "district": "Patna",
        "aa_amount": "9.64",
        "physical_pct": "95%",
    }
    row.update(extra)
    return row


def _settings(**extra):
    return {"design_template": INAUGURATION_KEY, "title": TITLE, **extra}


def _preview(projects, settings=None, photo_sets=None):
    with (
        mock.patch.object(presentations, "_filtered_rows", return_value=(projects, {})),
        mock.patch.object(inauguration, "latest_report_photos", return_value=photo_sets or {}),
    ):
        return presentations.build_presentation_preview(
            "custom_deck", "", None, {}, settings or _settings()
        )


def _jpeg_stream(size):
    stream = BytesIO()
    Image.new("RGB", size, "blue").save(stream, format="JPEG")
    stream.seek(0)
    return stream


def _deck(preview, size=(400, 300)):
    with mock.patch.object(
        presentations, "_photo_stream", side_effect=lambda *_args: _jpeg_stream(size)
    ):
        return Presentation(BytesIO(presentations.presentation_pptx_bytes(preview)))


def _table(slide):
    return next(shape for shape in slide.shapes if shape.has_table)


class DeckTests(SimpleTestCase):
    def test_the_design_is_offered_after_the_review_design(self):
        keys = [design["key"] for design in presentations.DESIGN_TEMPLATES]
        self.assertEqual(keys, [REVIEW_KEY, INAUGURATION_KEY])
        options = presentations.normalize_settings(_settings(), "custom_deck")
        self.assertEqual(options["design_template"], INAUGURATION_KEY)

    def test_a_cover_then_one_slide_per_project(self):
        projects = [
            _project(0),
            _project(1, project_name="APHC, Malahipur", district="Begusarai",
                     aa_amount="1.30", physical_pct="100%"),
        ]
        preview = _preview(projects)
        slides = preview["slides"]
        self.assertFalse(preview["too_many"])
        self.assertEqual([slide["type"] for slide in slides], ["cover", "project_photos", "project_photos"])
        self.assertEqual(slides[0]["title"], TITLE)
        self.assertEqual(slides[1]["title"], "Trauma Centre, Bikaram, Patna")
        self.assertEqual(slides[1]["headers"], ["Name of Project", "A.A. (In Cr.)", "Status"])
        self.assertEqual(slides[1]["row"], ["Trauma Centre, Bikaram, Patna", "9.64", "95"])
        self.assertEqual(slides[2]["row"], ["APHC, Malahipur, Begusarai", "1.3", "100"])

    def test_the_step_3_slide_list_is_not_used(self):
        settings = _settings(
            slides=[
                {"id": "glance", "layout": "full_table", "title": "Glance",
                 "sources": [{"type": "live_filters"}]},
                {"id": "thanks", "layout": "thank_you", "title": "Thank You"},
            ]
        )
        slides = _preview([_project(0)], settings)["slides"]
        self.assertEqual([slide["type"] for slide in slides], ["cover", "project_photos"])

    def test_switched_off_slides_do_not_block_the_deck(self):
        # Step 3 hides the slide list for this design, so slides switched off there must not
        # stop it with "Enable at least one slide."
        preview = _preview([_project(0)], _settings(slides=SWITCHED_OFF))
        self.assertFalse(preview["too_many"])
        self.assertEqual([slide["type"] for slide in preview["slides"]], ["cover", "project_photos"])
        # The slide list is kept as it was, for switching back to the review design.
        options = presentations.normalize_settings(_settings(slides=SWITCHED_OFF), "custom_deck")
        self.assertEqual([(slide["id"], slide["enabled"]) for slide in options["slides"]], [("glance", False)])

    def test_a_deck_with_switched_off_slides_can_be_saved(self):
        config = presentations.preset_config_from_payload(
            {"title": "Inauguration 21-11-2026", "settings": _settings(slides=SWITCHED_OFF)}
        )
        self.assertEqual(config["settings"]["design_template"], INAUGURATION_KEY)

    def test_the_review_design_still_needs_an_enabled_slide(self):
        settings = {"design_template": REVIEW_KEY, "title": "Deck", "slides": SWITCHED_OFF}
        with self.assertRaisesMessage(ValueError, "Enable at least one slide."):
            presentations.normalize_settings(settings, "custom_deck")
        with self.assertRaisesMessage(ValueError, "Enable at least one slide."):
            presentations.preset_config_from_payload({"title": "Review", "settings": settings})

    def test_the_cover_has_no_date_line_unless_a_subtitle_is_typed(self):
        self.assertEqual(_preview([_project(0)])["slides"][0]["subtitle"], "")
        typed = _preview([_project(0)], _settings(subtitle="Hon'ble Chief Minister"))
        self.assertEqual(typed["slides"][0]["subtitle"], "Hon'ble Chief Minister")

    def test_aa_keeps_four_decimals_and_status_drops_its_sign(self):
        cases = [("0.4283", "95.5%", "0.4283", "95.5"), ("0.428333", "100%", "0.4283", "100"),
                 ("0.48", "85%", "0.48", "85"), ("", "", "", "")]
        for aa, pct, shown_aa, shown_pct in cases:
            with self.subTest(aa=aa, pct=pct):
                row = _preview([_project(0, aa_amount=aa, physical_pct=pct)])["slides"][1]["row"]
                self.assertEqual(row[1:], [shown_aa, shown_pct])

    def test_long_names_wrap_and_still_fit(self):
        preview = _preview([_project(0, project_name=LONG_NAME)])
        slide = preview["slides"][1]
        fit = slide["fit"]
        self.assertFalse(preview["too_many"])
        self.assertTrue(fit["fits"])
        self.assertEqual(slide["row"][0], f"{LONG_NAME}, Patna")  # nothing shortened
        self.assertGreater(fit["title_height"], inauguration.TITLE_MIN_HEIGHT)  # the title wraps
        self.assertGreaterEqual(fit["photo_height"], 4)
        self.assertLessEqual(fit["table_top"] + sum(fit["row_heights"]), inauguration.TABLE_BOTTOM + 1e-3)

    def test_text_that_cannot_fit_blocks_the_download_and_names_the_project(self):
        name = " ".join([LONG_NAME] * 8)
        preview = _preview([_project(0, project_name=name)])
        self.assertTrue(preview["too_many"])
        self.assertIn("does not fit", preview["message"])
        with self.assertRaises(ValueError):
            presentations.presentation_pptx_bytes(preview)

    def test_more_projects_than_max_projects_block_the_download(self):
        preview = _preview([_project(i) for i in range(81)])
        self.assertTrue(preview["too_many"])
        self.assertIn("81 projects", preview["message"])
        self.assertEqual([slide["type"] for slide in preview["slides"]], ["cover"])
        lower = _preview([_project(i) for i in range(3)], _settings(max_projects=2))
        self.assertIn("raise Max projects", lower["message"])

    def test_each_design_uses_its_own_drawing(self):
        projects = [_project(0)]
        table = {"id": "glance", "layout": "full_table", "sources": [{"type": "live_filters"}]}
        review = _preview(projects, {"design_template": REVIEW_KEY, "title": "Deck", "slides": [table]})
        self.assertEqual([slide["type"] for slide in review["slides"]], ["table"])
        with mock.patch.object(presentations, "render_inauguration") as photos_render:
            presentations.presentation_pptx_bytes(review)
        photos_render.assert_not_called()
        with mock.patch.object(presentations, "render_deck") as review_render:
            _deck(_preview(projects))
        review_render.assert_not_called()


class DrawingTests(SimpleTestCase):
    def _drawn(self, count=0, size=(400, 300), **project):
        photo_sets = {1: [{"id": 10 + n, "project_id": 1} for n in range(count)]}
        preview = _preview([_project(0, **project)], photo_sets=photo_sets)
        return preview["slides"][1], _deck(preview, size).slides[1]

    def _at(self, slide, box):
        left, top, width, height = box
        # A photo is fitted inside its box and centred, so match on the box's centre.
        found = [
            shape for shape in slide.shapes
            if not shape.has_table
            and abs(Emu(shape.left + shape.width / 2).inches - (left + width / 2)) < 0.01
            and abs(Emu(shape.top + shape.height / 2).inches - (top + height / 2)) < 0.01
        ]
        self.assertEqual(len(found), 1)
        self.assertLessEqual(Emu(found[0].width).inches, width + 0.01)
        self.assertLessEqual(Emu(found[0].height).inches, height + 0.01)
        return found[0]

    def test_the_cover_shows_the_logo_art_and_title_only(self):
        cover = _deck(_preview([_project(0)])).slides[0]
        self.assertEqual(sum(1 for shape in cover.shapes if shape.shape_type == PICTURE), 2)
        texts = [shape.text_frame.text for shape in cover.shapes if shape.has_text_frame]
        self.assertEqual([text for text in texts if text], [TITLE])

    def test_two_photos_sit_side_by_side_above_the_table(self):
        data, slide = self._drawn(count=2)
        left, right = (self._at(slide, box) for box in photo_boxes(data["fit"]))
        self.assertEqual((left.shape_type, right.shape_type), (PICTURE, PICTURE))
        self.assertLess(Emu(left.left + left.width).inches, Emu(right.left).inches)
        table = _table(slide)
        fit = data["fit"]
        self.assertGreater(Emu(table.top).inches, fit["photo_top"] + fit["photo_height"])
        self.assertLessEqual(Emu(table.top + table.height).inches, 7.5)

    def test_the_table_matches_the_reference(self):
        data, slide = self._drawn()
        table = _table(slide).table
        self.assertEqual([cell.text for cell in table.rows[0].cells], ["Name of Project", "A.A. (In Cr.)", "Status"])
        self.assertEqual([cell.text for cell in table.rows[1].cells], ["Trauma Centre, Bikaram, Patna", "9.64", "95"])
        head = table.cell(0, 0)._tc.find(A + "tcPr")
        self.assertEqual([child.tag.split("}")[1] for child in head], ["lnL", "lnR", "lnT", "lnB", "solidFill"])
        self.assertEqual(head[-1][0].get("val"), "D9D9D9")
        name, amount = (table.cell(1, column).text_frame.paragraphs[0].runs[0] for column in (0, 1))
        self.assertTrue(name.font.bold)
        self.assertFalse(amount.font.bold)
        self.assertEqual(name.font.name, "Times New Roman")
        self.assertEqual(name.font.size.pt, data["fit"]["font_size"])

    def test_the_title_is_the_project_name_in_bold(self):
        data, slide = self._drawn()
        box = next(s for s in slide.shapes if s.has_text_frame and s.text_frame.text == data["title"])
        run = box.text_frame.paragraphs[0].runs[0]
        self.assertTrue(run.font.bold)
        self.assertEqual(run.font.size.pt, data["fit"]["title_size"])

    def test_missing_photos_leave_two_empty_framed_boxes(self):
        data, slide = self._drawn(count=0)
        self.assertFalse([shape for shape in slide.shapes if shape.shape_type == PICTURE])
        for box in photo_boxes(data["fit"]):
            area = self._at(slide, box)
            self.assertEqual(area.shape_type, SHAPE)
            self.assertEqual(area.line.width.pt, 1)

    def test_one_photo_goes_left_and_the_right_box_stays_empty(self):
        data, slide = self._drawn(count=1)
        left, right = (self._at(slide, box) for box in photo_boxes(data["fit"]))
        self.assertEqual((left.shape_type, right.shape_type), (PICTURE, SHAPE))

    def test_an_unreadable_photo_leaves_its_box_empty(self):
        preview = _preview([_project(0)], photo_sets={1: [{"id": 7, "project_id": 1}]})
        with mock.patch.object(presentations, "_photo_stream", return_value=BytesIO(b"not an image")):
            slide = Presentation(BytesIO(presentations.presentation_pptx_bytes(preview))).slides[1]
        self.assertEqual(self._at(slide, photo_boxes(preview["slides"][1]["fit"])[0]).shape_type, SHAPE)

    def _assert_whole_and_undistorted(self, picture, size):
        self.assertEqual(
            (picture.crop_left, picture.crop_right, picture.crop_top, picture.crop_bottom),
            (0, 0, 0, 0),
        )
        self.assertAlmostEqual(picture.width / picture.height, size[0] / size[1], places=2)

    def test_a_tall_photo_is_shown_whole_and_centred_in_its_box(self):
        data, slide = self._drawn(count=1, size=(300, 400))
        box = photo_boxes(data["fit"])[0]
        picture = self._at(slide, box)
        self._assert_whole_and_undistorted(picture, (300, 400))
        self.assertAlmostEqual(Emu(picture.height).inches, box[3], places=2)  # height-limited
        self.assertLess(Emu(picture.width).inches, box[2])

    def test_a_wide_photo_is_shown_whole_and_centred_in_its_box(self):
        data, slide = self._drawn(count=1, size=(1600, 600))
        box = photo_boxes(data["fit"])[0]
        picture = self._at(slide, box)
        self._assert_whole_and_undistorted(picture, (1600, 600))
        self.assertAlmostEqual(Emu(picture.width).inches, box[2], places=2)  # width-limited
        self.assertLess(Emu(picture.height).inches, box[3])


class EndpointTests(SimpleTestCase):
    def _post(self, view, body):
        request = RequestFactory().post(
            "/presentations/", data=json.dumps(body), content_type="application/json"
        )
        request.user = SimpleNamespace(is_authenticated=True)
        return view(request)

    def test_preview_and_download_have_the_same_slides(self):
        projects = [_project(i) for i in range(3)]
        body = {"template": "custom_deck", "title": TITLE, "setup_filters": {}, "settings": _settings()}
        with (
            mock.patch.object(presentations, "_filtered_rows", return_value=(projects, {})),
            mock.patch.object(inauguration, "latest_report_photos", return_value={}),
        ):
            preview = json.loads(self._post(views.presentations_preview, body).content)
            response = self._post(views.presentations_export, body)
        self.assertEqual(response.status_code, 200)
        deck = Presentation(BytesIO(response.content))
        self.assertEqual(len(deck.slides), len(preview["slides"]))
        self.assertEqual(len(preview["slides"]), 4)
        for slide, data in list(zip(deck.slides, preview["slides"]))[1:]:
            self.assertEqual([cell.text for cell in _table(slide).table.rows[1].cells], data["row"])

    def test_switched_off_slides_do_not_block_preview_or_download(self):
        body = {"template": "custom_deck", "title": TITLE, "setup_filters": {}, "settings": _settings(slides=SWITCHED_OFF)}
        review = {**body, "settings": {**body["settings"], "design_template": REVIEW_KEY}}
        with (
            mock.patch.object(presentations, "_filtered_rows", return_value=([_project(0)], {})),
            mock.patch.object(inauguration, "latest_report_photos", return_value={}),
        ):
            preview = self._post(views.presentations_preview, body)
            download = self._post(views.presentations_export, body)
            blocked = self._post(views.presentations_preview, review)
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(len(json.loads(preview.content)["slides"]), 2)
        self.assertEqual(download.status_code, 200)
        self.assertEqual(len(Presentation(BytesIO(download.content)).slides), 2)
        # The review design keeps its rule: its slide list is on screen to fix.
        self.assertEqual(blocked.status_code, 400)
        self.assertEqual(json.loads(blocked.content)["error"], "Enable at least one slide.")


def _upload():
    stream = BytesIO()
    Image.new("RGB", (60, 40), "red").save(stream, format="JPEG")
    return SimpleUploadedFile("site.jpg", stream.getvalue(), content_type="image/jpeg")


class PhotoChoiceTests(TestCase):
    """Which two photos a project slide shows."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.enterContext(override_settings(MEDIA_ROOT=folder.name))
        district = District.objects.create(name_en="Patna")
        self.work_type, _ = PhysicalWorkType.objects.get_or_create(name="Structure")
        self.first = Project.objects.create(
            project_name="Trauma Centre, Bikaram", natural_key="nk-trauma", district=district
        )
        self.second = Project.objects.create(
            project_name="APHC, Malahipur", natural_key="nk-aphc", district=district
        )

    def _report(self, project, report_date, *sort_orders):
        """A Physical Progress report with one photo per sort order, returned in that order."""
        progress = PhysicalProgress.objects.create(project=project, report_date=report_date)
        return [
            PhysicalProgressPhoto.objects.create(
                progress=progress, image=_upload(), original_name="site.jpg", sort_order=order
            )
            for order in sort_orders
        ]

    def _work_image(self, project, report_date):
        progress = PhysicalProgressDetails.objects.create(
            project=project, report_date=report_date, block_name="Block", work_type=self.work_type
        )
        return PhysicalProgressImage.objects.create(
            progress=progress, image=_upload(), original_name="site.jpg"
        )

    def _ids(self, project):
        return [photo["id"] for photo in latest_report_photos([project.id])[project.id]]

    def test_two_photos_come_from_the_latest_report_in_saved_order(self):
        self._report(self.first, date(2026, 1, 1), 0, 1)
        _third, first, second = self._report(self.first, date(2026, 11, 6), 2, 0, 1)
        self.assertEqual(self._ids(self.first), [first.id, second.id])

    def test_both_photos_are_from_one_report(self):
        # The latest report has one photo: the second box stays empty, no older photo is mixed in.
        self._report(self.first, date(2026, 1, 1), 0, 1)
        (latest,) = self._report(self.first, date(2026, 11, 6), 0)
        self.assertEqual(self._ids(self.first), [latest.id])

    def test_an_undated_report_is_not_taken_as_the_latest(self):
        # SQLite sorts NULL last in a DESC sort by itself, so this passes there either way;
        # the query test below is what keeps PostgreSQL (NULL first) in line.
        self._report(self.first, None, 0, 1)
        dated = self._report(self.first, date(2026, 5, 1), 0, 1)
        self.assertEqual(self._ids(self.first), [photo.id for photo in dated])

    def test_both_photo_queries_put_undated_reports_last_on_every_database(self):
        # A project with no photos at all makes both queries run: progress photos, then work photos.
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(latest_report_photos([self.first.id]), {})
        sorted_queries = [query["sql"] for query in queries.captured_queries if "ORDER BY" in query["sql"]]
        self.assertEqual(len(sorted_queries), 2)
        for sql in sorted_queries:
            self.assertIn('"report_date" DESC NULLS LAST', sql)

    def test_work_photos_fill_in_for_a_project_with_no_progress_photo(self):
        self._work_image(self.first, date(2026, 1, 1))
        newer = self._work_image(self.first, date(2026, 10, 14))
        newest = self._work_image(self.first, date(2026, 10, 22))
        photos = latest_report_photos([self.first.id])[self.first.id]
        self.assertEqual([photo["id"] for photo in photos], [newest.id, newer.id])
        self.assertEqual({photo["source"] for photo in photos}, {presentations.WORK_PHOTO_SOURCE})

    def test_each_project_gets_only_its_own_photos(self):
        self._report(self.first, date(2026, 11, 6), 0, 1)
        photos = latest_report_photos([self.first.id, self.second.id])
        self.assertEqual(len(photos[self.first.id]), 2)
        self.assertNotIn(self.second.id, photos)
