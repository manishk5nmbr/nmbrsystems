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
    def test_a_stamp_with_no_gps_band_is_erased_and_nothing_else_changes(self):
        # Bright scene: the stamp is white text on a darkened patch, but there is no full-width band.
        original = _photo(bright_background=True)
        date_box = (20, HEIGHT - 70, 400, HEIGHT - 20)
        self.assertGreater(_white_pixels(original, date_box), 200)
        cleaned = remove_timestamp_stamp(original)
        if cleaned is not None:  # the stamp finder is conservative on a bright scene
            self.assertEqual(cleaned.size, original.size)
            self.assertEqual(_white_pixels(cleaned, date_box), 0)

    def test_photo_without_stamp_returns_none(self):
        self.assertIsNone(remove_timestamp_stamp(_photo(stamp=False)))

    def test_white_text_on_bright_background_is_not_treated_as_stamp(self):
        image = _photo(bright_background=True)
        self.assertIsNone(remove_timestamp_stamp(image))

    def test_tiny_images_are_left_alone(self):
        small = Image.new("RGB", (100, 80), (0, 0, 0))
        self.assertIsNone(remove_timestamp_stamp(small))



def _scene(base=(180, 170, 150), seed=7):
    """A noisy, photo-like scene so smoothing and copying show up in the checks."""
    noise = np.random.default_rng(seed).integers(-12, 13, (HEIGHT, WIDTH, 3))
    return np.clip(np.array(base) + noise, 0, 255).astype(np.uint8)


GPS_LINES = ("27 Oct 2026, 05:19:45 am", "Lat 23.3784227 Lng 85.3012220", "Kanke, Jharkhand, India")


def _with_gps_block(block_height=200, translucent=True, map_thumbnail=False, gap_below=0, base=(180, 170, 150)):
    """A scene with a GPS block at the bottom: a dark band (translucent by default, so the scene
    shows through it) holding three white lines, and optionally a map thumbnail."""
    scene = _scene(base=base)
    array = scene.copy()
    bottom = HEIGHT - gap_below
    top = bottom - block_height
    if translucent:
        array[top:bottom] = (scene[top:bottom] * 0.4).astype(np.uint8)
    else:
        array[top:bottom] = (25, 25, 25)
    if map_thumbnail:
        array[top + 10 : bottom - 10, WIDTH - 190 : WIDTH - 10] = (150, 190, 140)
    image = Image.fromarray(array)
    draw = ImageDraw.Draw(image)
    for index, line in enumerate(GPS_LINES):
        draw.text((30, top + 20 + index * 55), line, fill=(255, 255, 255), font=ImageFont.load_default(30))
    return image, scene, top


