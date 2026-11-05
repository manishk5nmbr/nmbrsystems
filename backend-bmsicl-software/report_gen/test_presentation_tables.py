"""Measured full-table slides: widths, font size, column parts, row pages and exact text.

No database: project rows are patched in, so these run as SimpleTestCase.
"""

import json
from io import BytesIO
from types import SimpleNamespace
from unittest import mock

import regex
from django.test import RequestFactory, SimpleTestCase
from pptx import Presentation
from pptx.util import Emu

from report_gen import pptx_table_layout as layout
from report_gen import presentations, views
from report_gen.presentations import (build_presentation_preview,
                                      presentation_pptx_bytes)

EPS = 1e-6
NAMES = [
    "150 Capacity Ayurvedic College, 200 Bedded Hospital, Hostel and Residence at Rajkiya "
    "Ayodhya Shivkumari Ayurved College and Hospital",
    "120 Capacity Ayurvedic College, 150 Bedded Ayurvedic Hospital and Other Building at "
    "Rajkiya Maharani Rameshwari Bhartiya Medical Science Institute",
    "120 Capacity Homeopathic College and Other Buildings at Rajkiya Rai Bahadur Tunki Sah "
    "RBTS Homeopathic Medical College and Hospital",
    "New Campus having 150 Capacity Rajkiya Tibbi College, 200 Bedded Hospital, Hostel and "
    "Residence at NMCH",
    "Bihar University of Health Sciences",
    "Civil Surgeon Office Building",
    "248 Bedded Dharmshala",
]
REMARKS = [
    "Work in Progress",
    "8th RA billpending in HQ, 9th RA Bill to be submitted.",
    "Revised amount= 120,95,70,500/- and E.O.T:- 20-09-2026",
    "",
    "work in progress",
    "Currently Work Stopped ( 2nd and 3rd RA Bill is Pending)",
    "( work slow due to prohibition of water Boring)",
]
GLANCE_12 = [
    "sl_no", "project_name", "district", "agency", "work_order_date", "aa_amount",
    "physical_pct", "expenditure", "expected_completion", "completion_date",
    "agreement_amount", "remarks",
]
HINDI = "स्वास्थ्य विभाग, बिहार सरकार द्वारा निर्मित मातृ एवं शिशु अस्पताल क्षेत्र स्त्री "
NO_SPACE_HINDI = "क्षेत्रस्त्रीस्वास्थ्यहिंदीकि" * 40
EMOJI = "\U0001F468‍\U0001F469‍\U0001F467 \U0001F1EE\U0001F1F3 \U0001F44D\U0001F3FD é "


def _project(index, **extra):
    row = {
        "id": index + 1,
        "project_name": NAMES[index % len(NAMES)],
        "district": ["Begusarai", "Darbhanga", "Muzaffarpur", "Patna"][index % 4],
        "agency": ["INSCPL & BRCC (JV)", "Shanti Construction Pvt Ltd", "B Rai Construction Company"][index % 3],
        "work_order_date": "",
        "aa_amount": "238.99",
        "physical_pct": "89%",
        "expenditure": "   ",
        "expected_completion": "31/12/2026",
        "completion_date": "15/02/2026",
        "agreement_amount": "252.2",
        "remarks": REMARKS[index % len(REMARKS)],
    }
    row.update(extra)
    return row


def _settings(columns, rows_limit=7, body=11, **slide):
    # The page always sends the full theme; export uses it as sent.
    return {
        "design_template": "classic_navy",
        "theme": {**presentations.DESIGN_TEMPLATES[0]["theme"], "body_font_size": body},
        "slides": [
            {
                "id": "glance",
                "layout": "full_table",
                "title": "Project At a Glance",
                "rows_limit": rows_limit,
                "sources": [{"type": "live_filters", "columns": columns}],
                **slide,
            }
        ],
    }


def _preview(projects, settings):
    with mock.patch.object(presentations, "_filtered_rows", return_value=(projects, {})):
        return build_presentation_preview("custom_deck", "Deck", None, {}, settings)


def _originals(projects, columns):
    headers, body = presentations._glance_table(projects, columns)
    return headers, body


def _table_shape(slide):
    return next(shape for shape in slide.shapes if shape.has_table)


def _boundaries(text):
    """Every grapheme-cluster boundary offset of ``text``."""
    out = {0}
    for match in regex.finditer(r"\X", text):
        out.add(match.end())
    return out


