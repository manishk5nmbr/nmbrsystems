"""Tests for removing the burned-in date-time stamp and its dark strip from PPT photos.

The GPS Map Camera card (map, address, Lat/Long, its own date) is part of the photo and must
survive untouched; the photo is never cropped.
"""

from io import BytesIO

import numpy as np
from django.test import SimpleTestCase
from PIL import Image, ImageDraw, ImageFont

from .photo_stamp import remove_timestamp_stamp
from .presentations import _upright_photo

WIDTH, HEIGHT = 1200, 800
DATE_TEXT = "04 Nov 2026, 04:04:57 pm"
STRIP_TOP = HEIGHT - 90  # first row of the translucent strip
STRIP_OPACITY = 0.5  # the strip is a black layer that lets this share of the scene through
CARD = (380, STRIP_TOP - 100, 1000, HEIGHT - 12)  # x0, y0, x1, y1 of the GPS card
DATE_BOX = (20, HEIGHT - 70, 360, HEIGHT - 20)


def _scene(base=(180, 170, 150), seed=7):
    """A noisy, photo-like scene so smoothing and copying show up in the checks."""
    noise = np.random.default_rng(seed).integers(-12, 13, (HEIGHT, WIDTH, 3))
    return np.clip(np.array(base) + noise, 0, 255).astype(np.uint8)


def _stamped(strip=True, stamp=True, card=True, base=(180, 170, 150)):
    """(image, truth): a photo with the second app's stamp on a translucent strip. A GPS card (an
    opaque dark box with white and grey text) sits under the strip, like in the real photos.
    ``truth`` is the same picture without the strip and the stamp."""
    scene = _scene(base=base)
    array = scene.copy()
    if card:
        x0, y0, x1, y1 = CARD
        array[y0:y1, x0:x1] = (24, 24, 24)
    picture = Image.fromarray(array)
    draw = ImageDraw.Draw(picture)
    if card:
        draw.text((CARD[0] + 20, CARD[1] + 10), "Mahua, Bihar, India", fill=(255, 255, 255), font=ImageFont.load_default(30))
        draw.text((CARD[0] + 20, STRIP_TOP + 20), "Monday, 14/09/2026", fill=(255, 255, 255), font=ImageFont.load_default(24))
    truth = np.array(picture)
    shown = truth.copy()
    if strip:
        shown[STRIP_TOP:] = np.rint(truth[STRIP_TOP:] * STRIP_OPACITY).astype(np.uint8)
    image = Image.fromarray(shown)
    if stamp:
        ImageDraw.Draw(image).text((28, HEIGHT - 60), DATE_TEXT, fill=(255, 255, 255), font=ImageFont.load_default(26))
    return image, truth


def _jpeg(image):
    out = BytesIO()
    image.save(out, format="JPEG", quality=95)
    return out.getvalue()


def _white_pixels(image, box):
    x0, y0, x1, y1 = box
    return int((np.array(image.convert("RGB"))[y0:y1, x0:x1].min(axis=2) >= 225).sum())


