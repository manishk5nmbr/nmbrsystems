"""TableProfile: today's values stay the default, and every value reaches the layout.

No database. The pinned numbers were captured from the layout before profiles existed.
"""

from dataclasses import fields, replace

from django.test import SimpleTestCase

from report_gen import pptx_table_layout as layout
from report_gen.pptx_table_layout import (CALIBRI_PROFILE, TableProfile,
                                          plan_table, text_height, wrap_lines)

HEADERS = ["Sl. No.", "Name of Project", "District", "Remarks"]
ROWS = [
    ["1", "150 Capacity Ayurvedic College, 200 Bedded Hospital, Hostel and Residence", "Begusarai", "Work in Progress"],
    ["2", "Civil Surgeon Office Building", "Darbhanga", "—"],
    ["3", "मातृ एवं शिशु अस्पताल भवन 🏥", "Patna", "8th RA bill pending in HQ, 9th RA Bill to be submitted."],
]
# 12 pt is the smallest body size the app now uses (the theme clamps to 12-24).
OPTIONS = dict(font_size=12, max_rows=7, pinned=[0, 1], sl_col=0, name_col=1)
TALL_ROW = ["1", "Short name", "Patna", "Remark text that keeps going. " * 400]
DOUBLED = tuple(width * 2 for width in CALIBRI_PROFILE.ascii_regular)
# One clearly different value per field; the keys must cover every TableProfile field.
CHANGES = {
    "table_top": 3.0,
    "table_width": 8.0,
    "table_bottom": 5.0,
    "cell_margin_x": 0.2,
    "cell_margin_y": 0.2,
    "row_padding": 0.2,
    "caption_gap": 0.5,
    "min_column_width": 1.5,
    "width_safety": 1.5,
    "line_height": 2.0,
    "tall_line_height": 3.0,
    "tab_em": 6.0,
    "ascii_regular": DOUBLED,
    "ascii_bold": tuple(width * 2 for width in CALIBRI_PROFILE.ascii_bold),
    "extra_widths": {},
    "header_delta": 3,
    "blank_values": ("",),
    "even_columns": True,
}


def _snapshot(plan):
    """Everything slides take from ``plan``, as comparable data."""
    out = [plan.font_size, [(part.columns, part.widths) for part in plan.parts]]
    for page in plan.pages:
        for part in plan.parts:
            out.append(plan.render(page, part))
    return out


def _fingerprint(profile):
    """Tables that between them reach every use of every profile field.

    Remarks of growing length and captions of growing length cross a wrap point whichever way
    a width changes; the category band and the continued rows cover the remaining heights.
    """
    headers = ["Sl. No.", "Name of Project", "Amount", "Work Order", "Remarks"]
    rows = [
        [str(n + 1), ROWS[0][1], "₹ 120.50", "—", "Phase one\tdone, " + "pending " * n]
        for n in range(20)
    ]
    table = plan_table(
        headers, rows, font_size=11, max_rows=15, pinned=[0, 1], has_band=True, profile=profile
    )
    labels = [ROWS[0][1] * repeats for repeats in (4, 5, 6, 7, 8)]
    continued = plan_table(
        ["Sl. No.", "District", "Remarks"],
        [[str(n + 1), "Patna", "कार्य प्रगति पर है " * 500] for n in range(len(labels))],
        font_size=11,
        max_rows=7,
        sl_col=0,
        row_labels=labels,
        profile=profile,
    )
    return _snapshot(table), _snapshot(continued)