def _collect_pieces(slides, headers, rows, read_cell):
    """{(part headers, source row, column): [(piece, text)]} for content cells only.

    Identifier cells (repeated project name, "N (contd.)") are excluded; ``read_cell`` gives
    the text of a slide's cell, so the same check runs on the preview and on the .pptx.
    """
    pieces = {}
    for s_index, slide in enumerate(slides):
        identifiers = {tuple(cell) for cell in slide.get("identifier_cells") or []}
        part = tuple(slide["headers"])
        for r_index, ref in enumerate(slide.get("row_refs") or []):
            for c_index, header in enumerate(slide["headers"]):
                if (r_index, c_index) in identifiers:
                    continue
                key = (part, ref["index"], headers.index(header))
                pieces.setdefault(key, []).append((ref["piece"], read_cell(s_index, r_index, c_index)))
    return pieces


class LayoutWidthTests(SimpleTestCase):
    def test_blank_and_whitespace_values_add_no_width(self):
        headers = ["Name of Project", "Work Order"]
        long_rows = [[NAMES[0], value] for value in ("—", "   ", "", "—")]
        plan = layout.plan_table(headers, long_rows, font_size=11, max_rows=7)
        header_only = layout._measure_column("Work Order", []).widths(plan.font_size)[1]
        work_order = plan.parts[0].widths[1]
        name = plan.parts[0].widths[0]
        # Work Order keeps only what its header needs; the spare width goes to the long text.
        self.assertAlmostEqual(
            layout._measure_column("Work Order", ["—", "   ", ""]).widths(11)[1], header_only
        )
        self.assertLess(work_order, 1.0)
        self.assertGreater(name, 5 * work_order)

    def test_widths_follow_content_and_fill_the_table(self):
        headers, rows = _originals([_project(i) for i in range(7)], GLANCE_12)
        plan = layout.plan_table(headers, rows, font_size=11, max_rows=7)
        widths = dict(zip([headers[c] for c in plan.parts[0].columns], plan.parts[0].widths))
        self.assertEqual(max(widths, key=widths.get), "Name of Project")
        self.assertLess(widths["Sl. No."], widths["District"])
        self.assertAlmostEqual(sum(plan.parts[0].widths), layout.TABLE_WIDTH, places=6)
        self.assertGreater(len(set(round(w, 2) for w in widths.values())), 5)

    def test_header_words_are_never_broken_and_minimum_width_is_kept(self):
        headers, rows = _originals([_project(i) for i in range(7)], GLANCE_12)
        plan = layout.plan_table(headers, rows, font_size=11, max_rows=7)
        size = layout.header_size(plan.font_size)
        for part in plan.parts:
            for col, width in zip(part.columns, part.widths):
                word_em = layout._words(headers[col], True)[0]
                needed = word_em * size * layout.WIDTH_SAFETY / 72
                self.assertGreaterEqual(width - 2 * layout.CELL_MARGIN_X + EPS, needed, headers[col])
                self.assertGreaterEqual(width + EPS, layout.MIN_COLUMN_WIDTH)
                starts, _ = layout.wrap_lines(headers[col], width - 2 * layout.CELL_MARGIN_X, size, True)
                self.assertTrue(all(headers[col][s - 1].isspace() for s in starts[1:]), headers[col])


