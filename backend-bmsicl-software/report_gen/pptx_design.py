"""BMSICL review design template: text rules, measurements and PowerPoint drawing.

Modelled on docs/PPT/GMCH Review PPT-16.09.2026.pptx. Only decks using this template reach this
module. Text rules and measurements run while the preview is built, so the preview keeps the same
slides as the file; colours, artwork and borders exist only in the PowerPoint.
"""

from __future__ import annotations

import re
from copy import deepcopy
from dataclasses import replace
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls, qn
from pptx.util import Inches, Pt

from .parser import parse_date
from .pptx_table_layout import (MIN_FONT_SIZE, TableProfile, header_size,
                                text_height, wrap_lines)

REVIEW_KEY = "bmsicl_review"
REVIEW_BLANK = ""
OTHER_BLANK = "—"
ASSETS = Path(__file__).resolve().parent / "data" / "pptx_review"
SIDE_ART = ASSETS / "side_art.png"
CELL_TEXTURE = ASSETS / "cell_texture.jpg"
THANK_YOU_IMAGE = ASSETS / "thank_you.jpg"
DEFAULT_LOGO = ASSETS / "bmsicl_logo.jpg"

FONT = "Times New Roman"
DATE_FONT = "Verdana"
BLACK = "000000"
WHITE = "FFFFFF"
SLIDE_GREY = "F2F2F2"
BAR_GREEN = "A9D18E"
BAR_BLUE = "DEEBF7"
KPI_HEADER = "8FAADC"
KPI_BAND = "DAE3F3"
LINK_COLOR = "0563C1"
FOLLOWED_LINK_COLOR = "954F72"
IDENTIFIER_COLOR = "5A6578"

SLIDE_WIDTH = 13.333
SLIDE_HEIGHT = 7.5
TITLE_LEFT = 0.12
TITLE_BAR_HEIGHT = 0.68
TITLE_MIN_SIZE = 12
TABLE_LEFT = 0.06
HALF_LEFT, HALF_RIGHT = 0.1, 6.83
HALF_LABEL_TOP = 0.74
# Rows grow to fill the slide like the reference, but a short last page stays compact.
MAX_ROW_STRETCH = 0.6
BORDER_EMU = 12700
LINK_WIDTH, WIDE_LINK_WIDTH = 1.7, 3.2
LINK_TOP, LINK_RIGHT = 0.02, 0.31

COVER_FRAME = (0.44, 0.2, 10.9, 7.13)
COVER_CENTRE = COVER_FRAME[0] + COVER_FRAME[2] / 2
COVER_LOGO_TOP = 1.2
COVER_LOGO_MAX = 1.75
ART_LEFT = 11.37

KPI_BAR_MIN, KPI_BAR_MAX = 0.47, 1.0
KPI_TITLE_MIN_SIZE = 14
KPI_TITLE_DROP = 4  # below the theme's title size
KPI_TITLE_WRAP_SIZE = 24  # a title too long for one line starts here, so wrapped titles match
KPI_GAP = 0.06
KPI_LEFT = (0.12, (1.99, 2.09))
KPI_RIGHT = (4.29, (2.92, 6.0))
KPI_LEFT_HEADER = 0.73
KPI_BODY_SIZE = 12  # one body size for both tables; the largest tried, and the floor
KPI_HEADER_RISE = 2  # header font above the body font
# (unused size offset, bold) of each table's value column; values share the body size.
KPI_LEFT_VALUES, KPI_RIGHT_VALUES = (2, False), (0, True)
KPI_MIN_PHOTO = 2.0
KPI_PHOTO_GAP = 0.12
# Crore amounts arrive unrounded. Listed by key: "Duration In Month" is also of kind "amount".
MONEY_KEYS = {
    "aa_amount",
    "revised_aa_amount",
    "agreement_amount",
    "revised_amount",
    "expenditure",
    "bill_amount_hq",
    "fund_requirement",
}
# Table headers already say %, so these cells drop their own sign; project slides keep it.
PERCENT_KEYS = {
    "physical_pct",
    "financial_pct",
    "previous_physical_pct",
    "previous_financial_pct",
    "difference_physical_pct",
    "difference_financial_pct",
}

