"""Which photo a project slide shows. Real tables: the two photo tables have overlapping ids."""

import tempfile
from datetime import date
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image

from report_gen import presentations
from report_gen.models import District, PhysicalWorkType, Project
from report_gen.presentations import (WORK_PHOTO_SOURCE,
                                      _latest_project_photos, _photo_stream)
from report_gen.schema_models import (PhysicalProgress,
                                      PhysicalProgressDetails,
                                      PhysicalProgressImage,
                                      PhysicalProgressPhoto)


def _jpeg(name="site.jpg", size=(60, 40), color="red", orientation=None):
    stream = BytesIO()
    options = {}
    if orientation:
        exif = Image.Exif()
        exif[0x0112] = orientation
        options["exif"] = exif
    Image.new("RGB", size, color).save(stream, format="JPEG", **options)
    return SimpleUploadedFile(name, stream.getvalue(), content_type="image/jpeg")


class ProjectPhotoTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.enterContext(override_settings(MEDIA_ROOT=folder.name))
        self.district = District.objects.create(name_en="Photo District")
        self.work_type, _ = PhysicalWorkType.objects.get_or_create(name="Structure")
        self.first = self._project("First")
        self.second = self._project("Second")

    def _project(self, name):
        return Project.objects.create(
            project_name=name, natural_key=f"nk-{name}", district=self.district
        )

    def _work_image(self, project, report_date=date(2026, 5, 10), pk=None, **upload):
        progress = PhysicalProgressDetails.objects.create(
            project=project, report_date=report_date, block_name="Block", work_type=self.work_type
        )
        return PhysicalProgressImage.objects.create(
            pk=pk, progress=progress, image=_jpeg(**upload), original_name="site.jpg"
        )

    def _progress_photo(self, project, pk=None, **upload):
        progress = PhysicalProgress.objects.create(project=project, report_date=date(2026, 5, 10))
        return PhysicalProgressPhoto.objects.create(
            pk=pk, progress=progress, image=_jpeg(**upload), original_name="site.jpg"
        )

    def _colour_of(self, stream):
        with Image.open(stream) as image:
            return image.convert("RGB").getpixel((5, 5))

    def test_a_project_with_only_a_work_photo_uses_it(self):
        image = self._work_image(self.first)
        photos = _latest_project_photos([self.first.id])
        self.assertEqual(photos[self.first.id]["id"], image.id)
        self.assertEqual(photos[self.first.id]["source"], WORK_PHOTO_SOURCE)
        self.assertEqual(photos[self.first.id]["project_id"], self.first.id)

    def test_the_existing_photo_table_comes_first(self):
        photo = self._progress_photo(self.first)
        self._work_image(self.first)
        chosen = _latest_project_photos([self.first.id])[self.first.id]
        self.assertEqual(chosen["id"], photo.id)
        self.assertNotIn("source", chosen)

    def test_each_project_only_gets_its_own_photo(self):
        image = self._work_image(self.first)
        photos = _latest_project_photos([self.first.id, self.second.id])
        self.assertEqual(photos[self.first.id]["id"], image.id)
        self.assertNotIn(self.second.id, photos)
        self.assertEqual(_latest_project_photos([self.second.id]), {})

    def test_the_latest_work_report_wins(self):
        self._work_image(self.first, report_date=date(2026, 1, 1))
        newest = self._work_image(self.first, report_date=date(2026, 6, 1))
        self._work_image(self.first, report_date=None)
        self.assertEqual(_latest_project_photos([self.first.id])[self.first.id]["id"], newest.id)

    def test_the_same_id_in_both_tables_reads_the_right_photo(self):
        self._progress_photo(self.first, pk=4242, color="red")
        self._work_image(self.second, pk=4242, color="blue")
        photos = _latest_project_photos([self.first.id, self.second.id])
        red = self._colour_of(_photo_stream(4242, photos[self.first.id].get("source")))
        blue = self._colour_of(_photo_stream(4242, photos[self.second.id].get("source")))
        self.assertGreater(red[0], red[2])
        self.assertGreater(blue[2], blue[0])

    def test_a_phone_work_photo_is_turned_upright(self):
        image = self._work_image(self.first, size=(60, 40), orientation=6)
        with Image.open(_photo_stream(image.id, WORK_PHOTO_SOURCE)) as upright:
            self.assertEqual(upright.size, (40, 60))

    def test_a_missing_file_gives_no_stream(self):
        image = self._work_image(self.first)
        image.image.storage.delete(image.image.name)
        self.assertIsNone(_photo_stream(image.id, WORK_PHOTO_SOURCE))

    def test_a_blank_image_row_is_not_a_photo(self):
        progress = PhysicalProgressDetails.objects.create(
            project=self.first, report_date=date(2026, 5, 10), block_name="B", work_type=self.work_type
        )
        PhysicalProgressImage.objects.create(progress=progress, image="", original_name="")
        self.assertEqual(presentations._latest_project_photos([self.first.id]), {})