class LayoutFontAndColumnTests(SimpleTestCase):
    def test_selected_font_is_kept_when_columns_fit(self):
        plan = layout.plan_table(["District", "Physical %"], [["Patna", "40%"]], font_size=14, max_rows=7)
        self.assertEqual(plan.font_size, 14)
        self.assertEqual(len(plan.parts), 1)

    def test_font_shrinks_before_columns_split(self):
        # Fifteen money columns are too wide at 11pt but fit once the font is smaller.
        headers = [f"Amount {n}" for n in range(15)]
        rows = [["123,456.78"] * 15 for _ in range(4)]
        at_selected = {c: layout._measure_column(headers[c], [r[c] for r in rows]).widths(11) for c in range(15)}
        self.assertIsNone(layout._fit(at_selected, layout.TABLE_WIDTH))
        plan = layout.plan_table(headers, rows, font_size=11, max_rows=7)
        self.assertEqual(len(plan.parts), 1)
        self.assertLess(plan.font_size, 11)
        self.assertGreaterEqual(plan.font_size, layout.MIN_FONT_SIZE)

    def test_one_long_value_does_not_shrink_or_split_the_table(self):
        projects = [_project(i) for i in range(7)]
        headers, rows = _originals(projects, GLANCE_12)
        normal = layout.plan_table(headers, rows, font_size=11, max_rows=7, pinned=[0, 1])
        rows[3][GLANCE_12.index("remarks")] = "A very long remark about the site. " * 120
        outlier = layout.plan_table(headers, rows, font_size=11, max_rows=7, pinned=[0, 1], sl_col=0, name_col=1)
        self.assertEqual((outlier.font_size, len(outlier.parts)), (normal.font_size, len(normal.parts)))

    def test_split_by_width_keeps_pinned_columns_and_restores_the_font(self):
        headers = ["Sl. No.", "Name of Project"] + [f"Detail column {n}" for n in range(24)]
        groups = [None, None] + [f"g{n // 4}" for n in range(24)]
        rows = [[str(r + 1), NAMES[r]] + [f"Medium length detail text {r}-{n}" for n in range(24)] for r in range(5)]
        plan = layout.plan_table(headers, rows, font_size=11, max_rows=7, pinned=[0, 1], groups=groups)
        self.assertGreater(len(plan.parts), 1)
        self.assertEqual(plan.font_size, 11)  # splitting made room, so the selected size is used
        seen = []
        for part in plan.parts:
            self.assertEqual(part.columns[:2], [0, 1])
            self.assertLessEqual(sum(part.widths), layout.TABLE_WIDTH + EPS)
            seen += part.columns[2:]
            self.assertEqual(part.widths[:2], plan.parts[0].widths[:2])  # same width on every part
        self.assertEqual(seen, list(range(2, 26)))  # every column once, in the selected order
        for group in {g for g in groups if g}:
            members = [c for c, g in enumerate(groups) if g == group]
            homes = {i for i, part in enumerate(plan.parts) for c in members if c in part.columns}
            self.assertEqual(len(homes), 1, f"group {group} split across parts")

    def test_font_never_goes_below_minimum(self):
        headers = [f"Column {n}" for n in range(40)]
        rows = [["x" * 30] * 40 for _ in range(3)]
        plan = layout.plan_table(headers, rows, font_size=9, max_rows=7)
        self.assertGreaterEqual(plan.font_size, layout.MIN_FONT_SIZE)
        self.assertTrue(all(page.font_size >= layout.MIN_FONT_SIZE for page in plan.pages))


class LayoutPaginationTests(SimpleTestCase):
    def _room(self, plan, page, part):
        data = plan.render(page, part)
        used = data["header_height"] + data["band_height"] + sum(data["row_heights"])
        return used, layout.TABLE_BOTTOM - layout.TABLE_TOP - data["caption_height"]

    def test_max_rows_per_page_is_never_exceeded(self):
        rows = [[str(n + 1), "Patna"] for n in range(30)]
        plan = layout.plan_table(["Sl. No.", "District"], rows, font_size=11, max_rows=7)
        self.assertEqual([len(page.rows) for page in plan.pages], [7, 7, 7, 7, 2])

    def test_tall_rows_put_fewer_rows_on_a_page_and_every_page_fits(self):
        headers, rows = _originals([_project(i, remarks=HINDI * 6) for i in range(20)], GLANCE_12)
        plan = layout.plan_table(headers, rows, font_size=11, max_rows=15, pinned=[0, 1])
        self.assertTrue(any(len(page.rows) < 15 for page in plan.pages[:-1]))
        self.assertEqual([p.rows[0].index for p in plan.pages][0], 0)
        self.assertEqual([r.index for p in plan.pages for r in p.rows], list(range(20)))
        for page in plan.pages:
            for part in plan.parts:
                used, room = self._room(plan, page, part)
                self.assertLessEqual(used, room + EPS)

    def test_few_rows_stay_compact(self):
        plan = layout.plan_table(["District", "Physical %"], [["Patna", "40%"], ["Siwan", "80%"]], font_size=11, max_rows=7)
        data = plan.render(plan.pages[0], plan.parts[0])
        single = 11 * layout.LINE_HEIGHT / 72 + 2 * layout.CELL_MARGIN_Y + layout.ROW_PADDING
        self.assertEqual(len(data["row_heights"]), 2)
        for height in data["row_heights"]:
            self.assertAlmostEqual(height, single, places=3)
        used, room = self._room(plan, plan.pages[0], plan.parts[0])
        self.assertLess(used, room / 3)

    def test_row_slightly_too_tall_uses_a_smaller_font_on_its_own_slide(self):
        headers = ["Sl. No.", "Name of Project", "Remarks"]
        for repeats in range(40, 200, 4):
            rows = [["1", "Short", "Remark text that wraps across many lines " * repeats], ["2", "Next", "ok"]]
            plan = layout.plan_table(headers, rows, font_size=14, max_rows=7, sl_col=0, name_col=1)
            if plan.pages[0].font_size < 14:
                break
        else:
            self.fail("no remark length needed a smaller font")
        self.assertEqual(plan.font_size, 14)
        self.assertGreaterEqual(plan.pages[0].font_size, layout.MIN_FONT_SIZE)
        self.assertEqual([r.piece for page in plan.pages for r in page.rows], [0, 0])
        self.assertEqual([len(page.rows) for page in plan.pages], [1, 1])
        self.assertEqual(plan.pages[1].font_size, 14)