# Advance widths in 1/1000 em for ASCII 32-126, from times.ttf / timesbd.ttf.
_TIMES_REGULAR = (
    250, 333, 408, 500, 500, 833, 778, 180, 333, 333, 500, 564, 250, 333, 250, 278, 500,
    500, 500, 500, 500, 500, 500, 500, 500, 500, 278, 278, 564, 564, 564, 444, 921, 722,
    667, 667, 722, 611, 556, 722, 722, 333, 389, 722, 611, 889, 722, 722, 556, 722, 667,
    556, 611, 722, 722, 944, 722, 722, 611, 333, 278, 333, 469, 500, 333, 444, 500, 444,
    500, 444, 333, 500, 500, 278, 278, 500, 278, 778, 500, 500, 500, 500, 333, 389, 278,
    500, 500, 722, 500, 500, 444, 480, 200, 480, 541,
)
_TIMES_BOLD = (
    250, 333, 555, 500, 500, 1000, 833, 278, 333, 333, 500, 570, 250, 333, 250, 278, 500,
    500, 500, 500, 500, 500, 500, 500, 500, 500, 333, 333, 570, 570, 570, 500, 930, 722,
    667, 722, 722, 667, 611, 778, 778, 389, 500, 778, 667, 944, 722, 778, 611, 778, 722,
    556, 667, 722, 722, 1000, 722, 722, 667, 333, 278, 333, 581, 500, 333, 500, 556, 444,
    556, 444, 333, 500, 556, 278, 333, 556, 278, 833, 556, 500, 556, 556, 444, 389, 333,
    556, 500, 722, 500, 500, 444, 394, 220, 394, 520,
)
_TIMES_EXTRA = {
    " ": (250, 250), "–": (500, 500), "—": (1000, 1000), "‘": (333, 333),
    "’": (333, 333), "“": (444, 500), "”": (444, 500), "•": (350, 350),
    "…": (1000, 1000), "₹": (500, 500), "°": (400, 400), "×": (564, 570),
    "÷": (549, 549), "±": (549, 549), "≤": (549, 549), "≥": (549, 549),
    "€": (500, 500), "£": (500, 500), "©": (760, 747), "®": (760, 747),
    "™": (980, 1000), "½": (750, 750), "¼": (750, 750), "¾": (750, 750),
}
TIMES_PROFILE = TableProfile(
    table_top=0.72,
    table_width=13.2,
    table_bottom=7.42,
    cell_margin_x=0.03,
    cell_margin_y=0.02,
    row_padding=0.03,
    caption_gap=0.04,
    min_column_width=0.4,
    width_safety=1.06,
    line_height=1.15,
    tall_line_height=1.5,
    tab_em=1.0,
    ascii_regular=_TIMES_REGULAR,
    ascii_bold=_TIMES_BOLD,
    extra_widths=_TIMES_EXTRA,
    header_delta=2,
    blank_values=(REVIEW_BLANK, OTHER_BLANK),
    even_columns=True,
)
HALF_PROFILE = replace(TIMES_PROFILE, table_top=1.1, table_width=6.4)

REVIEW_TEMPLATE = {
    "key": REVIEW_KEY,
    "name": "BMSICL review",
    "description": "Review deck look — green title bars, blue tables and orange side art.",
    "theme": {
        "title_color": "#000000",
        "text_color": "#000000",
        "accent_color": "#0563C1",
        "table_header_color": "#4472C4",
        "table_header_text_color": "#FFFFFF",
        "title_font_size": 36,
        "body_font_size": 12,
        "cover_title_size": 46,
        "as_on_font_size": 28,
    },
    "rows_limit": 6,
    "min_rows": 5,
    "logo_height_in": 1.6,
    "default_columns": [
        "sl_no",
        "district",
        "project_name",
        "agency",
        "work_order_date",
        "completion_date",
        "expected_completion",
        "aa_amount",
        "agreement_amount",
        "physical_pct",
        "expenditure",
        "remarks",
    ],
    "kpi_left": [
        "agency",
        "aa_with_date",
        "estimate_nit",
        "agreement_amount",
        "work_order_date",
        "completion_date",
        "eot_granted",
        "design_consultant",
        "supervision_consultant",
        "fund_requirement",
    ],
    "kpi_right": [
        "physical_pct",
        "financial_pct",
        "expenditure",
        "expected_completion",
        "remarks",
    ],
}
TABLE_LABELS = {
    "sl_no": "Sl. NO",
    "district": "District Name",
    "project_name": "Name of Project",
    "agency": "Name of Agency",
    "work_order_date": "Date of Work Order",
    "completion_date": "Date of Completion.(As per WO)",
    "expected_completion": "Expected Date of Completion",
    "aa_amount": "Amount of A.A (Rs. in Cr)",
    "agreement_amount": "Amount of Agreement",
    "physical_pct": "Physical Progress (%)",
    "expenditure": "Financial Progress (Rs. in Cr)",
    "remarks": "Remarks",
}
KPI_LABELS = {
    "agency": "Name of Agency",
    "aa_with_date": "Administrative Approval\n(Rs. in Cr) and date",
    "estimate_nit": "Estimate Amount/NIT date",
    "agreement_amount": "Agreement Amount",
    "work_order_date": "Work Order Date",
    "completion_date": "Date of Completion\n(As per Contract)",
    "eot_granted": "EOT Granted",
    "design_consultant": "Design Consultant",
    "supervision_consultant": "Supervision Consultant",
    "fund_requirement": "Fund Requirement\n(Rs. in Cr)",
    "physical_pct": "Physical Progress (%)",
    "financial_pct": "Financial Progress (%)",
    "expenditure": "Financial Payment (Rs. in Cr)",
    "expected_completion": "Expected Date of Completion",
    "remarks": "Remarks",
}
CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0B-\x1F]")
LINE_BREAKS_RE = re.compile(r"[\r\n\v]+")


def is_review(settings):
    return isinstance(settings, dict) and settings.get("design_template") == REVIEW_KEY


# ---- Text rules -----------------------------------------------------------------------------


def review_date(value):
    """DD-MM-YYYY; text that isn't a date stays as it is."""
    text = str(value or "").strip()
    parsed = parse_date(text) if text else None
    return parsed.strftime("%d-%m-%Y") if parsed else text