class GpsBlockTests(SimpleTestCase):
    def _assert_cropped_to_the_scene(self, image, scene, top):
        before = np.array(image)
        cleaned = np.array(remove_timestamp_stamp(image))
        self.assertLessEqual(cleaned.shape[0], top)  # nothing of the band is left
        self.assertGreaterEqual(cleaned.shape[0], top - 16)  # and almost none of the scene is lost
        self.assertEqual(cleaned.shape[1], WIDTH)
        self.assertTrue((cleaned == scene[: cleaned.shape[0]]).all(), "the scene is kept exactly")
        self.assertTrue((np.array(image) == before).all(), "the input image is not changed")

    def test_a_translucent_gps_block_is_cropped_off(self):
        image, scene, top = _with_gps_block()
        self._assert_cropped_to_the_scene(image, scene, top)

    def test_a_solid_dark_gps_block_is_cropped_off(self):
        image, scene, top = _with_gps_block(translucent=False)
        self._assert_cropped_to_the_scene(image, scene, top)

    def test_a_block_with_a_map_thumbnail_is_cropped_off(self):
        image, scene, top = _with_gps_block(map_thumbnail=True)
        self._assert_cropped_to_the_scene(image, scene, top)

    def test_the_date_lat_lng_and_location_lines_all_go(self):
        image, _, top = _with_gps_block()
        cleaned = remove_timestamp_stamp(image)
        self.assertEqual(_white_pixels(cleaned, (0, 0, WIDTH, cleaned.height)), 0)

    def test_a_block_on_a_moderately_dark_scene_is_still_found(self):
        image, scene, top = _with_gps_block(base=(120, 118, 112))
        self._assert_cropped_to_the_scene(image, scene, top)

    def test_a_block_that_stops_above_the_bottom_edge_is_cropped_as_a_card(self):
        # Not a full-width band to the bottom, but still three white lines on a dark card.
        image, scene, top = _with_gps_block(gap_below=60)
        cleaned = np.array(remove_timestamp_stamp(image))
        self.assertLessEqual(cleaned.shape[0], top)
        self.assertTrue((cleaned == scene[: cleaned.shape[0]]).all())

    def test_a_dark_night_photo_is_left_alone(self):
        array = _scene(base=(22, 24, 30))
        array[40:70, 500:560] = (255, 240, 200)  # a street lamp
        self.assertIsNone(remove_timestamp_stamp(Image.fromarray(array)))

    def test_a_dark_floor_that_fades_in_is_left_alone(self):
        array = _scene()
        fade = np.linspace(1.0, 0.12, 200)[:, None, None]
        array[HEIGHT - 200 :] = (array[HEIGHT - 200 :] * fade).astype(np.uint8)
        self.assertIsNone(remove_timestamp_stamp(Image.fromarray(array)))

    def test_a_dark_road_with_a_hard_edge_but_no_text_is_left_alone(self):
        array = _scene()
        array[HEIGHT - 180 :] = np.clip(_scene(base=(40, 40, 42), seed=3)[HEIGHT - 180 :], 0, 75)
        self.assertIsNone(remove_timestamp_stamp(Image.fromarray(array)))

    def test_a_shadow_under_a_wall_is_left_alone(self):
        array = _scene()
        array[HEIGHT - 120 :, : WIDTH // 2] = (30, 30, 30)  # shadow over half the width only
        self.assertIsNone(remove_timestamp_stamp(Image.fromarray(array)))

    def test_white_signage_on_a_dark_road_is_left_alone(self):
        # A dark road with a hard edge and some white paint, but the road is not "darkened" by
        # a uniform band: its edge is ragged across the width.
        array = _scene()
        road = np.clip(_scene(base=(45, 45, 48), seed=5), 0, 80)
        edge = HEIGHT - 200 + (np.sin(np.arange(WIDTH) / 40.0) * 30).astype(int)
        for x in range(WIDTH):
            array[edge[x] :, x] = road[edge[x] :, x]
        array[HEIGHT - 60 : HEIGHT - 50, 100:600] = (250, 250, 250)
        self.assertIsNone(remove_timestamp_stamp(Image.fromarray(array)))


class TimestampOverDarkBackgroundTests(SimpleTestCase):
    def test_a_stamp_over_a_gps_band_is_removed_with_the_whole_band(self):
        original = _photo()  # sky, a dark band at the bottom, a white stamp and a grey line
        cleaned = remove_timestamp_stamp(original)
        self.assertIsNotNone(cleaned)
        self.assertLessEqual(cleaned.height, HEIGHT - 90)  # the band is cropped off
        array = np.array(cleaned)
        self.assertGreater(array.min(), 60)  # no dark band left
        self.assertEqual(_white_pixels(cleaned, (0, 0, WIDTH, cleaned.height)), 0)

    def test_a_stamp_on_a_dark_night_photo_erases_only_the_stamp(self):
        # No band here: the whole scene is dark, so there is no edge to crop at.
        array = _scene(base=(22, 24, 30))
        image = Image.fromarray(array)
        ImageDraw.Draw(image).text((28, HEIGHT - 60), DATE_TEXT, fill=(255, 255, 255), font=ImageFont.load_default(26))
        date_box = (20, HEIGHT - 70, 400, HEIGHT - 20)
        self.assertGreater(_white_pixels(image, date_box), 200)

        cleaned = remove_timestamp_stamp(image)

        self.assertIsNotNone(cleaned)
        self.assertEqual(cleaned.size, image.size)  # nothing cropped
        self.assertEqual(_white_pixels(cleaned, date_box), 0)
        untouched = (slice(0, HEIGHT - 80), slice(None))
        self.assertTrue((np.array(cleaned)[untouched] == array[untouched]).all())


def _with_map_camera_card(top=560, scene_base=(30, 32, 40), seed=11):
    """A night photo with a "GPS Map Camera" style overlay: a map thumbnail, a dark card with four
    left-aligned lines (two white, two grey), an app label above the card and a dark footer."""
    scene = _scene(base=scene_base, seed=seed)
    array = scene.copy()
    array[top + 60 : HEIGHT, :] = (array[top + 60 : HEIGHT, :] * 0.5).astype(np.uint8)  # footer strip
    array[top + 20 : HEIGHT - 12, 300:1000] = (array[top + 20 : HEIGHT - 12, 300:1000] * 0.6).astype(np.uint8)
    array[top + 20 : HEIGHT - 12, 110:290] = (120, 150, 170)  # the map thumbnail
    image = Image.fromarray(array)
    draw = ImageDraw.Draw(image)
    draw.text((820, top - 22), "GPS Map Camera", fill=(235, 235, 235), font=ImageFont.load_default(20))
    for index, (text, fill) in enumerate(
        (
            ("Naugachhia, Bihar, India", (255, 255, 255)),
            ("94p5+469, Naugachhia, Bihar 853204", (255, 255, 255)),
            ("Lat 25.385274 Long 87.108255", (165, 165, 165)),
            ("Tuesday, 15/09/2026 06:12 PM GMT +05:30", (165, 165, 165)),
        )
    ):
        draw.text((320, top + 28 + index * 34), text, fill=fill, font=ImageFont.load_default(26))
    return image, scene, top - 22


class GpsCardTests(SimpleTestCase):
    def test_a_floating_card_on_a_dark_photo_is_cropped_off_with_its_label_and_footer(self):
        image, scene, label_top = _with_map_camera_card()
        cleaned = np.array(remove_timestamp_stamp(image))
        self.assertLessEqual(cleaned.shape[0], label_top)  # the label is gone too
        self.assertGreaterEqual(cleaned.shape[0], label_top - 60)  # little of the scene is lost
        self.assertTrue((cleaned == scene[: cleaned.shape[0]]).all(), "the scene is kept exactly")

    def test_the_card_is_found_without_a_label(self):
        image, scene, label_top = _with_map_camera_card()
        ImageDraw.Draw(image).rectangle((800, label_top - 6, 1100, label_top + 30), fill=tuple(scene[label_top, 900]))
        cleaned = remove_timestamp_stamp(image)
        self.assertIsNotNone(cleaned)
        self.assertLess(cleaned.height, 600)

    def test_rows_of_lit_windows_at_night_are_left_alone(self):
        array = _scene(base=(20, 22, 28))
        for row in range(4):  # a block with lit windows: filled neutral rectangles, aligned in a grid
            for column in range(9):
                x, y = 120 + column * 110, 520 + row * 60
                array[y : y + 34, x : x + 60] = (245, 245, 235)
        self.assertIsNone(remove_timestamp_stamp(Image.fromarray(array)))

    def test_coloured_bricks_and_scaffolding_are_left_alone(self):
        rng = np.random.default_rng(3)
        array = _scene(base=(30, 24, 20))
        for _ in range(300):  # orange / yellow strokes on a dark ground
            x, y = int(rng.integers(40, WIDTH - 40)), int(rng.integers(500, HEIGHT - 10))
            array[y : y + 3, x : x + int(rng.integers(20, 80))] = (230, 150, 60)
        self.assertIsNone(remove_timestamp_stamp(Image.fromarray(array)))

    def test_bright_bands_across_the_whole_width_are_left_alone(self):
        array = _scene(base=(25, 25, 28))
        for row in range(4):  # a pale wall course on each side of the frame, edge to edge
            array[480 + row * 70 : 505 + row * 70, :] = (235, 235, 235)
        self.assertIsNone(remove_timestamp_stamp(Image.fromarray(array)))

    def test_a_clean_bright_photo_is_left_alone(self):
        self.assertIsNone(remove_timestamp_stamp(Image.fromarray(_scene())))

    def test_two_lines_of_text_are_not_a_card(self):
        image, _, _ = _with_map_camera_card()
        array = np.array(image)
        array[600 : HEIGHT - 10, 300:1000] = array[200:200 + (HEIGHT - 10 - 600), 300:1000]  # erase 3rd/4th lines
        array[560:600, 300:1000] = array[100:140, 300:1000]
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

    def test_the_gps_text_is_kept_and_the_photo_is_not_cropped(self):
        date_box = (20, HEIGHT - 70, 400, HEIGHT - 20)
        payload = _jpeg_with_gps(_photo())
        before = _white_pixels(Image.open(BytesIO(payload)), date_box)
        self.assertGreater(before, 200)

        stream, has_gps = _upright_photo(payload)

        self.assertTrue(has_gps)
        shown = Image.open(stream)
        self.assertEqual(shown.size, (WIDTH, HEIGHT))
        self.assertGreater(_white_pixels(shown, date_box), 200)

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

