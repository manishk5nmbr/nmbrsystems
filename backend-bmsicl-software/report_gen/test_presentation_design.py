"""BMSICL review design template. No database: project rows and photos are patched in."""

import base64
import json
import re
import zipfile
from datetime import date
from io import BytesIO
from types import SimpleNamespace
from unittest import mock

from django.test import RequestFactory, SimpleTestCase
from PIL import Image
from pptx import Presentation
from pptx.util import Emu

from report_gen import pptx_design as design
from report_gen import presentations, views
from report_gen.pptx_design import (REVIEW_KEY, REVIEW_TEMPLATE, TIMES_PROFILE,
                                    amount_display, fit_kpi, review_date)
from report_gen.presentations import (GLANCE_TITLE, _default_settings,
                                      build_presentation_preview,
                                      normalize_settings,
                                      presentation_pptx_bytes)

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
HINDI = "मातृ एवं शिशु अस्पताल भवन निर्माण 🏥 "
LONG_NAME = (
    "Construction of 500 Bedded Super Speciality Hospital Building including Trauma Centre, "
    "Mother and Child Health Wing and Allied Works at Government Medical College, Bettiah"
)
# A stored name from the register: much longer than a slide title line.
REGISTER_NAME = (
    "150 Capacity Ayurvedic College, 200 Bedded Hospital, Hostel and Residence at Rajkiya "
    "Ayodhya Shivkumari Ayurved College and Hospital"
)
COLUMNS = REVIEW_TEMPLATE["default_columns"]


def _project(index, **extra):
    row = {
        "id": index + 1,
        "project_name": f"Project {index + 1}",
        "district": ["Begusarai", "Darbhanga", "Patna"][index % 3],
        "agency": "INSCPL & BRCC (JV), Patna",
        "work_order_date": "25/11/2023",
        "completion_date": "24/05/2026",
        "expected_completion": "",
        "aa_amount": "238.99",
        "aa_date": "12/02/2022",
        "agreement_amount": "252.2",
        "physical_pct": "87%",
        "financial_pct": "82%",
        "expenditure": "189.97",
        "boq_amount": "",
        "nit_date": "",
        "eot_granted": "",
        "fund_requirement": "0.001094398",
        "remarks": "",
    }
    row.update(extra)
    return row


def _table_slide(columns=None, rows_limit=None, **slide):
    spec = {
        "id": "glance",
        "layout": "full_table",
        "title": "Project – At a glance",
        "sources": [{"type": "live_filters", "columns": columns or COLUMNS}],
        **slide,
    }
    if rows_limit is not None:
        spec["rows_limit"] = rows_limit
    return spec


def _kpi_slide(layout="kpi_photo"):
    return {
        "id": "kpi",
        "layout": layout,
        "title": "Project details",
        "sources": [{"type": "live_filters"}],
        "kpi_left": REVIEW_TEMPLATE["kpi_left"],
        "kpi_right": REVIEW_TEMPLATE["kpi_right"],
    }


def _settings(*slides, key=REVIEW_KEY):
    return {"design_template": key, "slides": list(slides)}


def _preview(projects, settings, consultants=None, photos=None, template="custom_deck", as_on=None):
    with (
        mock.patch.object(presentations, "_filtered_rows", return_value=(projects, {})),
        mock.patch.object(presentations, "_project_consultants", return_value=consultants or {}),
        mock.patch.object(presentations, "_latest_project_photos", return_value=photos or {}),
        mock.patch.object(presentations, "_load_photos_by_ids", return_value=[]),
    ):
        return build_presentation_preview(template, "Deck", as_on, {}, settings)


def _deck(preview):
    return Presentation(BytesIO(presentation_pptx_bytes(preview)))


def _table(slide, index=0):
    return [shape for shape in slide.shapes if shape.has_table][index]