def amount_display(raw):
    """Up to 2 decimals without trailing zeros; a non-zero value that would round to 0.00
    keeps its stored digits, so a small amount is never shown as zero."""
    text = str(raw or "").strip()
    try:
        value = Decimal(text)
    except InvalidOperation:
        return text
    rounded = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if rounded == 0:
        return text if value != 0 else "0"
    return format(rounded.normalize(), "f")


def review_table(table, date_keys, money_keys, percent_keys):
    """A resolved report table with this template's column names, values and blanks."""
    headers = table.get("headers") or []
    keys = table.get("keys") or []
    if len(keys) != len(headers):
        keys = []
    rows = []
    for row in table.get("rows") or []:
        cells = []
        for index, value in enumerate(row):
            text = str(value)
            key = keys[index] if keys else None
            if text == OTHER_BLANK:
                text = REVIEW_BLANK
            elif key in date_keys:
                text = review_date(text)
            elif key in money_keys:
                text = amount_display(text)
            elif key in percent_keys:
                text = text.removesuffix("%")
            cells.append(text)
        rows.append(cells)
    labels = [TABLE_LABELS.get(key, header) for key, header in zip(keys, headers)]
    return {**table, "headers": labels or headers, "rows": rows}


def review_kpi(key, label, kind, value):
    """(label, value) for one KPI row."""
    label = KPI_LABELS.get(key, label)
    if value == OTHER_BLANK:
        return label, REVIEW_BLANK
    if kind == "date":
        return label, review_date(value)
    if key in MONEY_KEYS:
        return label, amount_display(value)
    return label, value


def kpi_overflow_message(names):
    listed = "; ".join(names[:5])
    if len(names) > 5:
        listed += f"; and {len(names) - 5} more"
    return (
        f"Project text does not fit on one slide for: {listed}. "
        "Shorten the long remark or name in the project record, then preview again."
    )


# ---- Measurements ---------------------------------------------------------------------------


def _text_lines_height(text, width, size, bold=False):
    starts, tall = wrap_lines(str(text), width, size, bold, TIMES_PROFILE)
    line = TIMES_PROFILE.tall_line_height if tall else TIMES_PROFILE.line_height
    return len(starts) * size * line / 72


def fit_size(text, width, height, start, floor, bold=False):
    """Largest size from ``start`` down to ``floor`` at which ``text`` fits; None when none does."""
    for size in range(int(start), int(floor) - 1, -1):
        if _text_lines_height(text, width, size, bold) <= height:
            return size
    return None


def stretch_rows(slide, profile=TIMES_PROFILE):
    """Spread spare height over the rows, as the reference tables fill their slide.

    A page below the design's minimum rows stays compact rather than getting very tall rows.
    """
    heights = slide.get("row_heights") or []
    if not heights or not slide.get("rows"):
        return slide
    used = sum(heights) + slide["header_height"] + slide["band_height"]
    used += slide.get("caption_height") or 0
    spare = profile.table_bottom - profile.table_top - used
    extra = max(spare, 0.0) / len(heights)
    if len(heights) < REVIEW_TEMPLATE["min_rows"]:
        extra = min(extra, MAX_ROW_STRETCH)
    slide["row_heights"] = [round(height + extra, 4) for height in heights]
    return slide


def table_links(slide, page_keys, projects):
    """[row, column, project id] for the district cells of a table slide."""
    if "district" not in page_keys:
        return []
    column = page_keys.index("district")
    links = []
    for r_index, ref in enumerate(slide.get("row_refs") or []):
        if ref["piece"] == 0 and ref["index"] < len(projects):
            project = projects[ref["index"]]
            project_id = project.get("id") if isinstance(project, dict) else None
            if project_id:
                links.append([r_index, column, project_id])
    return links


def _kpi_heights(pairs, widths, size, values):
    """[header, rows...] for one KPI table at ``size``."""
    profile = TIMES_PROFILE
    bold = values[1]
    header_font = size + KPI_HEADER_RISE
    heights = [
        max(
            text_height(text, width, header_font, True, profile)
            for text, width in zip(("Indicator", "Status / Remarks"), widths)
        )
    ]
    for label, value in pairs or [["", REVIEW_BLANK]]:
        heights.append(
            max(
                text_height(label, widths[0], size, False, profile),
                text_height(value, widths[1], size, bold, profile),
            )
        )
    return heights


def _kpi_pair_font(left, right, *, left_room, right_room):
    """Choose one body size that fits both KPI tables and leaves the photo area intact."""
    for size in range(KPI_BODY_SIZE, MIN_FONT_SIZE - 1, -1):
        left_heights = _kpi_heights(left, KPI_LEFT[1], size, KPI_LEFT_VALUES)
        right_heights = _kpi_heights(right, KPI_RIGHT[1], size, KPI_RIGHT_VALUES)
        if sum(left_heights) <= left_room + 1e-9 and sum(right_heights) <= right_room + 1e-9:
            return size, left_heights, right_heights
    return None


def _fill(heights, room):
    """Rows (never the header) grow to fill ``room``, up to the stretch limit."""
    rows = len(heights) - 1
    if rows < 1:
        return heights
    extra = min(max(room - sum(heights), 0.0) / rows, MAX_ROW_STRETCH)
    return heights[:1] + [height + extra for height in heights[1:]]


