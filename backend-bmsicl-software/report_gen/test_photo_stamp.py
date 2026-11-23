"""Tests for removing the burned-in camera date-time stamp from PPT photos."""

from io import BytesIO
from unittest import mock

import numpy as np
from django.test import SimpleTestCase
from PIL import Image, ImageDraw, ImageFont

from .photo_stamp import remove_timestamp_stamp
from .presentations import _upright_photo

WIDTH, HEIGHT = 1200, 800
DATE_TEXT = "04 Nov 2026, 03:50:21 pm"


def _photo(stamp=True, bright_background=False):
    """A sky-coloured photo with a dark bottom band; optionally the white date stamp bottom-left
    plus a smaller grey weekday line that must survive."""
    array = np.zeros((HEIGHT, WIDTH, 3), np.uint8)
    array[:] = (110, 140, 170)
    if not bright_background:
        array[HEIGHT - 90 :] = (35, 35, 35)  # dark overlay band
    image = Image.fromarray(array)
    draw = ImageDraw.Draw(image)
    if stamp:
        draw.text((28, HEIGHT - 60), DATE_TEXT, fill=(255, 255, 255), font=ImageFont.load_default(26))
    draw.text((420, HEIGHT - 60), "Monday, 14/09/2026", fill=(120, 120, 120), font=ImageFont.load_default(20))
    return image


def _jpeg(image):
    out = BytesIO()
    image.save(out, format="JPEG", quality=95)
    return out.getvalue()


def _white_pixels(image, box):
    x0, y0, x1, y1 = box
    return int((np.array(image.convert("RGB"))[y0:y1, x0:x1].min(axis=2) >= 225).sum())


class RemoveTimestampStampTests(SimpleTestCase):
    def test_stamp_is_removed_and_other_text_kept(self):
        original = _photo()
        date_box = (20, HEIGHT - 70, 400, HEIGHT - 20)
        grey_box = (415, HEIGHT - 70, 800, HEIGHT - 20)
        self.assertGreater(_white_pixels(original, date_box), 200)

        cleaned = remove_timestamp_stamp(original)

        self.assertIsNotNone(cleaned)
        self.assertEqual(_white_pixels(cleaned, date_box), 0)
        before = np.array(original.convert("RGB"))[grey_box[1] : grey_box[3], grey_box[0] : grey_box[2]]
        after = np.array(cleaned)[grey_box[1] : grey_box[3], grey_box[0] : grey_box[2]]
        self.assertTrue((before == after).all(), "smaller grey line must be untouched")

    def test_photo_without_stamp_returns_none(self):
        self.assertIsNone(remove_timestamp_stamp(_photo(stamp=False)))

    def test_white_text_on_bright_background_is_not_treated_as_stamp(self):
        image = _photo(bright_background=True)
        self.assertIsNone(remove_timestamp_stamp(image))

    def test_tiny_images_are_left_alone(self):
        small = Image.new("RGB", (100, 80), (0, 0, 0))
        self.assertIsNone(remove_timestamp_stamp(small))

    def test_dark_camera_location_overlay_is_removed(self):
        array = np.zeros((HEIGHT, WIDTH, 3), np.uint8)
        array[:] = (180, 170, 150)
        array[HEIGHT - 180 :, :] = (25, 25, 25)
        image = Image.fromarray(array)
        ImageDraw.Draw(image).text(
            (30, HEIGHT - 130),
            "Gaya, Bihar, India",
            fill=(220, 220, 220),
            font=ImageFont.load_default(24),
        )

        cleaned = remove_timestamp_stamp(image)

        self.assertIsNotNone(cleaned)
        self.assertGreater(np.array(cleaned)[HEIGHT - 100].mean(), 100)


def _jpeg_with_gps(image):
    exif = Image.Exif()
    gps = exif.get_ifd(0x8825)
    gps[1] = "N"
    gps[2] = (23.0, 36.0, 0.0)
    gps[3] = "E"
    gps[4] = (85.0, 20.0, 0.0)
    out = BytesIO()
    image.save(out, format="JPEG", quality=95, exif=exif)
    return out.getvalue()


class UprightPhotoStampTests(SimpleTestCase):
    """The real slide path: ``presentations._upright_photo``."""

    def test_stamp_is_removed_and_gps_flag_kept(self):
        date_box = (20, HEIGHT - 70, 400, HEIGHT - 20)
        payload = _jpeg_with_gps(_photo())
        self.assertGreater(_white_pixels(Image.open(BytesIO(payload)), date_box), 200)

        stream, has_gps = _upright_photo(payload)

        self.assertTrue(has_gps)
        self.assertEqual(_white_pixels(Image.open(stream), date_box), 0)

    def test_gps_flag_false_without_gps_tags(self):
        _stream, has_gps = _upright_photo(_jpeg(_photo()))
        self.assertFalse(has_gps)

    def test_unstamped_photo_is_unchanged(self):
        payload = _jpeg(_photo(stamp=False))
        expected = BytesIO()
        Image.open(BytesIO(payload)).convert("RGB").save(expected, format="JPEG", quality=92)

        stream, _has_gps = _upright_photo(payload)

        self.assertEqual(stream.getvalue(), expected.getvalue())

    def test_transparent_png_keeps_its_alpha_channel(self):
        image = _photo().convert("RGBA")
        alpha = np.full((HEIGHT, WIDTH), 255, np.uint8)
        alpha[:100, :100] = 0  # transparent corner
        image.putalpha(Image.fromarray(alpha))
        out = BytesIO()
        image.save(out, format="PNG")

        stream, _has_gps = _upright_photo(out.getvalue())

        result = Image.open(stream)
        self.assertEqual(result.mode, "RGBA")
        self.assertEqual(result.getpixel((10, 10))[3], 0)
        self.assertEqual(result.getpixel((WIDTH // 2, HEIGHT // 2))[3], 255)

    def test_unreadable_bytes_return_none(self):
        self.assertIsNone(_upright_photo(b"not an image"))

    def test_cleaner_failure_keeps_the_photo(self):
        payload = _jpeg_with_gps(_photo())
        with mock.patch("report_gen.presentations.remove_timestamp_stamp", side_effect=ValueError("boom")):
            with self.assertLogs("report_gen.presentations", level="ERROR"):
                result = _upright_photo(payload)

        self.assertIsNotNone(result)
        stream, has_gps = result
        self.assertTrue(has_gps)
        shown = Image.open(stream)
        self.assertEqual(shown.size, (WIDTH, HEIGHT))
        # The original stamp is still there: the photo is used as uploaded.
        self.assertGreater(_white_pixels(shown, (20, HEIGHT - 70, 400, HEIGHT - 20)), 200)


class StampAtImageEdgeTests(SimpleTestCase):
    def test_stamp_touching_bottom_edge_does_not_crash(self):
        for offset in range(0, 12):
            image = Image.new("RGB", (WIDTH, HEIGHT), (30, 30, 30))
            ImageDraw.Draw(image).text(
                (28, HEIGHT - 26 - offset), DATE_TEXT, fill=(255, 255, 255), font=ImageFont.load_default(26)
            )
            with self.subTest(offset=offset):
                cleaned = remove_timestamp_stamp(image)
                self.assertTrue(cleaned is None or cleaned.size == image.size)