class TextRuleTests(SimpleTestCase):
    def test_dates(self):
        self.assertEqual(review_date("11/12/2024"), "11-12-2024")
        self.assertEqual(review_date("2024-12-11"), "11-12-2024")
        self.assertEqual(review_date("not a date"), "not a date")
        self.assertEqual(review_date(""), "")

    def test_amount_format(self):
        for raw, shown in (
            ("800", "800"),
            ("800.00", "800"),
            ("12.345", "12.35"),
            ("12.5", "12.5"),
            ("0.10", "0.1"),
            ("0", "0"),
            ("0.00", "0"),
            ("0.001094398", "0.001094398"),
            ("-0.001", "-0.001"),
            ("n/a", "n/a"),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(amount_display(raw), shown)

    def test_table_labels_dates_and_blanks(self):
        slide = _preview([_project(0)], _settings(_table_slide()))["slides"][0]
        self.assertEqual(
            slide["headers"],
            [
                "Sl. NO", "District Name", "Name of Project", "Name of Agency",
                "Date of Work Order", "Date of Completion.(As per WO)",
                "Expected Date of Completion", "Amount of A.A (Rs. in Cr)",
                "Amount of Agreement", "Physical Progress (%)",
                "Financial Progress (Rs. in Cr)", "Remarks",
            ],
        )
        row = dict(zip(COLUMNS, slide["rows"][0]))
        self.assertEqual(row["work_order_date"], "25-11-2023")
        self.assertEqual(row["expected_completion"], "")
        self.assertEqual(row["remarks"], "")
        self.assertEqual(row["expenditure"], "189.97")  # Financial Progress (Rs. in Cr)

    def test_full_project_name_is_kept(self):
        slide = _preview([_project(0, project_name=LONG_NAME)], _settings(_table_slide()))["slides"][0]
        self.assertEqual(slide["rows"][0][COLUMNS.index("project_name")], LONG_NAME)

    def test_table_percent_cells_drop_their_sign(self):
        slide = _preview([_project(0)], _settings(_table_slide()))["slides"][0]
        row = dict(zip(COLUMNS, slide["rows"][0]))
        self.assertEqual(row["physical_pct"], "87")  # the header already says (%)

    def test_money_is_rounded_on_tables_and_project_slides(self):
        project = _project(
            0, aa_amount="1.1695", agreement_amount="4.32273036", expenditure="0.165",
            boq_amount="2.34567", nit_date="01/02/2024",
        )
        table = _preview([project], _settings(_table_slide()))["slides"][0]
        row = dict(zip(COLUMNS, table["rows"][0]))
        self.assertEqual(
            (row["aa_amount"], row["agreement_amount"], row["expenditure"]),
            ("1.17", "4.32", "0.17"),
        )
        slide = _preview([project], _settings(_kpi_slide()))["slides"][0]
        left, right = dict(slide["left"]), dict(slide["right"])
        self.assertEqual(left["Agreement Amount"], "4.32")
        self.assertEqual(left["Administrative Approval\n(Rs. in Cr) and date"], "1.17 / 12-02-2022")
        self.assertEqual(left["Estimate Amount/NIT date"], "2.35 / 01-02-2024")
        self.assertEqual(right["Financial Payment (Rs. in Cr)"], "0.17")

    def test_a_stage_amount_is_rounded_but_a_duration_is_not(self):
        columns = ["sl_no", "boq_amount", "duration_tentative"]
        project = _project(0, boq_amount="2.34567", duration_tentative="30.125")
        slide = _preview([project], _settings(_table_slide(columns=columns)))["slides"][0]
        self.assertEqual(slide["rows"][0], ["1", "2.35", "30.125"])


class RowLimitTests(SimpleTestCase):
    def _limit(self, key, value=None, layout="full_table"):
        slide = {"id": "s", "layout": layout, "sources": [{"type": "live_filters"}, {"type": "live_filters"}]}
        if value is not None:
            slide["rows_limit"] = value
        return normalize_settings(_settings(slide, key=key), "custom_deck")["slides"][0]["rows_limit"]

    def test_review_default_and_range(self):
        for layout in ("full_table", "two_column"):
            with self.subTest(layout=layout):
                self.assertEqual(self._limit(REVIEW_KEY, layout=layout), 6)
                self.assertEqual(self._limit(REVIEW_KEY, 3, layout), 5)
                self.assertEqual(self._limit(REVIEW_KEY, 5, layout), 5)
                self.assertEqual(self._limit(REVIEW_KEY, 12, layout), 12)
                self.assertEqual(self._limit(REVIEW_KEY, 50, layout), 15)

    def test_starter_and_added_slides_use_the_design_default(self):
        options = normalize_settings(
            {"design_template": REVIEW_KEY, "slides": [], "slide_count": 5}, "custom_deck"
        )
        limits = {slide["rows_limit"] for slide in options["slides"]}
        self.assertEqual(limits, {6})

    def test_pages_hold_six_rows_by_default(self):
        preview = _preview([_project(i) for i in range(13)], _settings(_table_slide()))
        self.assertEqual([len(slide["rows"]) for slide in preview["slides"]], [6, 6, 1])


class KpiFitTests(SimpleTestCase):
    LEFT = [["Name of Agency", "INSCPL & BRCC (JV)"]] * 10
    RIGHT = [["Physical Progress (%)", "87%"]] * 4 + [["Remarks", "Work in progress"]]

    def _fit(self, left=None, right=None, photo=True, title="Ayurvedic College, Begusarai"):
        return fit_kpi(
            title, left or self.LEFT, right or self.RIGHT,
            photo_area=photo, title_size=36, link_label="Back to top",
        )

    def test_normal_content_keeps_full_size(self):
        fit = self._fit()
        self.assertTrue(fit["fits"])
        self.assertEqual((fit["title_size"], fit["left_size"], fit["right_size"]), (32, 12, 12))

    def test_tables_and_photo_stay_on_the_slide(self):
        fit = self._fit()
        bottom = TIMES_PROFILE.table_bottom
        self.assertLessEqual(fit["table_top"] + sum(fit["left_heights"]), bottom + 1e-3)
        self.assertLessEqual(fit["table_top"] + sum(fit["right_heights"]), fit["photo_top"] + 1e-3)
        table_bottom = fit["table_top"] + sum(fit["right_heights"])
        self.assertGreaterEqual(fit["photo_top"] - table_bottom, 0.11)
        self.assertAlmostEqual(fit["photo_top"] + fit["photo_height"], bottom, places=3)

    def test_photo_shrinks_before_the_font(self):
        roomy = self._fit()
        remark = "Pending bill and revised estimate for the second phase. " * 8
        tighter = self._fit(right=self.RIGHT[:4] + [["Remarks", remark]])
        self.assertEqual(tighter["right_size"], 12)
        self.assertLess(tighter["photo_height"], roomy["photo_height"])
        self.assertGreaterEqual(tighter["photo_height"], design.KPI_MIN_PHOTO - 1e-6)

    def test_font_keeps_the_shared_minimum_and_minimum_photo(self):
        # About 1,100 characters: the photo shrinks to its minimum, the font stays at 12.
        remark = "Pending bill and revised estimate for the second phase. " * 20
        fit = self._fit(right=self.RIGHT[:4] + [["Remarks", remark]])
        self.assertTrue(fit["fits"])
        self.assertEqual((fit["left_size"], fit["right_size"]), (12, 12))
        self.assertGreaterEqual(fit["photo_height"], design.KPI_MIN_PHOTO - 1e-6)

    def test_content_that_cannot_fit_is_reported(self):
        remark = "Pending bill and revised estimate for the second phase. " * 400
        self.assertFalse(self._fit(right=self.RIGHT[:4] + [["Remarks", remark]])["fits"])

    def test_long_title_shrinks_and_the_bar_grows(self):
        fit = self._fit(title=LONG_NAME + ", West Champaran")
        self.assertTrue(fit["fits"])
        self.assertLess(fit["title_size"], 32)
        self.assertGreaterEqual(fit["title_size"], 14)
        self.assertLessEqual(fit["bar_height"], design.KPI_BAR_MAX + 1e-6)

    def test_a_title_that_wraps_uses_the_wrapped_size(self):
        fit = self._fit(title=f"{LONG_NAME[:90]}, Patna")
        self.assertLessEqual(fit["title_size"], design.KPI_TITLE_WRAP_SIZE)
        self.assertGreater(fit["bar_height"], design.KPI_BAR_MIN)

    def test_left_header_is_tall_unless_its_rows_need_the_height(self):
        self.assertAlmostEqual(self._fit()["left_heights"][0], design.KPI_LEFT_HEADER, places=3)
        crowded = [["Name of Agency", "Pending bill and revised estimate. " * 2]] * 10
        fit = self._fit(left=crowded)
        self.assertTrue(fit["fits"])
        self.assertLess(fit["left_heights"][0], design.KPI_LEFT_HEADER)

    def test_every_project_gets_exactly_one_slide(self):
        projects = [_project(0, project_name=LONG_NAME, remarks="Remark " * 60), _project(1)]
        preview = _preview(projects, _settings(_kpi_slide()))
        self.assertEqual(len(preview["slides"]), 2)
        self.assertFalse(preview["too_many"])
        self.assertEqual(preview["slides"][0]["right"][-1][1], ("Remark " * 60).strip())

    def test_a_huge_remark_continues_on_more_slides_and_does_not_block_the_deck(self):
        huge = " ".join(f"word{n}" for n in range(1500))
        projects = [_project(0, project_name="Sadar Hospital", remarks=huge), _project(1)]
        preview = _preview(projects, _settings(_kpi_slide()))
        self.assertFalse(preview["too_many"])
        slides = preview["slides"]
        first, *rest = [s for s in slides if s["title"].startswith("Sadar Hospital")]
        self.assertTrue(rest and all(s["continued"] for s in rest))
        self.assertTrue(all(s["fit"]["fits"] for s in slides))
        text = " ".join(v for s in [first, *rest] for k, v in s["right"] if k.startswith("Remarks"))
        self.assertEqual(text, huge)  # every word, in order
        self.assertEqual(sum(1 for s in slides if s.get("project_id")), 2)  # one link target each
        deck = _deck(preview)
        self.assertEqual(len(deck.slides), len(slides))

    def test_only_text_that_cannot_fit_even_after_continuing_blocks_and_names_the_project(self):
        huge = "Pending bill and revised estimate. " * 900
        projects = [_project(0, project_name="Sadar Hospital", remarks=huge), _project(1)]
        with mock.patch.object(design, "MAX_KPI_CONTINUATIONS", 1):
            preview = _preview(projects, _settings(_kpi_slide()))
        self.assertTrue(preview["too_many"])
        self.assertIn("Sadar Hospital", preview["message"])
        self.assertNotIn("Project 2", preview["message"])
        with self.assertRaises(ValueError):
            presentation_pptx_bytes(preview)

    def test_kpi_rows_values_and_consultants(self):
        consultants = {
            (1, "Design Consultant"): ["DDF"],
            (1, "Supervision Consultant"): ["Gian P Mathur", "Bureau Veritas"],
        }
        slide = _preview([_project(0)], _settings(_kpi_slide()), consultants)["slides"][0]
        left = dict(slide["left"])
        right = dict(slide["right"])
        self.assertEqual([row[0] for row in slide["left"]][:2], ["Name of Agency", "Administrative Approval\n(Rs. in Cr) and date"])
        self.assertEqual(left["Administrative Approval\n(Rs. in Cr) and date"], "238.99 / 12-02-2022")
        self.assertEqual(left["Estimate Amount/NIT date"], "")
        self.assertEqual(left["EOT Granted"], "")
        self.assertEqual(left["Design Consultant"], "DDF")
        self.assertEqual(left["Supervision Consultant"], "Gian P Mathur, Bureau Veritas")
        self.assertEqual(left["Fund Requirement\n(Rs. in Cr)"], "0.001094398")
        self.assertEqual(left["Work Order Date"], "25-11-2023")
        self.assertEqual(right["Financial Payment (Rs. in Cr)"], "189.97")
        self.assertEqual(right["Financial Progress (%)"], "82%")
        self.assertEqual(right["Physical Progress (%)"], "87%")

    def test_new_kpi_fields_do_not_shift_the_page_defaults(self):
        keys = [key for key, _label, _kind in presentations.KPI_FIELDS]
        self.assertEqual(keys[5], "ward_no")  # the page's left default is the first 6 fields
        self.assertEqual(keys[13], "nit_publish_date")  # and its right default the next 8
        self.assertEqual(keys[-7:], [
            "aa_with_date", "estimate_nit", "eot_granted",
            "design_consultant", "supervision_consultant", "fund_requirement",
            "number_of_beds",
        ])

    def test_labels_are_safe_for_the_browser_preview(self):
        for label in design.KPI_LABELS.values():
            self.assertNotRegex(label, r"[\x00-\x09\x0b-\x1f]")  # a browser draws these as a box

    def test_labels_break_where_the_reference_does(self):
        slide = _deck(_preview([_project(0)], _settings(_kpi_slide()))).slides[0]
        cell = _table(slide, 0).table.cell(6, 0)
        self.assertEqual(
            [paragraph.text for paragraph in cell.text_frame.paragraphs],
            ["Date of Completion", "(As per Contract)"],
        )

    def test_eot_shows_the_date_the_extension_runs_to(self):
        for extra, shown in (
            ({"supp_extension_till": "2026-06-20", "eot_granted": "Yes"}, "20-06-2026"),
            ({"eot_expected_completion": "2026-07-08", "eot_granted": "Yes"}, "08-07-2026"),
            (
                {
                    "supp_extension_till": "2026-06-20",
                    "eot_expected_completion": "2026-07-08",
                },
                "20-06-2026",
            ),
            ({"eot_granted": "Yes"}, "Yes"),
            ({}, ""),
        ):
            with self.subTest(extra=extra):
                slide = _preview([_project(0, **extra)], _settings(_kpi_slide()))["slides"][0]
                self.assertEqual(dict(slide["left"])["EOT Granted"], shown)

    def test_title_has_no_stray_comma_without_a_district(self):
        slide = _preview([_project(0, district="")], _settings(_kpi_slide()))["slides"][0]
        self.assertEqual(slide["title"], "Project 1")

    def test_a_project_with_no_photo_keeps_the_same_layout(self):
        photos = {1: {"id": 7, "project_id": 1}}
        with_photo, without = _preview(
            [_project(0), _project(1)], _settings(_kpi_slide()), photos=photos
        )["slides"]
        self.assertEqual(with_photo["fit"]["photo_top"], without["fit"]["photo_top"])
        self.assertEqual(with_photo["fit"]["right_heights"], without["fit"]["right_heights"])


class TwoColumnTests(SimpleTestCase):
    def _settings(self):
        slide = {
            "id": "two",
            "layout": "two_column",
            "title": "Two reports",
            "sources": [
                {"type": "live_filters", "columns": ["sl_no", "project_name", "district"]},
                {"type": "live_filters", "columns": ["sl_no", "agency", "remarks"]},
            ],
        }
        return _settings(slide)

    def test_rows_follow_the_limit_and_are_all_shown(self):
        preview = _preview([_project(i) for i in range(12)], self._settings())
        slides = preview["slides"]
        self.assertEqual(len(slides), 2)
        for side in ("left", "right"):
            numbers = [row[0] for slide in slides for row in slide[side]["rows"]]
            self.assertEqual(numbers, [str(n + 1) for n in range(12)])
            self.assertTrue(all(len(slide[side]["rows"]) <= 6 for slide in slides))

    def test_long_text_is_measured_inside_the_slide(self):
        projects = [_project(i, project_name=LONG_NAME, remarks="Remark text " * 40) for i in range(8)]
        for slide in _preview(projects, self._settings())["slides"]:
            for side in ("left", "right"):
                view = slide[side]
                if not view["rows"]:
                    continue
                bottom = design.HALF_PROFILE.table_top + view["caption_height"]
                bottom += view["header_height"] + sum(view["row_heights"])
                self.assertLessEqual(bottom, design.HALF_PROFILE.table_bottom + 1e-3)
                self.assertLessEqual(sum(view["col_widths"]), design.HALF_PROFILE.table_width + 1e-3)


class FullTableTests(SimpleTestCase):
    def test_table_stays_inside_the_slide_and_rows_fill_it(self):
        preview = _preview([_project(i, remarks=HINDI * 3) for i in range(11)], _settings(_table_slide()))
        full = preview["slides"][0]
        used = full["header_height"] + sum(full["row_heights"])
        room = TIMES_PROFILE.table_bottom - TIMES_PROFILE.table_top
        self.assertLessEqual(used, room + 1e-3)
        self.assertGreater(used, room * 0.75)
        short = _preview([_project(0)], _settings(_table_slide()))["slides"][0]
        bottom = TIMES_PROFILE.table_top + short["header_height"] + sum(short["row_heights"])
        self.assertLess(bottom, TIMES_PROFILE.table_bottom - 3)  # a short last page stays compact

    def test_a_page_of_short_rows_fills_the_slide(self):
        for count in (5, 6):
            with self.subTest(count=count):
                slide = _preview([_project(i) for i in range(count)], _settings(_table_slide()))["slides"][0]
                bottom = TIMES_PROFILE.table_top + slide["header_height"] + sum(slide["row_heights"])
                self.assertAlmostEqual(bottom, TIMES_PROFILE.table_bottom, places=2)

    def test_a_short_page_is_not_stretched_to_the_bottom(self):
        slide = _preview([_project(i) for i in range(4)], _settings(_table_slide()))["slides"][0]
        bottom = TIMES_PROFILE.table_top + slide["header_height"] + sum(slide["row_heights"])
        self.assertLess(bottom, TIMES_PROFILE.table_bottom - 0.5)

    def _widths(self, key=REVIEW_KEY, **extra):
        values = {"project_name": "HWC", "agency": "MAA Sarda construction", "remarks": "WIP", **extra}
        projects = [_project(i, **values) for i in range(6)]
        slide = _preview(projects, _settings(_table_slide(), key=key))["slides"][0]
        return dict(zip(COLUMNS, slide["col_widths"]))

    def test_spare_width_is_shared_so_long_text_wraps(self):
        widths = self._widths()
        self.assertLess(widths["agency"], 1.3)  # the reference deck's Agency column is 1.10in
        self.assertAlmostEqual(sum(widths.values()), TIMES_PROFILE.table_width, places=2)

    def test_a_blank_column_gets_the_same_share(self):
        widths = self._widths(work_order_date="")
        self.assertAlmostEqual(widths["work_order_date"], widths["agency"], places=2)

    def test_the_serial_column_stays_narrow(self):
        self.assertLess(self._widths()["sl_no"], 0.6)

    def test_long_project_names_keep_their_room(self):
        widths = self._widths(project_name=REGISTER_NAME)
        self.assertGreater(widths["project_name"], widths["agency"])

    def test_a_table_split_over_slides_still_spans_the_slide(self):
        keys = [key for key, _label in presentations.GLANCE_COLUMNS[:34]]
        slides = _preview([_project(0)], _settings(_table_slide(columns=keys)))["slides"]
        self.assertGreater(len(slides), 1)
        for slide in slides:
            self.assertAlmostEqual(sum(slide["col_widths"]), TIMES_PROFILE.table_width, places=2)

    def test_long_remark_still_continues_on_table_slides(self):
        remark = "The contractor reported a delay. " * 500
        slides = _preview([_project(0, remarks=remark)], _settings(_table_slide()))["slides"]
        self.assertGreater(len(slides), 1)
        column = COLUMNS.index("remarks")
        self.assertEqual("".join(s["rows"][0][column] for s in slides), remark.strip())

    def test_register_names_stay_whole_and_rows_grow_to_fit(self):
        projects = [_project(i, project_name=REGISTER_NAME) for i in range(6)]
        slides = _preview(projects, _settings(_table_slide()))["slides"]
        self.assertEqual(len(slides), 1)  # all six still share one slide, in all 12 columns
        slide = slides[0]
        self.assertEqual(len(slide["headers"]), 12)
        column = COLUMNS.index("project_name")
        self.assertTrue(all(row[column] == REGISTER_NAME for row in slide["rows"]))
        width = slide["col_widths"][column]
        needed = design.text_height(REGISTER_NAME, width, slide["font_size"], False, TIMES_PROFILE)
        self.assertGreater(needed, 0.5)  # the name wraps over several lines
        self.assertGreaterEqual(min(slide["row_heights"]), needed)
        used = slide["header_height"] + sum(slide["row_heights"])
        self.assertLessEqual(used, TIMES_PROFILE.table_bottom - TIMES_PROFILE.table_top + 1e-3)


class DrawingTests(SimpleTestCase):
    def setUp(self):
        self.projects = [_project(i) for i in range(3)]
        self.preview = _preview(
            self.projects,
            _settings(
                {"id": "cover", "layout": "cover", "title": "Cover"},
                _table_slide(),
                {"id": "sec", "layout": "section", "title": "Section"},
                _kpi_slide("kpi_stack"),
                {"id": "thanks", "layout": "thank_you", "title": "Thank You"},
            ),
        )
        self.deck = _deck(self.preview)
        self.slides = list(self.deck.slides)

    def test_every_slide_is_drawn(self):
        self.assertEqual(len(self.slides), len(self.preview["slides"]))

    def test_cells_are_written_in_schema_order(self):
        table = _table(self.slides[1]).table
        pr = table.cell(1, 1)._tc.find(A + "tcPr")
        self.assertEqual(
            [child.tag.split("}")[1] for child in pr],
            ["lnL", "lnR", "lnT", "lnB", "blipFill"],
        )
        head = table.cell(0, 1)._tc.find(A + "tcPr")
        self.assertEqual(head[-1].tag, A + "solidFill")
        self.assertEqual(head[-1][0].get("val"), "4472C4")
        self.assertEqual(pr.get("anchor"), "ctr")

    def test_table_uses_times_new_roman_and_centred_text(self):
        table = _table(self.slides[1]).table
        cell = table.cell(1, 2)
        paragraph = cell.text_frame.paragraphs[0]
        self.assertEqual(paragraph.runs[0].font.name, "Times New Roman")
        self.assertEqual(paragraph._p.find(A + "pPr").get("algn"), "ctr")
        self.assertEqual(paragraph.runs[0].font.size.pt, self.preview["slides"][1]["font_size"])
        header = table.cell(0, 2).text_frame.paragraphs[0].runs[0]
        self.assertEqual(header.font.size.pt, self.preview["slides"][1]["font_size"] + 2)

    def test_pptx_applies_the_measured_layout(self):
        data = self.preview["slides"][1]
        shape = _table(self.slides[1])
        for column, width in zip(shape.table.columns, data["col_widths"]):
            self.assertAlmostEqual(Emu(column.width).inches, width, places=3)
        for row, height in zip(list(shape.table.rows)[1:], data["row_heights"]):
            self.assertAlmostEqual(Emu(row.height).inches, height, places=3)
        self.assertEqual([c.text for c in shape.table.rows[0].cells], data["headers"])
        self.assertEqual([[c.text for c in r.cells] for r in list(shape.table.rows)[1:]], data["rows"])

    def test_title_bars_use_the_reference_colours(self):
        fills = {
            str(shape.fill.fore_color.rgb)
            for slide in self.slides
            for shape in slide.shapes
            if shape.shape_type == 1 and shape.fill.type == 1
        }
        self.assertTrue({"A9D18E", "DEEBF7"} <= fills)

    def test_cover_has_frame_art_and_date_only_line(self):
        cover = self.slides[0]
        pictures = [s for s in cover.shapes if s.shape_type == 13]
        self.assertEqual(len(pictures), 2)  # side art and the BMSICL logo
        self.assertAlmostEqual(Emu(pictures[0].left).inches, design.ART_LEFT, places=2)
        self.assertEqual(pictures[1].image.blob, design.DEFAULT_LOGO.read_bytes())
        frame = next(s for s in cover.shapes if s.shape_type == 1)
        self.assertEqual(frame.line.width.pt, 3)
        self.assertEqual(str(cover.background.fill.fore_color.rgb), "F2F2F2")

    def test_district_links_go_to_the_project_kpi_slide(self):
        table = _table(self.slides[1]).table
        column = COLUMNS.index("district")
        kpi_slides = self.slides[3:6]
        for row in range(3):
            run = table.cell(row + 1, column).text_frame.paragraphs[0].runs[0]
            link = run._r.find(A + "rPr").find(A + "hlinkClick")
            target = self.slides[1].part.related_part(link.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"))
            self.assertIs(target, kpi_slides[row].part)

    def test_kpi_slides_link_back_to_the_first_table(self):
        texts = {
            shape.text_frame.text: shape
            for shape in self.slides[3].shapes
            if shape.has_text_frame
        }
        run = texts["Back to top"].text_frame.paragraphs[0].runs[0]
        link = run._r.find(A + "rPr").find(A + "hlinkClick")
        target = self.slides[3].part.related_part(link.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"))
        self.assertIs(target, self.slides[1].part)

    def test_thank_you_is_a_blue_underlined_link_with_the_namaste_image(self):
        slide = self.slides[-1]
        self.assertEqual(sum(1 for s in slide.shapes if s.shape_type == 13), 2)
        box = next(s for s in slide.shapes if s.has_text_frame and s.text_frame.text == "Thank You")
        run = box.text_frame.paragraphs[0].runs[0]
        self.assertTrue(run.font.underline)
        self.assertEqual(str(run.font.color.rgb), "0563C1")
        self.assertIsNotNone(run._r.find(A + "rPr").find(A + "hlinkClick"))

    def test_deck_theme_sets_the_font_and_link_colours(self):
        with zipfile.ZipFile(BytesIO(presentation_pptx_bytes(self.preview))) as archive:
            names = [n for n in archive.namelist() if re.fullmatch(r"ppt/theme/theme\d+\.xml", n)]
            theme = archive.read(names[0]).decode("utf-8")
        self.assertRegex(theme, r'<a:minorFont>\s*<a:latin typeface="Times New Roman"')
        self.assertRegex(theme, r'<a:hlink>\s*<a:srgbClr val="0563C1"')

    def test_images_are_stored_once_in_the_file(self):
        projects = [_project(i) for i in range(30)]
        preview = _preview(projects, _settings(_table_slide()))
        with zipfile.ZipFile(BytesIO(presentation_pptx_bytes(preview))) as archive:
            media = [n for n in archive.namelist() if n.startswith("ppt/media/")]
        self.assertEqual(len(media), 1)

    def test_windows_line_breaks_are_real_breaks(self):
        preview = _preview(
            [_project(0, remarks="First line\r\nSecond line")], _settings(_table_slide())
        )
        column = COLUMNS.index("remarks")
        text = _table(_deck(preview).slides[0]).table.cell(1, column).text
        self.assertEqual(text, "First line\nSecond line")

    def test_a_chosen_logo_replaces_the_bmsicl_logo(self):
        stream = BytesIO()
        Image.new("RGB", (40, 20), "red").save(stream, format="PNG")
        logo = "data:image/png;base64," + base64.b64encode(stream.getvalue()).decode()
        settings = _settings({"id": "cover", "layout": "cover", "title": "Cover"})
        preview = _preview([_project(0)], {**settings, "logo_data_url": logo})
        pictures = [s for s in _deck(preview).slides[0].shapes if s.shape_type == 13]
        self.assertEqual(len(pictures), 2)
        self.assertNotEqual(pictures[1].image.blob, design.DEFAULT_LOGO.read_bytes())

    def test_project_values_use_the_reference_sizes(self):
        preview = _preview([_project(0, remarks="Work in progress")], _settings(_kpi_slide()))
        slide = _deck(preview).slides[0]
        left, right = _table(slide, 0).table, _table(slide, 1).table

        def size(table, row, column):
            return table.cell(row, column).text_frame.paragraphs[0].runs[0].font.size.pt

        self.assertEqual((size(left, 0, 0), size(left, 1, 0), size(left, 1, 1)), (14, 12, 12))
        self.assertEqual((size(right, 0, 0), size(right, 1, 0), size(right, 1, 1)), (14, 12, 12))
        self.assertEqual(right.cell(5, 0).text, "Remarks")
        self.assertEqual(size(right, 5, 1), 12)

    def _photo_area(self, slide, fit):
        box = (
            design.KPI_RIGHT[0], fit["photo_top"], sum(design.KPI_RIGHT[1]), fit["photo_height"]
        )
        found = [
            s for s in slide.shapes
            if abs(Emu(s.left + s.width / 2).inches - (box[0] + box[2] / 2)) < 0.01
            and abs(Emu(s.top + s.height / 2).inches - (box[1] + box[3] / 2)) < 0.01
            and not s.has_table
        ]
        self.assertEqual(len(found), 1)
        self.assertLessEqual(Emu(found[0].width).inches, box[2] + 0.01)
        self.assertLessEqual(Emu(found[0].height).inches, box[3] + 0.01)
        return found[0]

    def test_a_missing_photo_leaves_an_empty_framed_area(self):
        preview = _preview([_project(0)], _settings(_kpi_slide()))
        slide = _deck(preview).slides[0]
        self.assertFalse([s for s in slide.shapes if s.shape_type == 13])
        area = self._photo_area(slide, preview["slides"][0]["fit"])
        self.assertEqual(area.shape_type, 1)
        self.assertEqual(area.text_frame.text, "")

    def test_an_unreadable_photo_also_leaves_the_area_empty(self):
        photos = {1: {"id": 7, "project_id": 1}}
        preview = _preview([_project(0)], _settings(_kpi_slide()), photos=photos)
        with mock.patch.object(presentations, "_photo_stream", return_value=BytesIO(b"not an image")):
            slide = _deck(preview).slides[0]
        self.assertEqual(self._photo_area(slide, preview["slides"][0]["fit"]).shape_type, 1)

    def test_a_photo_sits_whole_inside_the_area(self):
        stream = BytesIO()
        Image.new("RGB", (400, 300), "blue").save(stream, format="JPEG")
        stream.seek(0)
        photos = {1: {"id": 7, "project_id": 1}}
        preview = _preview([_project(0)], _settings(_kpi_slide()), photos=photos)
        with mock.patch.object(presentations, "_photo_stream", return_value=stream):
            slide = _deck(preview).slides[0]
        self.assertEqual(self._photo_area(slide, preview["slides"][0]["fit"]).shape_type, 13)


class PhotoTests(SimpleTestCase):
    def _jpeg(self, size, orientation=None):
        stream = BytesIO()
        options = {}
        if orientation:
            exif = Image.Exif()
            exif[0x0112] = orientation
            options["exif"] = exif
        Image.new("RGB", size, "green").save(stream, format="JPEG", **options)
        return stream.getvalue()

    def test_phone_photos_are_turned_upright(self):
        stream, _has_gps = presentations._upright_photo(self._jpeg((40, 20), orientation=6))
        with Image.open(stream) as image:
            self.assertEqual(image.size, (20, 40))

    def test_large_photos_are_scaled_down(self):
        stream, _has_gps = presentations._upright_photo(self._jpeg((3200, 1600)))
        with Image.open(stream) as image:
            self.assertEqual(image.size, (1600, 800))

    def test_unreadable_files_return_none(self):
        self.assertIsNone(presentations._upright_photo(b"not an image"))


class DefaultDeckTests(SimpleTestCase):
    """What a deck holds when Step 3 is left as the page first shows it."""

    def _fixed(self, projects, template="custom_deck", **options):
        settings = {**_default_settings(template), "title": "Major Projects"}
        return _preview(projects, settings, template=template, **options)

    def test_custom_and_flagship_decks_follow_the_same_order(self):
        projects = [_project(i) for i in range(8)]
        for template in ("custom_deck", "flagship_review"):
            with self.subTest(template=template):
                slides = self._fixed(projects, template)["slides"]
                self.assertEqual(
                    [slide["type"] for slide in slides],
                    ["cover", "table", "table"] + ["kpi"] * 8 + ["cover"],
                )
                self.assertEqual(slides[0]["title"], "Major Projects")
                self.assertEqual(slides[1]["title"], GLANCE_TITLE)
                self.assertEqual(slides[1]["headers"][1], "District Name")
                self.assertEqual(slides[3]["variant"], "photo")
                self.assertEqual(slides[-1].get("role"), "thank_you")

    def test_all_selected_projects_share_one_summary(self):
        slides = self._fixed([_project(i) for i in range(8)])["slides"]
        rows = [row[0] for slide in slides if slide["type"] == "table" for row in slide["rows"]]
        self.assertEqual(rows, [str(n + 1) for n in range(8)])

    def test_step_3_choices_are_used(self):
        settings = _settings(_table_slide(title="Report 1", columns=["sl_no", "block"]))
        preview = _preview([_project(0)], {**settings, "title": "Deck"})
        self.assertEqual(preview["settings"]["design_template"], REVIEW_KEY)
        self.assertEqual(preview["slides"][0]["title"], "Report 1")
        self.assertEqual(preview["slides"][0]["headers"], ["Sl. NO", "Block"])

    def test_a_deck_saved_with_a_removed_design_opens_in_the_review_design(self):
        navy = {"title_color": "#1A365D", "table_header_color": "#1A365D", "title_font_size": 28}
        for key in ("classic_navy", "clean_slate", "forest_brief"):
            with self.subTest(key=key):
                saved = {**_settings(_table_slide(), key=key), "theme": navy}
                options = normalize_settings(saved, "custom_deck")
                self.assertEqual(options["design_template"], REVIEW_KEY)
                # The old design's colours and sizes go too: it looks like any review deck.
                self.assertEqual(options["theme"], normalize_settings(_settings(), "custom_deck")["theme"])

    def test_a_review_deck_keeps_its_own_colours(self):
        saved = {**_settings(_table_slide()), "theme": {"table_header_color": "#123456"}}
        self.assertEqual(normalize_settings(saved, "custom_deck")["theme"]["table_header_color"], "#123456")

    def test_a_typed_subtitle_replaces_the_date_on_the_cover(self):
        settings = {**_default_settings("custom_deck"), "title": "Deck", "subtitle": "Review meeting"}
        self.assertEqual(_preview([_project(0)], settings)["slides"][0]["subtitle"], "Review meeting")

    def test_the_page_gets_a_clear_error_for_a_blank_title(self):
        request = RequestFactory().post(
            "/presentations/",
            data=json.dumps({"template": "custom_deck", "settings": {}}),
            content_type="application/json",
        )
        request.user = SimpleNamespace(is_authenticated=True)
        response = views.presentations_preview(request)
        self.assertEqual(response.status_code, 400)
        self.assertIn("cover title", json.loads(response.content)["error"])

    def test_cover_shows_the_generation_date_not_the_as_on_date(self):
        with mock.patch.object(presentations.timezone, "localdate", return_value=date(2026, 11, 4)):
            preview = self._fixed([_project(0)], as_on=date(2026, 9, 16))
        self.assertEqual(preview["slides"][0]["subtitle"], "04-11-2026")

    def test_project_limit_defaults_to_the_maximum(self):
        settings = _default_settings("custom_deck")
        self.assertEqual(normalize_settings(settings, "custom_deck")["max_projects"], 80)
        preview = self._fixed([_project(i) for i in range(80)])
        self.assertFalse(preview["too_many"])

    def test_too_many_projects_block_the_download(self):
        preview = self._fixed([_project(i) for i in range(81)])
        self.assertTrue(preview["too_many"])
        self.assertIn("81", preview["message"])

    def test_the_limit_message_only_suggests_raising_it_below_the_maximum(self):
        projects = [_project(i) for i in range(81)]
        for limit, can_raise in ((40, True), (80, False), (200, False)):
            with self.subTest(limit=limit):
                settings = {**_default_settings("custom_deck"), "title": "Deck", "max_projects": limit}
                message = _preview(projects, settings)["message"]
                self.assertEqual("raise the limit" in message, can_raise)
                self.assertIn(f"Max projects is {min(limit, 80)}", message)

    def test_scheme_abstract_keeps_its_roll_up_in_the_review_look(self):
        projects = [_project(i, fund="State Fund", status="in_progress") for i in range(3)]
        preview = self._fixed(projects, "scheme_abstract")
        self.assertEqual(
            [slide["type"] for slide in preview["slides"]], ["cover", "table", "cover"]
        )
        self.assertEqual(preview["slides"][1]["rows"][0][1], "State Fund")
        self.assertEqual(preview["settings"]["design_template"], REVIEW_KEY)
        self.assertEqual(len(_deck(preview).slides), 3)

    def test_long_names_fit_on_their_project_slide(self):
        project = _project(
            0, project_name=REGISTER_NAME, agency="M/S R S Agrawal Infratech Private Limited."
        )
        preview = self._fixed([project])
        slide = next(item for item in preview["slides"] if item["type"] == "kpi")
        self.assertFalse(preview["too_many"])
        self.assertEqual(slide["title"], f"{REGISTER_NAME}, Begusarai")  # nothing shortened
        fit = slide["fit"]
        self.assertTrue(fit["fits"])
        self.assertGreater(fit["bar_height"], design.KPI_BAR_MIN)  # the title wraps
        self.assertGreaterEqual(fit["title_size"], 20)  # and stays readable
        self.assertLessEqual(fit["table_top"] + sum(fit["left_heights"]), TIMES_PROFILE.table_bottom + 1e-3)
        self.assertLessEqual(fit["photo_top"] + fit["photo_height"], TIMES_PROFILE.table_bottom + 1e-3)