def fit_kpi(title, left, right, *, photo_area, title_size, link_label):
    """Fit one project on one slide, or report that it can't.

    In order: the title shrinks (its bar may grow), the photo area shrinks to KPI_MIN_PHOTO, then
    table fonts step down to 12pt. Text is never cut. ``photo_area`` keeps the area even for a
    project with no photo, so every project slide has the same layout.
    """
    link_width = LINK_WIDTH if len(link_label) <= 14 else WIDE_LINK_WIDTH
    title_width = SLIDE_WIDTH - 2 * TITLE_LEFT - link_width
    start = max(int(title_size) - KPI_TITLE_DROP, KPI_TITLE_MIN_SIZE)
    if len(wrap_lines(str(title), title_width, start, False, TIMES_PROFILE)[0]) > 1:
        start = min(start, KPI_TITLE_WRAP_SIZE)
    size = fit_size(title, title_width, KPI_BAR_MAX, start, KPI_TITLE_MIN_SIZE)
    result = {"fits": False, "title_width": round(title_width, 4)}
    if size is None:
        return result
    bar = max(KPI_BAR_MIN, _text_lines_height(title, title_width, size))
    top = bar + KPI_GAP
    room = TIMES_PROFILE.table_bottom - top
    reserved = KPI_MIN_PHOTO if photo_area else 0.0
    photo_gap = KPI_PHOTO_GAP if photo_area else 0.0
    pair_fit = _kpi_pair_font(
        left,
        right,
        left_room=room,
        right_room=room - reserved - photo_gap,
    )
    if pair_fit is None:
        return result
    shared_size, left_heights, right_heights = pair_fit
    left_size = right_size = shared_size
    if not photo_area:
        right_heights = _fill(right_heights, room)
    # The left header is tall like the reference, unless its rows need the height.
    spare = max(room - sum(left_heights), 0.0)
    left_heights[0] += min(max(KPI_LEFT_HEADER - left_heights[0], 0.0), spare)
    left_heights = _fill(left_heights, room)
    # With a photo area the right table was fitted into ``room - KPI_MIN_PHOTO - photo_gap``, so
    # the photo always gets at least KPI_MIN_PHOTO below it. Without one the photo has no height.
    photo_top = top + sum(right_heights) + photo_gap
    return {
        **result,
        "fits": True,
        "title_size": size,
        "bar_height": round(bar, 4),
        "table_top": round(top, 4),
        "left_size": left_size,
        "right_size": right_size,
        "left_heights": [round(height, 4) for height in left_heights],
        "right_heights": [round(height, 4) for height in right_heights],
        "photo_top": round(photo_top, 4),
        "photo_height": round(TIMES_PROFILE.table_bottom - photo_top, 4),
    }


KPI_CONTINUED = "(contd.)"
MAX_KPI_CONTINUATIONS = 40


def _text_pieces(text):
    """Words with their trailing spaces (a word over 80 characters is cut), so pieces rejoin."""
    return re.findall(r"\S{1,80}\s*|\s+", text)


def paginate_kpi(title, left, right, *, photo_area, title_size, link_label, _depth=0):
    """[(title, left, right, photo_area, fit)]: one entry per slide a project needs.

    A project that fits on one slide returns one entry. Otherwise the longest values are cut
    between words, keeping as much as fits on this slide, and the rest continues on a following
    slide (right table only, no photo area). Text is never shortened. Only a project that cannot
    fit even then comes back once with ``fit["fits"]`` False.
    """

    def fit(left_pairs, right_pairs, area, name):
        return fit_kpi(
            name, left_pairs, right_pairs, photo_area=area, title_size=title_size,
            link_label=link_label,
        )

    left = [list(pair) for pair in left]
    right = [list(pair) for pair in right]
    first = fit(left, right, photo_area, title)
    if first["fits"] or _depth >= MAX_KPI_CONTINUATIONS:
        return [(title, left, right, photo_area, first)]
    work_left = [list(pair) for pair in left]
    work_right = [list(pair) for pair in right]
    pairs = [pair for pair in work_left + work_right if isinstance(pair[1], str)]
    tails, current = [], first
    for pair in sorted(pairs, key=lambda item: len(item[1]), reverse=True):
        pieces = _text_pieces(pair[1])
        if len(pieces) < 2:
            continue

        def fits_with(count):
            pair[1] = "".join(pieces[:count]).rstrip()
            return fit(work_left, work_right, photo_area, title)

        low, high = 1, len(pieces) - 1
        keep = low
        if fits_with(low)["fits"]:
            while low < high:  # the largest head that still fits
                middle = (low + high + 1) // 2
                if fits_with(middle)["fits"]:
                    low = middle
                else:
                    high = middle - 1
            keep = low
        current = fits_with(keep)
        tails.append([f"{pair[0]} {KPI_CONTINUED}", "".join(pieces[keep:]).strip()])
        if current["fits"]:
            break
    if not current["fits"]:
        return [(title, left, right, photo_area, first)]
    rest_title = title if title.endswith(KPI_CONTINUED) else f"{title} {KPI_CONTINUED}"
    more = paginate_kpi(
        rest_title, [], tails, photo_area=False, title_size=title_size,
        link_label=link_label, _depth=_depth + 1,
    )
    return [(title, work_left, work_right, photo_area, current), *more]