class LayoutUnicodeTests(SimpleTestCase):
    def test_wrap_breaks_only_at_grapheme_boundaries(self):
        for text in (NO_SPACE_HINDI, HINDI * 8, EMOJI * 30, "é" * 300, "a\r\nb" * 50):
            boundaries = _boundaries(text)
            for width in (0.3, 0.7, 1.5):
                starts, _ = layout.wrap_lines(text, width, 9)
                self.assertTrue(set(starts) <= boundaries, (text[:12], width))
                pieces = [text[a:b] for a, b in zip(starts, list(starts[1:]) + [len(text)])]
                self.assertEqual("".join(pieces), text)

    def test_hindi_conjuncts_and_emoji_stay_whole(self):
        for cluster in ("क्ष", "स्त्र", "कि", "é", "\U0001F468‍\U0001F469‍\U0001F467", "\U0001F1EE\U0001F1F3"):
            starts, _ = layout.wrap_lines(cluster * 50, 0.05, 12)
            self.assertTrue(all(s % len(cluster) == 0 for s in starts), cluster)


class LayoutContinuationTests(SimpleTestCase):
    HEADERS = ["Sl. No.", "Name of Project", "District", "Remarks"]

    def _plan(self, rows, **kwargs):
        options = dict(font_size=11, max_rows=7, pinned=[0, 1], sl_col=0, name_col=1)
        options.update(kwargs)
        return layout.plan_table(self.HEADERS, rows, **options)

    def _pieces(self, plan, index):
        return [r for page in plan.pages for r in page.rows if r.index == index]

    def test_very_long_row_continues_with_exact_text_and_identifiers(self):
        remark = (HINDI + EMOJI + "  two  spaces\nnew line ") * 25 + NO_SPACE_HINDI
        rows = [["1", NAMES[1], "Patna", "ok"], ["2", NAMES[0], "Darbhanga", remark], ["3", NAMES[4], "Siwan", "—"]]
        plan = self._plan(rows)
        pieces = self._pieces(plan, 1)
        self.assertGreater(len(pieces), 1)
        self.assertTrue(all(p.pieces == len(pieces) for p in pieces))
        for col in range(4):
            content = [p.cells[col] for p in pieces if col not in p.identifiers]
            self.assertEqual("".join(content), rows[1][col])
        self.assertEqual(pieces[0].identifiers, set())
        for piece in pieces[1:]:
            self.assertEqual(piece.identifiers, {0, 1})
            self.assertEqual(piece.cells[0], "2 (contd.)")
            self.assertEqual(piece.cells[1], NAMES[0])  # full name, never shortened
        offset = 0
        boundaries = _boundaries(remark)
        for piece in pieces:
            offset += len(piece.cells[3])
            self.assertIn(offset, boundaries)
        self.assertNotIn("…", "".join(p.cells[3] for p in pieces))
        self.assertTrue(all(page.font_size == layout.MIN_FONT_SIZE for page in plan.pages if page.rows[0].index == 1))
        self.assertEqual([r.index for page in plan.pages for r in page.rows if r.piece == 0], [0, 1, 2])
        for page in plan.pages:
            data = plan.render(page, plan.parts[0])
            used = data["header_height"] + sum(data["row_heights"])
            self.assertLessEqual(used, layout.TABLE_BOTTOM - layout.TABLE_TOP - data["caption_height"] + EPS)

    def test_caption_carries_the_name_when_the_name_column_is_absent(self):
        remark = HINDI * 120
        rows = [["1", "Patna", remark]]
        plan = layout.plan_table(["Sl. No.", "District", "Remarks"], rows, font_size=11, max_rows=7, sl_col=0, row_labels=[NAMES[2]])
        later = [page for page in plan.pages if page.rows[0].piece > 0]
        self.assertTrue(later)
        for page in later:
            self.assertEqual(page.caption, f"Continued: 1. {NAMES[2]}")
            self.assertEqual(page.rows[0].identifiers, {0})
        self.assertEqual("".join(p.rows[0].cells[2] for p in plan.pages), remark)

    def test_without_sl_no_the_marker_goes_in_the_title(self):
        remark = HINDI * 120
        plan = layout.plan_table(["District", "Remarks"], [["Patna", remark]], font_size=11, max_rows=7, row_labels=[NAMES[3]])
        later = [page for page in plan.pages if page.rows[0].piece > 0]
        self.assertTrue(later and all(page.continued for page in later))
        self.assertTrue(all(page.rows[0].identifiers == set() for page in later))
        self.assertEqual("".join(p.rows[0].cells[1] for p in plan.pages), remark)

    def test_name_that_itself_continues_is_identified_in_the_caption(self):
        # Six detail columns keep Name of Project at its capped width, so the name continues.
        headers = ["Sl. No.", "Name of Project"] + [f"Detail {n}" for n in range(6)]
        name = "Very long project name " * 220
        row = ["1", name] + ["Detail text for this column, about sixty characters long."] * 6
        plan = layout.plan_table(headers, [row], font_size=11, max_rows=7, pinned=[0, 1], sl_col=0, name_col=1)
        later = [page for page in plan.pages if page.rows[0].piece > 0]
        continuing = [page for page in later if page.rows[0].cells[1]]
        self.assertTrue(continuing)
        for page in continuing:
            self.assertNotIn(1, page.rows[0].identifiers)
            self.assertEqual(page.caption, f"Continued: 1. {name}")  # complete, never shortened
        self.assertEqual("".join(p.rows[0].cells[1] for p in plan.pages if 1 not in p.rows[0].identifiers), name)
        for page in plan.pages:
            data = plan.render(page, plan.parts[0])
            used = data["header_height"] + sum(data["row_heights"])
            self.assertLessEqual(used, layout.TABLE_BOTTOM - layout.TABLE_TOP - data["caption_height"] + EPS)


    def test_name_longer_than_a_slide_still_finishes_with_exact_text(self):
        name = "Extremely long project name " * 900
        remark = "Remark " * 3000
        plan = self._plan([["1", name, "Patna", remark]])
        pieces = self._pieces(plan, 0)
        self.assertGreater(len(pieces), 1)
        for col, original in enumerate(["1", name, "Patna", remark]):
            content = [p.cells[col] for p in pieces if col not in p.identifiers]
            self.assertEqual("".join(content), original)
        for page in plan.pages:
            self.assertNotIn("…", page.caption)
            self.assertIn(page.caption, ("", f"Continued: 1. {name}"))