class RemoveStampAndStripTests(SimpleTestCase):
    def test_the_date_time_text_is_erased(self):
        image, _ = _stamped()
        self.assertGreater(_white_pixels(image, DATE_BOX), 200)
        cleaned = remove_timestamp_stamp(image)
        self.assertIsNotNone(cleaned)
        self.assertEqual(_white_pixels(cleaned, DATE_BOX), 0)

    def test_the_photo_is_never_cropped(self):
        image, _ = _stamped()
        self.assertEqual(remove_timestamp_stamp(image).size, image.size)

    def test_the_strip_becomes_transparent_outside_the_card(self):
        image, scene = _stamped()
        cleaned = np.array(remove_timestamp_stamp(image)).astype(int)
        left = (slice(STRIP_TOP + 4, HEIGHT - 4), slice(0, CARD[0] - 10))
        right = (slice(STRIP_TOP + 4, HEIGHT - 4), slice(CARD[2] + 10, WIDTH))
        for rows_cols in (right,):  # the left part also holds the erased stamp: checked below
            error = np.abs(cleaned[rows_cols] - scene[rows_cols].astype(int)).mean()
            self.assertLess(error, 6, "the scene under the strip is restored")
        self.assertGreater(cleaned[right].mean(), 150)  # no longer dark
        self.assertGreater(cleaned[left].mean(), 150)

    def test_the_stamp_area_is_restored_to_the_scene_brightness(self):
        image, scene = _stamped()
        cleaned = np.array(remove_timestamp_stamp(image)).astype(int)
        box = (slice(HEIGHT - 70, HEIGHT - 20), slice(20, 360))
        self.assertLess(abs(cleaned[box].mean() - scene[box].mean()), 12)

    def test_rows_above_the_strip_are_untouched(self):
        image, _ = _stamped()
        before = np.array(image)
        cleaned = np.array(remove_timestamp_stamp(image))
        self.assertTrue((cleaned[: STRIP_TOP - 1] == before[: STRIP_TOP - 1]).all())

    def test_the_gps_card_above_the_strip_is_untouched_exactly(self):
        image, _ = _stamped()
        before = np.array(image)
        cleaned = np.array(remove_timestamp_stamp(image))
        x0, y0, x1, y1 = CARD
        inner = (slice(y0, STRIP_TOP - 2), slice(x0 + 20, x1 - 20))
        self.assertTrue((cleaned[inner] == before[inner]).all())

    def test_the_card_under_the_strip_is_lightened_like_the_rest_of_the_card(self):
        image, truth = _stamped()
        cleaned = np.array(remove_timestamp_stamp(image)).astype(int)
        x0, y0, x1, y1 = CARD
        lower = (slice(STRIP_TOP + 4, y1 - 4), slice(x0 + 20, x1 - 20))
        self.assertLess(np.abs(cleaned[lower] - truth[lower].astype(int)).mean(), 4)
        # the "Monday" line was dimmed by the strip: it is white again
        line = (CARD[0] + 20, STRIP_TOP + 20, CARD[0] + 300, STRIP_TOP + 50)
        self.assertGreater(_white_pixels(Image.fromarray(cleaned.astype(np.uint8)), line), 100)

    def test_card_text_right_above_the_strip_does_not_stripe_the_card(self):
        # Long white lines hugging the strip's top edge must not make card columns look like scene.
        image, truth = _stamped()
        draw = ImageDraw.Draw(image)
        for offset in (14, 38):
            draw.text(
                (CARD[0] + 6, STRIP_TOP - offset),
                "Rc77+6ch, Mahua, Bihar 844122, India Lat 25.812552 Long 85.413877",
                fill=(255, 255, 255),
                font=ImageFont.load_default(22),
            )
        cleaned = np.array(remove_timestamp_stamp(image)).astype(int)
        x0, y0, x1, y1 = CARD
        lower = (slice(STRIP_TOP + 4, y1 - 4), slice(x0 + 20, x1 - 20))
        columns = np.abs(cleaned[lower] - truth[lower].astype(int)).mean(axis=(0, 2))
        self.assertLess(columns.max(), 25, "no column of the card is left striped")

    def test_a_wide_card_that_ends_inside_the_strip_still_gets_the_strip_removed(self):
        # A grey card covers most of the width and stops above the bottom edge, so under it the
        # bottom of the photo is no darker than the card above (seen on real site photos).
        scene = _scene()
        truth = scene.copy()
        truth[STRIP_TOP - 100 : STRIP_TOP + 40, 150:1100] = (110, 110, 110)
        shown = truth.copy()
        shown[STRIP_TOP:] = np.rint(truth[STRIP_TOP:] * STRIP_OPACITY).astype(np.uint8)
        image = Image.fromarray(shown)
        ImageDraw.Draw(image).text((28, HEIGHT - 60), DATE_TEXT, fill=(255, 255, 255), font=ImageFont.load_default(26))
        cleaned = remove_timestamp_stamp(image)
        self.assertIsNotNone(cleaned)
        right = (slice(STRIP_TOP + 10, HEIGHT - 6), slice(1120, WIDTH - 4))
        self.assertGreater(np.array(cleaned)[right].mean(), 150, "the strip is removed")

    def test_a_narrow_dark_gap_in_the_scene_is_not_left_as_a_dark_block(self):
        # A dark pole across the whole height: its columns look like "no scene" to the detector,
        # but the strip over it is the same layer and must be undone there too.
        scene = _scene()
        scene[:, 600:640] = 30
        shown = scene.copy()
        shown[STRIP_TOP:] = np.rint(scene[STRIP_TOP:] * STRIP_OPACITY).astype(np.uint8)
        image = Image.fromarray(shown)
        ImageDraw.Draw(image).text((28, HEIGHT - 60), DATE_TEXT, fill=(255, 255, 255), font=ImageFont.load_default(26))
        cleaned = np.array(remove_timestamp_stamp(image)).astype(int)
        gap = (slice(STRIP_TOP + 8, HEIGHT - 8), slice(605, 635))
        self.assertGreater(cleaned[gap].mean(), 25, "the pole is lightened like the rest of the strip")

    def test_the_input_image_is_not_changed(self):
        image, _ = _stamped()
        before = np.array(image)
        remove_timestamp_stamp(image)
        self.assertTrue((np.array(image) == before).all())

    def test_a_stamp_with_no_strip_erases_only_the_stamp(self):
        image, _ = _stamped(strip=False, card=False, base=(22, 24, 30))
        before = np.array(image)
        cleaned = remove_timestamp_stamp(image)
        self.assertIsNotNone(cleaned)
        self.assertEqual(cleaned.size, image.size)
        self.assertEqual(_white_pixels(cleaned, DATE_BOX), 0)
        untouched = (slice(0, HEIGHT - 80), slice(None))
        self.assertTrue((np.array(cleaned)[untouched] == before[untouched]).all())

    def test_a_dark_floor_under_a_stamp_is_not_lightened_when_it_is_not_a_strip(self):
        # A fade to dark has no hard edge, so only the stamp may change.
        image, _ = _stamped(strip=False, card=False)
        array = np.array(image)
        fade = np.linspace(1.0, 0.3, 200)[:, None, None]
        array[HEIGHT - 200 :] = (array[HEIGHT - 200 :] * fade).astype(np.uint8)
        ImageDraw.Draw(image := Image.fromarray(array)).text(
            (28, HEIGHT - 60), DATE_TEXT, fill=(255, 255, 255), font=ImageFont.load_default(26)
        )
        before = np.array(image)
        cleaned = remove_timestamp_stamp(image)
        if cleaned is not None:
            changed = np.nonzero((np.array(cleaned) != before).any(axis=(1, 2)))[0]
            self.assertGreaterEqual(changed.min(), HEIGHT - 80)  # only the stamp rows