# ---- Drawing --------------------------------------------------------------------------------


def _rgb(value):
    return RGBColor.from_string(value)


def _theme_color(theme, key, fallback):
    text = str(theme.get(key) or "").lstrip("#")
    return text.upper() if re.fullmatch(r"[0-9a-fA-F]{6}", text) else fallback


def _props(size, color, *, bold=False, italic=False):
    """A styled ``a:rPr`` to copy onto each run of a cell."""
    return parse_xml(
        f'<a:rPr {nsdecls("a")} lang="en-IN" sz="{int(size * 100)}" b="{int(bold)}" '
        f'i="{int(italic)}"><a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
        f'<a:latin typeface="{FONT}"/></a:rPr>'
    )


def _borders():
    """Black cell borders. They must come before the fill inside ``a:tcPr``."""
    return [
        parse_xml(
            f'<a:{side} {nsdecls("a")} w="{BORDER_EMU}" cap="flat" cmpd="sng" algn="ctr">'
            f'<a:solidFill><a:srgbClr val="{BLACK}"/></a:solidFill><a:prstDash val="solid"/>'
            f"</a:{side}>"
        )
        for side in ("lnL", "lnR", "lnT", "lnB")
    ]


def _solid(color):
    return parse_xml(
        f'<a:solidFill {nsdecls("a")}><a:srgbClr val="{color}"/></a:solidFill>'
    )


def _texture(slide):
    _image_part, r_id = slide.part.get_or_add_image_part(str(CELL_TEXTURE))
    return parse_xml(
        f'<a:blipFill {nsdecls("a", "r")}><a:blip r:embed="{r_id}"/>'
        '<a:tile tx="0" ty="0" sx="100000" sy="100000" flip="none" algn="tl"/></a:blipFill>'
    )


def _write_cell(tc, text, props, align, fill, borders, margins):
    """Write one cell's XML directly: font setters and cell lookups are slow on big decks."""
    tx_body = tc.get_or_add_txBody()
    for paragraph in tx_body.findall(qn("a:p")):
        tx_body.remove(paragraph)
    size = props.get("sz")
    for p_text in str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        paragraph = etree.SubElement(tx_body, qn("a:p"))
        etree.SubElement(paragraph, qn("a:pPr")).set("algn", align)
        for index, r_text in enumerate(p_text.split("\v")):
            if index:
                etree.SubElement(etree.SubElement(paragraph, qn("a:br")), qn("a:rPr")).set("sz", size)
            if r_text:
                run = etree.SubElement(paragraph, qn("a:r"))
                run.append(deepcopy(props))
                etree.SubElement(run, qn("a:t")).text = CTRL_CHARS_RE.sub(
                    lambda match: "_x%04X_" % ord(match.group()), r_text
                )
        etree.SubElement(paragraph, qn("a:endParaRPr")).set("sz", size)
    tc_pr = tc.get_or_add_tcPr()
    for name, value in margins:
        tc_pr.set(name, value)
    for element in borders:
        tc_pr.append(deepcopy(element))
    tc_pr.append(deepcopy(fill))


def _margins():
    x = str(int(Inches(TIMES_PROFILE.cell_margin_x)))
    y = str(int(Inches(TIMES_PROFILE.cell_margin_y)))
    return (("marL", x), ("marR", x), ("marT", y), ("marB", y), ("anchor", "ctr"))


def _new_table(slide, left, top, widths, heights):
    """A table with sizes written straight to the XML (python-pptx's setters re-sum every time)."""
    shape = slide.shapes.add_table(
        len(heights), len(widths), Inches(left), Inches(top), Inches(sum(widths)), Inches(sum(heights))
    )
    tbl = shape.table._tbl
    tbl.tblPr.set("bandRow", "0")
    for grid_col, width in zip(tbl.tblGrid.gridCol_lst, widths):
        grid_col.w = Inches(width)
    for tr, height in zip(tbl.tr_lst, heights):
        tr.h = Inches(height)
    return tbl


def _draw_table(slide, view, left, top, theme):
    """Draw a measured table; returns its ``a:tbl``, or None when it has no columns."""
    headers = view.get("headers") or []
    if not headers:
        return None
    rows = view.get("rows") or []
    body = rows or [[REVIEW_BLANK] * len(headers)]
    size = int(view["font_size"])
    heights = [float(view["header_height"])]
    heights += [float(height) for height in view.get("row_heights") or []]
    tbl = _new_table(slide, left, top, view["col_widths"], heights)
    borders = _borders()
    margins = _margins()
    head_color = _theme_color(theme, "table_header_text_color", WHITE)
    head_props = _props(header_size(size, TIMES_PROFILE), head_color, bold=True)
    head_fill = _solid(_theme_color(theme, "table_header_color", "4472C4"))
    body_props = _props(size, _theme_color(theme, "text_color", BLACK))
    identifier_props = _props(size, IDENTIFIER_COLOR, italic=True)
    texture = _texture(slide)
    identifiers = {tuple(cell) for cell in view.get("identifier_cells") or []}
    trs = tbl.tr_lst
    for tc, text in zip(trs[0].tc_lst, headers):
        _write_cell(tc, text, head_props, "ctr", head_fill, borders, margins)
    for r_index, (tr, row) in enumerate(zip(trs[1:], body)):
        for c_index, (tc, text) in enumerate(zip(tr.tc_lst, row)):
            props = identifier_props if (r_index, c_index) in identifiers else body_props
            _write_cell(tc, text, props, "ctr", texture, borders, margins)
    return tbl