class DeckTests(SimpleTestCase):
    def test_images_three_and_four_data_fits_one_slide(self):
        projects = [_project(i) for i in range(7)]
        preview = _preview(projects, _settings(GLANCE_12))
        tables = [s for s in preview["slides"] if s["type"] == "table"]
        self.assertEqual(len(tables), 1)
        self.assertEqual(len(tables[0]["rows"]), 7)
        self.assertEqual(len(tables[0]["headers"]), 12)
        deck = Presentation(BytesIO(presentation_pptx_bytes(preview)))
        shape = _table_shape(deck.slides[0])
        bottom = Emu(shape.top + sum(row.height for row in shape.table.rows)).inches
        self.assertLessEqual(bottom, layout.TABLE_BOTTOM + 0.001)

    def test_pptx_applies_the_measured_layout(self):
        preview = _preview([_project(i) for i in range(7)], _settings(GLANCE_12))
        slide_data = preview["slides"][0]
        deck = Presentation(BytesIO(presentation_pptx_bytes(preview)))
        table = _table_shape(deck.slides[0]).table
        for column, width in zip(table.columns, slide_data["col_widths"]):
            self.assertAlmostEqual(Emu(column.width).inches, width, places=3)
        for row, height in zip(list(table.rows)[1:], slide_data["row_heights"]):
            self.assertAlmostEqual(Emu(row.height).inches, height, places=3)
        cell = table.cell(1, 1)
        self.assertAlmostEqual(Emu(cell.margin_left).inches, layout.CELL_MARGIN_X, places=3)
        self.assertAlmostEqual(Emu(cell.margin_top).inches, layout.CELL_MARGIN_Y, places=3)
        self.assertEqual(cell.text_frame.paragraphs[0].runs[0].font.size.pt, slide_data["font_size"])

    def test_column_parts_show_the_same_rows_in_the_same_order(self):
        columns = [key for key, _label in presentations.GLANCE_COLUMNS[:38]]
        projects = [_project(i, location="Near the district hospital campus", fund="State plan scheme") for i in range(20)]
        preview = _preview(projects, _settings(columns, rows_limit=15))
        slides = preview["slides"]
        parts = len({tuple(s["headers"]) for s in slides})
        self.assertGreater(parts, 1)
        self.assertEqual(len(slides) % parts, 0)
        for start in range(0, len(slides), parts):
            group = slides[start : start + parts]
            refs = [s["row_refs"] for s in group]
            self.assertTrue(all(r == refs[0] for r in refs))
            self.assertEqual(group[0]["title"], "Project At a Glance")
            self.assertTrue(all(s["title"] == "Project At a Glance (contd.)" for s in group[1:]))
            self.assertTrue(all(s["headers"][:2] == ["Sl. No.", "Name of Project"] for s in group))
        order = [r["index"] for s in slides[::parts] for r in s["row_refs"]]
        self.assertEqual(order, list(range(20)))

    def test_exact_content_is_rebuilt_from_preview_and_pptx(self):
        long_remark = (HINDI + EMOJI + "  spaced  out\nsecond paragraph ") * 30 + NO_SPACE_HINDI
        projects = [_project(i) for i in range(5)]
        projects[2]["remarks"] = long_remark
        preview = _preview(projects, _settings(GLANCE_12))
        headers, originals = _originals(projects, GLANCE_12)
        slides = preview["slides"]
        self.assertGreater(len(slides), 2)

        deck = Presentation(BytesIO(presentation_pptx_bytes(preview)))
        tables = [_table_shape(slide).table for slide in deck.slides]

        def from_preview(s, r, c):
            return slides[s]["rows"][r][c]

        def from_pptx(s, r, c):
            return tables[s].cell(r + 1, c).text

        for reader in (from_preview, from_pptx):
            pieces = _collect_pieces(slides, headers, originals, reader)
            for (part, row, col), found in pieces.items():
                numbers = [n for n, _text in found]
                self.assertEqual(numbers, sorted(set(numbers)), "a piece appears twice")
                rebuilt = "".join(text for _n, text in sorted(found))
                self.assertEqual(rebuilt, originals[row][col], (reader.__name__, row, headers[col]))
            covered = {(row, col) for (_part, row, col) in pieces}
            self.assertEqual(covered, {(r, c) for r in range(5) for c in range(12)})

        # Identifiers are separate from content and exact: marker and full project name.
        for s_index, slide in enumerate(slides):
            for r_index, c_index in slide.get("identifier_cells") or []:
                ref = slide["row_refs"][r_index]
                self.assertGreater(ref["piece"], 0)
                header = slide["headers"][c_index]
                text = tables[s_index].cell(r_index + 1, c_index).text
                expected = f"{ref['index'] + 1} (contd.)" if header == "Sl. No." else NAMES[2]
                self.assertEqual(text, expected)
                run = tables[s_index].cell(r_index + 1, c_index).text_frame.paragraphs[0].runs[0]
                self.assertTrue(run.font.italic)
        all_text = "".join(cell.text for t in tables for row in t.rows for cell in row.cells)
        self.assertNotIn("…", all_text)

    def test_carriage_returns_are_never_split_apart(self):
        remark = "Line one\r\nLine two\r\n" * 400
        projects = [_project(0, remarks=remark)]
        preview = _preview(projects, _settings(GLANCE_12))
        _headers, originals = _originals(projects, GLANCE_12)
        pieces = [s["rows"][0][GLANCE_12.index("remarks")] for s in preview["slides"]]
        self.assertGreater(len(pieces), 1)
        # The register value is trimmed before it reaches any slide (unchanged behaviour).
        self.assertEqual("".join(pieces), originals[0][GLANCE_12.index("remarks")])
        self.assertTrue(all(not piece.endswith("\r") for piece in pieces))

    def test_no_rows_shows_the_note_below_a_compact_table(self):
        preview = _preview([], _settings(GLANCE_12))
        self.assertEqual(len(preview["slides"]), 1)
        self.assertEqual(preview["slides"][0]["note"], "No rows for this report source.")
        deck = Presentation(BytesIO(presentation_pptx_bytes(preview)))
        slide = deck.slides[0]
        table = _table_shape(slide)
        note = next(s for s in slide.shapes if s.has_text_frame and s.text_frame.text.startswith("No rows"))
        self.assertGreaterEqual(note.top, table.top + sum(row.height for row in table.table.rows))


