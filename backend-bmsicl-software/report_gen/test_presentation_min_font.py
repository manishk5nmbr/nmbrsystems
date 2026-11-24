"""The 12 pt body-font floor: what it does to long text, tall rows and photo room.

Text is shrunk down to 12 pt, never below. Past that, tables continue on further slides and
block slides and project slides also continue. Nothing is shortened or dropped.
No database: everything here is pure layout code, so these run as SimpleTestCase.
"""

from io import BytesIO
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase
from pptx import Presentation

from report_gen import pptx_design as design
from report_gen import pptx_inauguration as inauguration
from report_gen import pptx_table_layout as layout
from report_gen import presentations
from report_gen.pptx_design import REVIEW_KEY

EPS = 1e-6
REMARK = "Pending bill and revised estimate for the second phase of the work. "
HINDI = "स्वास्थ्य विभाग, बिहार सरकार द्वारा निर्मित मातृ एवं शिशु अस्पताल क्षेत्र स्त्री "
LONG_NAME = (
    "150 Capacity Ayurvedic College, 200 Bedded Hospital, Hostel and Residence at Rajkiya "
    "Ayodhya Shivkumari Ayurved College and Hospital"
)


class ThemeFloorTests(SimpleTestCase):
    def _body(self, value):
        return presentations._theme_for(REVIEW_KEY, {"body_font_size": value})["body_font_size"]

    def test_a_saved_size_below_the_floor_is_raised_to_12(self):
        for saved in (8, 10, 11, 0, -3):
            self.assertEqual(self._body(saved), 12, saved)

    def test_sizes_from_12_to_24_are_kept_and_larger_ones_capped(self):
        self.assertEqual(self._body(12), 12)
        self.assertEqual(self._body(18), 18)
        self.assertEqual(self._body(24), 24)
        self.assertEqual(self._body(60), 24)

    def test_a_missing_or_invalid_size_falls_back_to_a_valid_default(self):
        for saved in (None, "", "abc"):
            self.assertGreaterEqual(self._body(saved), 12, saved)

    def test_fitted_text_boxes_never_go_below_12(self):
        self.assertEqual(presentations._fit_font_size(REMARK * 400, 2.0, 0.5, 18), 12)
        self.assertEqual(presentations._fit_font_size("Short", 6.0, 1.0, 18), 18)


class BlockRemarksTests(SimpleTestCase):
    """Block slide: long remarks continue on further slides and are never shortened."""

    WIDTHS = [presentations.BLOCK_TABLE_WIDTH * share for share in presentations.BLOCK_COLUMN_SHARES]
    AVAILABLE = (
        presentations.BLOCK_TABLE_BOTTOM
        - presentations.BLOCK_TABLE_TOP
        - presentations.BLOCK_HEADER_HEIGHT
    )

    def _rows(self, count, remark):
        return [[str(n), f"Scope {n}", remark, f"{n}0%"] for n in range(1, count + 1)]

    def _page_height(self, page, size):
        return sum(presentations._block_row_height(row, self.WIDTHS, size) for row in page)

    def _joined(self, pages, scope):
        """The remark of one scope across all its pieces, in slide order."""
        return " ".join(
            row[2] for page in pages for row in page if row[1].removesuffix(" (contd.)") == scope
        )

    def test_short_rows_keep_a_large_font_on_one_slide_unchanged(self):
        rows = self._rows(2, "Work in progress")
        size, pages = presentations._block_pages(rows, self.WIDTHS)
        self.assertGreater(size, presentations.BLOCK_MIN_FONT)
        self.assertEqual(pages, [rows])

    def test_many_long_remarks_continue_on_more_slides_at_12pt(self):
        rows = self._rows(8, REMARK * 6)
        size, pages = presentations._block_pages(rows, self.WIDTHS)
        self.assertEqual(size, 12)
        self.assertGreater(len(pages), 1)
        for page in pages:
            self.assertLessEqual(self._page_height(page, size), self.AVAILABLE + EPS)

    def test_nothing_is_shortened_and_every_row_is_kept_in_order(self):
        rows = self._rows(8, REMARK * 6)
        _, pages = presentations._block_pages(rows, self.WIDTHS)
        shown = [row for page in pages for row in page]
        self.assertEqual([row[0] for row in shown], [row[0] for row in rows])
        for row in rows:
            self.assertEqual(self._joined(pages, row[1]), row[2])
        self.assertFalse(any("…" in row[2] for row in shown))

    def test_a_remark_taller_than_a_slide_is_split_with_the_exact_text(self):
        remark = " ".join(f"word{n}" for n in range(1500))
        rows = [["1", "Foundation", "Short note", "40%"], ["2", "Roof", remark, "10%"]]
        size, pages = presentations._block_pages(rows, self.WIDTHS)
        self.assertGreater(len(pages), 2)
        self.assertEqual(self._joined(pages, "Roof"), remark)
        pieces = [row for page in pages for row in page if row[1].startswith("Roof")]
        self.assertEqual(pieces[0][1], "Roof")
        self.assertTrue(all(row[1] == "Roof (contd.)" for row in pieces[1:]))
        self.assertTrue(all(row[3] == "10%" for row in pieces))
        for page in pages:
            self.assertLessEqual(self._page_height(page, size), self.AVAILABLE + EPS)

    def test_a_word_longer_than_a_line_is_cut_and_rejoins_exactly(self):
        word = "x" * 5000
        rows = [["1", "Roof", word, "10%"]]
        _, pages = presentations._block_pages(rows, self.WIDTHS)
        self.assertEqual("".join(row[2] for page in pages for row in page), word)

    def test_the_callers_rows_are_not_changed(self):
        rows = self._rows(8, REMARK * 6)
        snapshot = [list(row) for row in rows]
        presentations._block_pages(rows, self.WIDTHS)
        self.assertEqual(rows, snapshot)

    def test_the_deck_gets_continuation_slides_with_every_word(self):
        remark = " ".join(f"word{n}" for n in range(1500))
        scopes = {
            "Foundation": SimpleNamespace(progress_remarks="Done", progress_percent=40),
            "Roof": SimpleNamespace(progress_remarks=remark, progress_percent=10),
        }
        with mock.patch.object(
            presentations, "_load_block_groups", return_value=[("Hospital", "OPD Block", scopes, [])]
        ):
            deck = Presentation(BytesIO(presentations.blocks_pptx_bytes([{"id": 1}])))
        titles, text = [], []
        for slide in deck.slides:
            for shape in slide.shapes:
                if shape.has_table:
                    text += [shape.table.cell(r, 2).text for r in range(1, len(shape.table.rows))]
                elif shape.has_text_frame and shape.text_frame.text:
                    titles.append(shape.text_frame.text)
        self.assertGreater(len(deck.slides), 1)
        self.assertEqual(titles[0], "OPD Block")
        self.assertTrue(all(title == "OPD Block (contd.)" for title in titles[1:]))
        self.assertIn(remark, " ".join(text))
        self.assertNotIn("…", " ".join(text))