def _draw_kpi_table(slide, pairs, left, top, widths, heights, size, values, theme):
    tbl = _new_table(slide, left, top, widths, heights)
    borders = _borders()
    margins = _margins()
    bold = values[1]
    head_props = _props(size + KPI_HEADER_RISE, WHITE, bold=True)
    text_color = _theme_color(theme, "text_color", BLACK)
    label_props = _props(size, text_color)
    head_fill = _solid(KPI_HEADER)
    band_fills = (_solid(KPI_BAND), _solid(WHITE))
    trs = tbl.tr_lst
    for tc, text in zip(trs[0].tc_lst, ("Indicator", "Status / Remarks")):
        _write_cell(tc, text, head_props, "ctr", head_fill, borders, margins)
    for index, (tr, (label, value)) in enumerate(zip(trs[1:], pairs or [["", REVIEW_BLANK]])):
        fill = band_fills[index % 2]
        cells = tr.tc_lst
        value_props = _props(size, text_color, bold=bold)
        _write_cell(cells[0], label, label_props, "l", fill, borders, margins)
        _write_cell(cells[1], value, value_props, "ctr", fill, borders, margins)


def _text(
    slide,
    left,
    top,
    width,
    height,
    text,
    *,
    size,
    bold=False,
    italic=False,
    underline=False,
    color=BLACK,
    font=FONT,
    align=PP_ALIGN.LEFT,
    anchor=MSO_ANCHOR.MIDDLE,
):
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    frame = box.text_frame
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    frame.vertical_anchor = anchor
    paragraph = frame.paragraphs[0]
    paragraph.alignment = align
    run = paragraph.add_run()
    run.text = LINE_BREAKS_RE.sub(" ", str(text or ""))
    run.font.name = font
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.underline = underline
    run.font.color.rgb = _rgb(color)
    return run


def _plain_shape(slide, left, top, width, height):
    shape = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height)
    )
    shape.shadow.inherit = False
    return shape


def _title_bar(slide, text, fill, *, height, size, bold, width, theme):
    bar = _plain_shape(slide, 0, 0, SLIDE_WIDTH, height)
    bar.fill.solid()
    bar.fill.fore_color.rgb = _rgb(fill)
    bar.line.fill.background()
    color = _theme_color(theme, "title_color", BLACK)
    _text(slide, TITLE_LEFT, 0, width, height, text, size=size, bold=bold, color=color)


def _bar_for(slide, slide_data, fill, theme, bold=True):
    """Fixed-height title bar; the title shrinks to fit it and is never cut."""
    label = slide_data.get("link_label") or ""
    width = SLIDE_WIDTH - 2 * TITLE_LEFT - (WIDE_LINK_WIDTH if label else 0)
    title = slide_data.get("title") or ""
    start = int(theme.get("title_font_size") or 36)
    size = fit_size(title, width, TITLE_BAR_HEIGHT - 0.06, start, TITLE_MIN_SIZE, bold)
    _title_bar(
        slide,
        title,
        fill,
        height=TITLE_BAR_HEIGHT,
        size=size or TITLE_MIN_SIZE,
        bold=bold,
        width=width,
        theme=theme,
    )


def _grey_background(slide):
    background = slide.background.fill
    background.solid()
    background.fore_color.rgb = _rgb(SLIDE_GREY)
    slide.shapes.add_picture(
        str(SIDE_ART),
        Inches(ART_LEFT),
        0,
        Inches(SLIDE_WIDTH - ART_LEFT),
        Inches(SLIDE_HEIGHT),
    )


def _draw_cover(slide, data, theme, options, base):
    _grey_background(slide)
    left, top, width, height = COVER_FRAME
    frame = _plain_shape(slide, left, top, width, height)
    frame.fill.background()
    frame.line.color.rgb = _rgb(BLACK)
    frame.line.width = Pt(3)
    logo = base._logo_stream(data.get("logo_data_url") or options.get("logo_data_url"))
    if logo is None:
        logo = BytesIO(DEFAULT_LOGO.read_bytes())
    logo_height = float(options.get("logo_height_in") or REVIEW_TEMPLATE["logo_height_in"])
    logo.seek(0)
    picture = slide.shapes.add_picture(
        logo, 0, Inches(COVER_LOGO_TOP), height=Inches(min(logo_height, COVER_LOGO_MAX))
    )
    picture.left = int(Inches(COVER_CENTRE) - picture.width / 2)
    inner = width - 0.4
    title = data.get("title") or ""
    start = int(theme.get("cover_title_size") or 46)
    size = fit_size(title, inner, 1.75, start, 18, True) or 18
    _text(
        slide, left + 0.2, 3.0, inner, 1.75, title,
        size=size, bold=True, color=_theme_color(theme, "title_color", BLACK),
        align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.BOTTOM,
    )
    subtitle = data.get("subtitle") or ""
    if subtitle:
        size = int(theme.get("as_on_font_size") or 28)
        _text(
            slide, left + 0.2, 5.05, inner, 0.7, subtitle,
            size=size, bold=True, font=DATE_FONT, align=PP_ALIGN.CENTER,
            color=_theme_color(theme, "text_color", BLACK),
        )