class EndpointConsistencyTests(SimpleTestCase):
    def _post(self, view, body):
        request = RequestFactory().post(
            "/presentations/", data=json.dumps(body), content_type="application/json"
        )
        request.user = SimpleNamespace(is_authenticated=True)
        return view(request)

    def test_preview_and_download_have_the_same_slides(self):
        projects = [_project(i) for i in range(20)]
        projects[5]["remarks"] = HINDI * 140
        columns = [key for key, _label in presentations.GLANCE_COLUMNS[:30]]
        body = {"template": "custom_deck", "title": "Deck", "setup_filters": {}, "settings": _settings(columns, rows_limit=10)}
        with mock.patch.object(presentations, "_filtered_rows", return_value=(projects, {})):
            preview = json.loads(self._post(views.presentations_preview, body).content)
            response = self._post(views.presentations_export, body)
        self.assertEqual(response.status_code, 200)
        deck = Presentation(BytesIO(response.content))
        slides = preview["slides"]
        self.assertEqual(len(deck.slides), len(slides))
        for slide, data in zip(deck.slides, slides):
            table = _table_shape(slide).table
            self.assertEqual([c.text for c in table.rows[0].cells], data["headers"])
            body_rows = [[c.text for c in row.cells] for row in list(table.rows)[1:]]
            self.assertEqual(body_rows, data["rows"])
            titles = [s.text_frame.text for s in slide.shapes if s.has_text_frame]
            self.assertIn(data["title"], titles)