class KpiContinuationTests(SimpleTestCase):
    LEFT = [["Name of Agency", "INSCPL & BRCC (JV)"]] * 10
    RIGHT = [["Physical Progress (%)", "87%"]] * 4

    def _pages(self, remark, photo=True):
        return design.paginate_kpi(
            "Ayurvedic College, Begusarai", self.LEFT, self.RIGHT + [["Remarks", remark]],
            photo_area=photo, title_size=36, link_label="Back to top",
        )

    def _remark_text(self, pages):
        return " ".join(v for _t, _l, right, _a, _f in pages for k, v in right if k.startswith("Remarks"))

    def test_a_remark_that_fits_stays_on_one_slide_untouched(self):
        pages = self._pages(REMARK * 5)
        self.assertEqual(len(pages), 1)
        self.assertTrue(pages[0][4]["fits"])
        self.assertEqual(pages[0][2][-1][1], REMARK * 5)

    def test_a_long_remark_continues_instead_of_blocking(self):
        remark = " ".join(f"word{n}" for n in range(1200))
        pages = self._pages(remark)
        self.assertGreater(len(pages), 1)
        self.assertTrue(all(page[4]["fits"] for page in pages))
        self.assertEqual(self._remark_text(pages), remark)  # every word, in order, nothing cut

    def test_the_first_slide_keeps_everything_else_and_all_slides_stay_at_12pt(self):
        pages = self._pages(REMARK * 60)
        first = pages[0]
        self.assertEqual(first[1], [list(pair) for pair in self.LEFT])
        self.assertEqual(first[2][:4], [list(pair) for pair in self.RIGHT])
        self.assertTrue(first[3])  # the photo area is kept
        for _title, _left, _right, _area, fit in pages:
            self.assertEqual((fit["left_size"], fit["right_size"]), (12, 12))

    def test_continuation_slides_are_titled_and_have_no_left_table_or_photo(self):
        pages = self._pages(REMARK * 60)
        self.assertEqual(pages[0][0], "Ayurvedic College, Begusarai")
        for title, left, right, area, _fit in pages[1:]:
            self.assertEqual(title, "Ayurvedic College, Begusarai (contd.)")
            self.assertEqual(left, [])
            self.assertFalse(area)
            self.assertTrue(right[0][0].endswith("(contd.)"))

    def test_an_unbroken_word_is_cut_and_rejoins_exactly(self):
        word = "x" * 6000
        pages = self._pages(word)
        self.assertTrue(all(page[4]["fits"] for page in pages))
        self.assertEqual("".join(v for p in pages for k, v in p[2] if k.startswith("Remarks")), word)

    def test_the_callers_tables_are_not_changed(self):
        right = self.RIGHT + [["Remarks", REMARK * 60]]
        snapshot = [list(pair) for pair in right]
        design.paginate_kpi(
            "Title", self.LEFT, right, photo_area=True, title_size=36, link_label="Back to top"
        )
        self.assertEqual(right, snapshot)

    def test_only_a_slide_that_cannot_fit_even_after_continuing_is_reported(self):
        with mock.patch.object(design, "MAX_KPI_CONTINUATIONS", 1):
            pages = self._pages(REMARK * 600)
        self.assertFalse(pages[-1][4]["fits"])