class DefaultProfileTests(SimpleTestCase):
    def test_default_profile_holds_the_module_constants(self):
        profile = CALIBRI_PROFILE
        self.assertEqual(
            (profile.table_top, profile.table_width, profile.table_bottom),
            (layout.TABLE_TOP, layout.TABLE_WIDTH, layout.TABLE_BOTTOM),
        )
        self.assertEqual(
            (profile.cell_margin_x, profile.cell_margin_y, profile.row_padding),
            (layout.CELL_MARGIN_X, layout.CELL_MARGIN_Y, layout.ROW_PADDING),
        )
        self.assertEqual(
            (profile.caption_gap, profile.min_column_width, profile.width_safety),
            (layout.CAPTION_GAP, layout.MIN_COLUMN_WIDTH, layout.WIDTH_SAFETY),
        )
        self.assertEqual(
            (profile.line_height, profile.tall_line_height, profile.blank_values),
            (layout.LINE_HEIGHT, layout.TALL_LINE_HEIGHT, layout.BLANK_VALUES),
        )
        self.assertEqual(profile.header_delta, -1)

    def test_omitting_the_profile_means_the_default(self):
        plain = plan_table(HEADERS, ROWS, **OPTIONS)
        explicit = plan_table(HEADERS, ROWS, profile=CALIBRI_PROFILE, **OPTIONS)
        self.assertIs(plain.profile, CALIBRI_PROFILE)
        self.assertEqual(_snapshot(plain), _snapshot(explicit))

    def test_widths_and_heights_are_unchanged(self):
        plan = plan_table(HEADERS, ROWS, **OPTIONS)
        self.assertEqual((plan.font_size, len(plan.parts), len(plan.pages)), (12, 1, 1))
        self.assertEqual(
            plan.parts[0].widths,
            [0.48064863269023456, 6.425521961425016, 1.0857036376244136, 4.608125768260336],
        )
        data = plan.render(plan.pages[0], plan.parts[0])
        self.assertEqual(data["header_height"], 0.5367)
        self.assertEqual(data["band_height"], 0.0)
        self.assertEqual(data["row_heights"], [0.3333, 0.3333, 0.38])

    def test_continued_row_is_unchanged(self):
        plan = plan_table(HEADERS, [TALL_ROW], **OPTIONS)
        self.assertEqual(
            [(page.font_size, len(page.rows[0].cells[3])) for page in plan.pages],
            [(12, 3240), (12, 3240), (12, 3240), (12, 2280)],
        )
        self.assertEqual(plan.parts[0].widths[3], 9.19371900230866)
        self.assertEqual(plan.render(plan.pages[0], plan.parts[0])["row_heights"], [5.62])

    def test_text_measurements_are_unchanged(self):
        text = "Remark text that keeps going until the line must break somewhere"
        self.assertEqual(wrap_lines(text, 1.5, 11)[0], (0, 17, 39, 55))
        self.assertEqual(text_height("Patna", 1.0, 11), 0.31638888888888894)
        self.assertEqual(text_height("Patna", 1.0, 10, bold=True), 0.2994444444444444)
        self.assertEqual((layout.header_size(11), layout.header_size(8)), (12, 12))


class ProfileFieldTests(SimpleTestCase):
    def test_every_field_has_a_change_below(self):
        self.assertEqual(set(CHANGES), {item.name for item in fields(TableProfile)})

    def test_every_field_reaches_the_layout(self):
        baseline = _fingerprint(CALIBRI_PROFILE)
        for name, value in CHANGES.items():
            with self.subTest(field=name):
                changed = _fingerprint(replace(CALIBRI_PROFILE, **{name: value}))
                self.assertNotEqual(changed, baseline)

    def test_header_size_follows_the_profile_and_keeps_the_minimum(self):
        larger = replace(CALIBRI_PROFILE, header_delta=2)
        self.assertEqual(layout.header_size(12, larger), 14)
        smaller = replace(CALIBRI_PROFILE, header_delta=-4)
        self.assertEqual(layout.header_size(9, smaller), layout.MIN_FONT_SIZE)

    def test_blank_values_follow_the_profile(self):
        dash = replace(CALIBRI_PROFILE, blank_values=("", "—", "-"))
        self.assertFalse(layout.is_blank("-"))
        self.assertTrue(layout.is_blank("-", dash))


class ProfileCacheTests(SimpleTestCase):
    def test_profile_hashes_by_identity(self):
        # The width tables hold a dict: a value hash would fail, and would be slow on every call.
        self.assertIsInstance(hash(CALIBRI_PROFILE), int)
        self.assertNotEqual(replace(CALIBRI_PROFILE), CALIBRI_PROFILE)

    def test_profiles_never_share_cached_measurements(self):
        wide = replace(CALIBRI_PROFILE, ascii_regular=DOUBLED)
        text = "Measured with two profiles, one after the other"
        calls = (
            lambda profile: layout._cluster_width("a", False, profile),
            lambda profile: layout._tokens(text, False, profile),
            lambda profile: layout._words(text, False, profile),
            lambda profile: wrap_lines(text, 1.5, 11, False, profile),
        )
        for call in calls:
            first, second = call(CALIBRI_PROFILE), call(wide)
            self.assertNotEqual(first, second)
            self.assertEqual(call(CALIBRI_PROFILE), first)
            self.assertEqual(call(wide), second)