class UnchangedLayoutsTests(SimpleTestCase):
    def test_two_column_slides_keep_their_old_table(self):
        settings = {
            "design_template": "classic_navy",
            "slides": [
                {
                    "layout": "two_column",
                    "title": "Two reports",
                    "sources": [
                        {"type": "live_filters", "columns": ["sl_no", "project_name"]},
                        {"type": "live_filters", "columns": ["sl_no", "district"]},
                    ],
                }
            ]
        }
        preview = _preview([_project(i) for i in range(3)], settings)
        deck = Presentation(BytesIO(presentation_pptx_bytes(preview)))
        shapes = [s for s in deck.slides[0].shapes if s.has_table]
        self.assertEqual(len(shapes), 2)
        for shape in shapes:
            self.assertAlmostEqual(Emu(shape.width).inches, 6.1, places=2)
            self.assertAlmostEqual(Emu(shape.height).inches, 5.5, places=2)
            widths = {column.width for column in shape.table.columns}
            self.assertEqual(len(widths), 1)  # equal widths, as before
            tc_pr = shape.table.cell(1, 0)._tc.tcPr
            self.assertIsNone(tc_pr.get("marL") if tc_pr is not None else None)
        self.assertNotIn("col_widths", preview["slides"][0])

    def test_kpi_slides_keep_their_old_tables(self):
        settings = {
            "design_template": "classic_navy",
            "slides": [{"layout": "kpi_stack", "title": "Project", "sources": [{"type": "live_filters"}]}],
        }
        preview = _preview([_project(0)], settings)
        deck = Presentation(BytesIO(presentation_pptx_bytes(preview)))
        shapes = [s for s in deck.slides[0].shapes if s.has_table]
        self.assertEqual(len(shapes), 2)
        for shape in shapes:
            first, second = (Emu(c.width).inches for c in shape.table.columns)
            self.assertAlmostEqual(first, 6.0 * 0.46, places=2)
            self.assertAlmostEqual(second, 6.0 * 0.54, places=2)