class ColumnPlanFloorTests(SimpleTestCase):
    HEADERS = ["Sl. No.", "Name of Project", "District", "Remarks"]

    def _plan(self, rows, **kwargs):
        options = dict(font_size=12, max_rows=7, pinned=[0, 1], sl_col=0, name_col=1)
        options.update(kwargs)
        return layout.plan_table(self.HEADERS, rows, **options)

    def _page_fits(self, plan, page):
        widths = layout._column_widths(plan.parts)
        used = sum(
            layout._row_height(piece.cells, widths, page.font_size, plan.profile)
            for piece in page.rows
        )
        return used <= layout._available(plan, page.font_size) + EPS

    def test_shrinking_stops_at_12_for_any_requested_size_from_12_up(self):
        # The theme clamps the body size to 12-24, so 12 is the smallest size ever requested.
        rows = [["1", LONG_NAME, "Patna", REMARK * 30]]
        for requested in (12, 14, 18):
            plan = self._plan(rows, font_size=requested)
            self.assertGreaterEqual(plan.font_size, 12, requested)
            self.assertTrue(all(page.font_size >= 12 for page in plan.pages), requested)

    def test_a_dense_table_splits_instead_of_shrinking_and_keeps_all_text(self):
        headers = ["Sl. No.", "Name of Project"] + [f"Column {n}" for n in range(24)]
        rows = [
            [str(n + 1), LONG_NAME] + [f"Value {n}-{c} with some words" for c in range(24)]
            for n in range(5)
        ]
        plan = layout.plan_table(headers, rows, font_size=12, max_rows=7, pinned=[0, 1], sl_col=0, name_col=1)
        self.assertEqual(plan.font_size, 12)
        self.assertGreater(len(plan.parts), 1)  # width is solved by more slides, not a smaller font
        shown = {c for part in plan.parts for c in part.columns}
        self.assertEqual(shown, set(range(len(headers))))  # every column appears on some part
        texts = {piece.cells[c] for page in plan.pages for piece in page.rows for c in shown}
        self.assertTrue({row[c] for row in rows for c in range(len(headers))} <= texts)

    def test_a_tall_row_goes_on_its_own_pages_between_short_rows(self):
        remark = HINDI * 120
        rows = [
            ["1", "Short name", "Patna", "ok"],
            ["2", "Tall name", "Siwan", remark],
            ["3", "Other name", "Gaya", "fine"],
        ]
        plan = self._plan(rows, row_labels=["", "Tall name", ""])

        layout_of_pages = [[(r.index, r.piece) for r in page.rows] for page in plan.pages]
        self.assertEqual(layout_of_pages[0], [(0, 0)])  # the short row before it is closed off
        self.assertEqual(layout_of_pages[-1], [(2, 0)])  # the short row after it starts afresh
        middle = [item for page in layout_of_pages[1:-1] for item in page]
        self.assertTrue(all(index == 1 for index, _ in middle))
        self.assertEqual([piece for _, piece in middle], list(range(len(middle))))  # in order
        pieces = [r for page in plan.pages for r in page.rows if r.index == 1]
        self.assertEqual("".join(r.cells[3] for r in pieces), remark)  # joins to the original
        for page in plan.pages:
            self.assertTrue(self._page_fits(plan, page))
            self.assertGreaterEqual(page.font_size, 12)

    def test_a_row_that_just_fits_stays_with_the_rows_around_it(self):
        rows = [["1", "Short name", "Patna", "ok"], ["2", "Other name", "Siwan", "fine"]]
        plan = self._plan(rows)
        self.assertEqual([[r.index for r in page.rows] for page in plan.pages], [[0, 1]])

    def test_every_row_is_shown_once_and_in_order(self):
        rows = [
            ["1", "A", "Patna", "ok"],
            ["2", "B", "Siwan", HINDI * 90],
            ["3", "C", "Gaya", "ok"],
            ["4", "D", "Arwal", HINDI * 90],
            ["5", "E", "Buxar", "ok"],
        ]
        plan = self._plan(rows, row_labels=["", "B", "", "D", ""])
        first_pieces = [r.index for page in plan.pages for r in page.rows if r.piece == 0]
        self.assertEqual(first_pieces, [0, 1, 2, 3, 4])
        for page in plan.pages:
            self.assertTrue(self._page_fits(plan, page))