def _draw_thank_you(slide, data, base):
    """Returns the run that links back into the deck."""
    _grey_background(slide)
    stream = base._logo_stream(data.get("logo_data_url")) if data.get("own_logo") else None
    if stream is not None:
        stream.seek(0)
        picture = slide.shapes.add_picture(stream, 0, Inches(1.84), height=Inches(1.2))
        picture.left = int(Inches(COVER_CENTRE) - picture.width / 2)
    else:
        slide.shapes.add_picture(
            str(THANK_YOU_IMAGE), Inches(4.97), Inches(1.84), Inches(2.13), Inches(1.2)
        )
    title = data.get("title") or "Thank You"
    size = fit_size(title, 10.9, 1.21, 60, 24, True) or 24
    return _text(
        slide, 0.46, 3.04, 10.9, 1.21, title,
        size=size, bold=True, underline=True, color=LINK_COLOR, align=PP_ALIGN.CENTER,
    )


def _draw_section(slide, data, theme):
    _grey_background(slide)
    title = data.get("title") or ""
    start = int(theme.get("cover_title_size") or 46)
    size = fit_size(title, 10.5, 2.2, start, 16, True) or 16
    _text(
        slide, 0.66, 2.6, 10.5, 2.2, title,
        size=size, bold=True, color=_theme_color(theme, "title_color", BLACK),
        align=PP_ALIGN.CENTER,
    )


def _draw_captioned_table(slide, view, left, profile, theme):
    """(table, top) of a measured table, below its continuation caption when it has one."""
    top = profile.table_top
    caption = view.get("caption") or ""
    if caption:
        height = float(view.get("caption_height") or 0.3)
        _text(
            slide, left, top, profile.table_width, height, caption,
            size=int(view["font_size"]), italic=True, color=IDENTIFIER_COLOR,
        )
        top += height
    return _draw_table(slide, view, left, top, theme), top


def _draw_table_slide(slide, data, theme):
    _bar_for(slide, data, BAR_GREEN, theme)
    tbl, top = _draw_captioned_table(slide, data, TABLE_LEFT, TIMES_PROFILE, theme)
    if data.get("note") and not data.get("rows"):
        bottom = top + float(data.get("header_height") or 0) + sum(data.get("row_heights") or [])
        _text(
            slide, TITLE_LEFT, bottom + 0.15, 12, 0.4, data["note"],
            size=int(theme.get("body_font_size") or 12),
            color=_theme_color(theme, "text_color", BLACK),
        )
    return tbl


def _draw_two_column(slide, data, theme):
    _bar_for(slide, data, BAR_GREEN, theme)
    for side, left in (("left", HALF_LEFT), ("right", HALF_RIGHT)):
        block = data.get(side) or {}
        _text(
            slide, left, HALF_LABEL_TOP, HALF_PROFILE.table_width, 0.32,
            block.get("label") or side.title(),
            size=14, bold=True, color=_theme_color(theme, "text_color", BLACK),
        )
        _draw_captioned_table(slide, block, left, HALF_PROFILE, theme)


def _photo_border(picture):
    picture.line.color.rgb = _rgb(BLACK)
    picture.line.width = Pt(1)


def _draw_kpi_photo(slide, photo, box, base):
    """The project's photo, or the same area left empty when it has none or it can't be read."""
    stream = base._photo_stream(photo.get("id"), photo.get("source")) if photo else None
    picture = None
    if stream is not None:
        try:
            picture = base._add_picture_fit(slide, stream, *box)
        except Exception:
            picture = None
    if picture is None:
        picture = _plain_shape(slide, *box)
        picture.fill.background()
    _photo_border(picture)


def _draw_kpi(slide, data, theme, base):
    fit = data["fit"]
    _title_bar(
        slide,
        data.get("title") or "Project",
        BAR_BLUE,
        height=fit["bar_height"],
        size=fit["title_size"],
        bold=False,
        width=fit["title_width"],
        theme=theme,
    )
    top = fit["table_top"]
    if not data.get("continued"):  # a continuation slide carries only the rest of the text
        _draw_kpi_table(
            slide, data.get("left") or [], KPI_LEFT[0], top, KPI_LEFT[1],
            fit["left_heights"], fit["left_size"], KPI_LEFT_VALUES, theme,
        )
    _draw_kpi_table(
        slide, data.get("right") or [], KPI_RIGHT[0], top, KPI_RIGHT[1],
        fit["right_heights"], fit["right_size"], KPI_RIGHT_VALUES, theme,
    )
    if data.get("variant") == "photo":
        box = (KPI_RIGHT[0], fit["photo_top"], sum(KPI_RIGHT[1]), fit["photo_height"])
        _draw_kpi_photo(slide, data.get("photo"), box, base)