class LeftAloneTests(SimpleTestCase):
    def test_photo_without_stamp_returns_none(self):
        image, _ = _stamped(stamp=False)
        self.assertIsNone(remove_timestamp_stamp(image))

    def test_a_gps_card_alone_is_not_touched(self):
        image, _ = _stamped(strip=False, stamp=False)
        self.assertIsNone(remove_timestamp_stamp(image))

    def test_white_text_on_bright_background_is_not_treated_as_stamp(self):
        image, _ = _stamped(strip=False, card=False)
        self.assertIsNone(remove_timestamp_stamp(image))

    def test_another_gps_apps_latitude_text_higher_up_is_left_alone(self):
        # "Latitude 25.74901" printed in bold white on a dark overlay, well above the bottom edge,
        # is evidence from another GPS app, not the date-time stamp.
        scene = _scene(base=(120, 118, 112))
        scene[HEIGHT - 260 :] = (scene[HEIGHT - 260 :] * 0.4).astype(np.uint8)
        image = Image.fromarray(scene)
        draw = ImageDraw.Draw(image)
        draw.text((34, HEIGHT - 190), "25.74901 deg N", fill=(255, 255, 255), font=ImageFont.load_default(34))
        self.assertIsNone(remove_timestamp_stamp(image))

    def test_tiny_images_are_left_alone(self):
        self.assertIsNone(remove_timestamp_stamp(Image.new("RGB", (100, 80), (0, 0, 0))))

    def test_a_clean_bright_photo_is_left_alone(self):
        self.assertIsNone(remove_timestamp_stamp(Image.fromarray(_scene())))

    def test_a_dark_night_photo_is_left_alone(self):
        array = _scene(base=(22, 24, 30))
        array[40:70, 500:560] = (255, 240, 200)  # a street lamp
        self.assertIsNone(remove_timestamp_stamp(Image.fromarray(array)))

    def test_a_shadow_under_a_wall_is_left_alone(self):
        array = _scene()
        array[HEIGHT - 120 :, : WIDTH // 2] = (30, 30, 30)
        self.assertIsNone(remove_timestamp_stamp(Image.fromarray(array)))

    def test_bright_bands_across_the_whole_width_are_left_alone(self):
        array = _scene(base=(25, 25, 28))
        for row in range(4):  # a pale wall course on each side of the frame, edge to edge
            array[480 + row * 70 : 505 + row * 70, :] = (235, 235, 235)
        self.assertIsNone(remove_timestamp_stamp(Image.fromarray(array)))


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

    def test_the_stamp_and_strip_go_and_the_gps_card_stays(self):
        image, _ = _stamped()
        payload = _jpeg_with_gps(image)
        self.assertGreater(_white_pixels(Image.open(BytesIO(payload)), DATE_BOX), 200)
        card_text = (CARD[0] + 20, CARD[1] + 10, CARD[0] + 400, CARD[1] + 50)
        card_before = _white_pixels(Image.open(BytesIO(payload)), card_text)
        self.assertGreater(card_before, 200)

        stream, has_gps = _upright_photo(payload)

        self.assertTrue(has_gps)
        shown = Image.open(stream)
        self.assertEqual(shown.size, (WIDTH, HEIGHT))  # not cropped
        self.assertEqual(_white_pixels(shown, DATE_BOX), 0)
        self.assertGreater(_white_pixels(shown, card_text), card_before * 0.8)

    def test_gps_flag_false_without_gps_tags(self):
        _stream, has_gps = _upright_photo(_jpeg(_stamped()[0]))
        self.assertFalse(has_gps)

    def test_unstamped_photo_is_unchanged(self):
        payload = _jpeg(_stamped(stamp=False)[0])
        expected = BytesIO()
        Image.open(BytesIO(payload)).convert("RGB").save(expected, format="JPEG", quality=92)

        stream, _has_gps = _upright_photo(payload)

        self.assertEqual(stream.getvalue(), expected.getvalue())

    def test_transparent_png_keeps_its_alpha_channel(self):
        image = _stamped()[0].convert("RGBA")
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