class PhotoRoomTests(SimpleTestCase):
    """Text may grow to 12 pt, but the photo area must keep its room and stay off the tables."""

    LEFT = [["Name of Agency", "INSCPL & BRCC (JV)"]] * 10
    RIGHT = [["Physical Progress (%)", "87%"]] * 4 + [["Remarks", "Work in progress"]]

    def _kpi(self, remark="Work in progress", photo=True):
        right = self.RIGHT[:4] + [["Remarks", remark]]
        return design.fit_kpi(
            "Ayurvedic College, Begusarai", self.LEFT, right,
            photo_area=photo, title_size=36, link_label="Back to top",
        )

    def test_both_tables_share_one_body_size_for_every_remark_length(self):
        for count in (0, 1, 8, 40, 100):
            fit = self._kpi(REMARK * count)
            if fit["fits"]:
                self.assertEqual(fit["left_size"], fit["right_size"], count)
                self.assertGreaterEqual(fit["left_size"], 12, count)

    def test_the_photo_keeps_its_minimum_and_a_gap_below_the_table(self):
        for count in (0, 1, 8, 40, 100):
            fit = self._kpi(REMARK * count)
            if not fit["fits"]:
                continue
            table_bottom = fit["table_top"] + sum(fit["right_heights"])
            self.assertGreaterEqual(fit["photo_top"] - table_bottom, design.KPI_PHOTO_GAP - 1e-3, count)
            self.assertGreaterEqual(fit["photo_height"], design.KPI_MIN_PHOTO - 1e-3, count)
            self.assertAlmostEqual(
                fit["photo_top"] + fit["photo_height"], design.TIMES_PROFILE.table_bottom, places=3
            )

    def test_a_remark_too_tall_for_the_photo_and_table_is_reported_not_squeezed(self):
        fit = self._kpi(REMARK * 600)
        self.assertFalse(fit["fits"])

    def test_without_a_photo_area_no_gap_or_minimum_photo_is_forced(self):
        fit = self._kpi(photo=False)
        self.assertTrue(fit["fits"])
        table_bottom = fit["table_top"] + sum(fit["right_heights"])
        self.assertLessEqual(table_bottom, design.TIMES_PROFILE.table_bottom + 1e-3)
        # No gap is added and the photo starts where the table ends, as before this PR.
        self.assertAlmostEqual(fit["photo_top"], table_bottom, places=3)

    def test_inauguration_photos_always_keep_room_when_the_text_fits(self):
        rows = [
            ["Short", "0.4283", "40.00%"],
            [LONG_NAME, "12.3456", "99.99%"],
            ["Name", "1.0000", "Pending bill and revised estimate. " * 6],
        ]
        for title, row in [(LONG_NAME, rows[1]), ("Short", rows[0]), ("Short", rows[2])]:
            fit = inauguration.fit_slide(title, row)
            if fit["fits"]:
                self.assertGreaterEqual(fit["photo_height"], 1.2, row)
                self.assertGreaterEqual(fit["font_size"], 12, row)
                self.assertLessEqual(fit["table_top"] + sum(fit["row_heights"]), inauguration.TABLE_BOTTOM + 1e-3)

    def test_the_inauguration_constants_guarantee_photo_room(self):
        # The tallest title plus the tallest table still leave at least 1.2 in for the photos.
        room = (
            inauguration.TABLE_BOTTOM
            - inauguration.TABLE_MAX
            - inauguration.SPACING
            - (inauguration.TITLE_TOP + inauguration.TITLE_MAX + inauguration.SPACING)
        )
        self.assertGreaterEqual(room, 1.2)

    def test_a_long_name_gets_a_wider_column_instead_of_blocking(self):
        name = " ".join(["Rajkiya Ayurvedic College and Hospital Building"] * 9)  # about 430 chars
        equal = inauguration.fit_slide(name, ["x", "0.4283", "40.00"])  # a short name fits equally
        self.assertTrue(equal["fits"])
        fit = inauguration.fit_slide(name, [name, "0.4283", "40.00"])
        self.assertTrue(fit["fits"])
        self.assertGreaterEqual(fit["font_size"], 12)
        self.assertEqual(len(set(equal["col_widths"])), 1)  # a normal name keeps equal columns
        self.assertGreater(fit["col_widths"][0], fit["col_widths"][1])
        self.assertAlmostEqual(sum(fit["col_widths"]), design.SLIDE_WIDTH - 2 * inauguration.SIDE, places=2)

    def test_inauguration_text_that_cannot_fit_at_12_is_reported(self):
        fit = inauguration.fit_slide("Short", ["Name", "1.0000", "Pending bill and revised estimate. " * 300])
        self.assertFalse(fit["fits"])