def _draw_photos(slide, data, theme, base):
    _bar_for(slide, data, BAR_BLUE, theme)
    images = data.get("images") or []
    text_color = _theme_color(theme, "text_color", BLACK)
    if data.get("note") and not images:
        _text(
            slide, 0.7, 3.2, 11.9, 0.5, data["note"],
            size=14, color=text_color, align=PP_ALIGN.CENTER,
        )
        return
    cells = base._photo_grid(len(images))
    for image, (left, top, width, height) in zip(images, cells):
        caption = " · ".join(
            str(part)
            for part in (
                image.get("project_name"),
                image.get("district"),
                review_date(image.get("report_date")),
                image.get("caption"),
            )
            if part
        )
        size = fit_size(caption, width, height - 1.2, 12, MIN_FONT_SIZE) or MIN_FONT_SIZE
        caption_height = _text_lines_height(caption, width, size) + 0.05 if caption else 0
        picture_height = max(height - caption_height, 1.2)
        stream = base._photo_stream(image.get("id"))
        if stream is not None:
            try:
                _photo_border(
                    base._add_picture_fit(slide, stream, left, top, width, picture_height)
                )
            except Exception:
                pass
        if caption:
            _text(
                slide, left, top + picture_height + 0.03, width, caption_height, caption,
                size=size, color=text_color, anchor=MSO_ANCHOR.TOP,
            )


def _link_run(run_element, source, target):
    r_id = source.part.relate_to(target.part, RT.SLIDE)
    r_pr = run_element.find(qn("a:rPr"))
    r_pr.append(
        r_pr.makeelement(
            qn("a:hlinkClick"), {qn("r:id"): r_id, "action": "ppaction://hlinksldjump"}
        )
    )


def _add_slide_link(slide, target, label):
    width = LINK_WIDTH if len(label) <= 14 else WIDE_LINK_WIDTH
    run = _text(
        slide, SLIDE_WIDTH - LINK_RIGHT - width, LINK_TOP, width, 0.4, label,
        size=18, underline=True, color=LINK_COLOR, align=PP_ALIGN.RIGHT,
    )
    _link_run(run._r, slide, target)


def _apply_theme(prs):
    """Deck-wide fonts and hyperlink colours: PowerPoint takes link colours from the theme."""
    part = prs.slide_master.part.part_related_by(RT.THEME)
    xml = part.blob.decode("utf-8")
    xml = re.sub(r'(<a:(?:major|minor)Font>\s*<a:latin typeface=")[^"]*', rf"\g<1>{FONT}", xml)
    xml = re.sub(r'(<a:hlink>\s*<a:srgbClr val=")\w+', rf"\g<1>{LINK_COLOR}", xml)
    xml = re.sub(r'(<a:folHlink>\s*<a:srgbClr val=")\w+', rf"\g<1>{FOLLOWED_LINK_COLOR}", xml)
    part._blob = xml.encode("utf-8")


def _add_links(built):
    """Slide links need every slide to exist, so they are added last."""
    first_by_source = {}
    project_slides = {}
    first_table = None
    for slide, data, _tbl in built:
        source_id = data.get("source_id")
        if source_id and source_id not in first_by_source:
            first_by_source[source_id] = slide
        if data.get("type") == "kpi" and data.get("project_id"):
            project_slides.setdefault(data["project_id"], slide)
        if data.get("type") == "table" and first_table is None:
            first_table = slide
    for slide, data, tbl in built:
        chosen = first_by_source.get(data.get("link_target_id") or "")
        label = data.get("link_label") or ""
        if data.get("role") == "thank_you":
            target = chosen or first_table
            if target is not None and target is not slide:
                _link_run(data["_link_run"], slide, target)
        elif data.get("type") == "kpi":
            target = chosen or first_table
            if target is not None and target is not slide:
                _add_slide_link(slide, target, label or "Back to top")
        elif label and chosen is not None and chosen is not slide:
            _add_slide_link(slide, chosen, label)
        if tbl is None:
            continue
        for r_index, c_index, project_id in data.get("link_cells") or []:
            target = project_slides.get(project_id)
            if target is None:
                continue
            for run_element in tbl.tr_lst[r_index + 1].tc_lst[c_index].iter(qn("a:r")):
                _link_run(run_element, slide, target)


def render_deck(preview, options):
    from . import presentations as base

    if preview.get("too_many"):
        raise ValueError(preview.get("message") or "This deck cannot be exported.")
    theme = (preview.get("settings") or {}).get("theme") or REVIEW_TEMPLATE["theme"]
    prs = Presentation()
    prs.slide_width = Inches(SLIDE_WIDTH)
    prs.slide_height = Inches(SLIDE_HEIGHT)
    _apply_theme(prs)
    blank = prs.slide_layouts[6]
    built = []
    for source in preview.get("slides") or []:
        data = dict(source)
        slide = prs.slides.add_slide(blank)
        kind = data.get("type")
        tbl = None
        if data.get("role") == "thank_you":
            data["_link_run"] = _draw_thank_you(slide, data, base)._r
        elif kind == "cover":
            _draw_cover(slide, data, theme, options, base)
        elif kind == "section":
            _draw_section(slide, data, theme)
        elif kind == "table":
            tbl = _draw_table_slide(slide, data, theme)
        elif kind == "two_column":
            _draw_two_column(slide, data, theme)
        elif kind == "kpi":
            _draw_kpi(slide, data, theme, base)
        elif kind == "photos":
            _draw_photos(slide, data, theme, base)
        built.append((slide, data, tbl))
    _add_links(built)
    payload = BytesIO()
    prs.save(payload)
    return payload.getvalue()
