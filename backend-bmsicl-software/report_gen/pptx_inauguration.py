"""Inauguration photos design: a cover, then one slide per project with two site photos side by
side over a Name of Project / A.A. / Status table.

Modelled on the "Photographs of Projects to be Inaugurated" decks. Choosing this design in Step 3
builds the whole deck from the Step 2 filters; the slide composer is not used. Text is measured
while the preview is built, so the preview and the PowerPoint show the same slides.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from io import BytesIO

from django.db.models import F
from PIL import Image
from pptx import Presentation
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches

from .pptx_design import (BLACK, REVIEW_TEMPLATE, SLIDE_HEIGHT, SLIDE_WIDTH,
                          TIMES_PROFILE, WHITE, _apply_theme, _borders,
                          _draw_cover, _margins, _new_table, _photo_border,
                          _plain_shape, _props, _solid, _text,
                          _text_lines_height, _write_cell, fit_size,
                          kpi_overflow_message)
from .pptx_table_layout import MIN_FONT_SIZE, text_height

INAUGURATION_KEY = "inauguration_photos"
# Same defaults as the review design, so switching designs in Step 3 and back leaves the slide
# settings (which this design does not use) as they were.
INAUGURATION_TEMPLATE = {
    **REVIEW_TEMPLATE,
    "key": INAUGURATION_KEY,
    "name": "Inauguration photos",
    "description": (
        "Cover, then one slide per project: two site photos with Name of Project, A.A. and "
        "Status below."
    ),
    "theme": {
        **REVIEW_TEMPLATE["theme"],
        "table_header_color": "#D9D9D9",
        "table_header_text_color": "#000000",
    },
}

HEADERS = ("Name of Project", "A.A. (In Cr.)", "Status")
PHOTOS_PER_SLIDE = 2
AMOUNT_PLACES = 4  # A.A. as the deck shows it (0.4283), not rounded to 0.43
STATUS_PLACES = 2

# Positions in inches on a 13.333 x 7.5 slide, measured from the reference deck.
SIDE = 0.1  # left and right margin
PHOTO_GAP = 0.12  # between the two photos
PHOTO_WIDTH = (SLIDE_WIDTH - 2 * SIDE - PHOTO_GAP) / 2
TITLE_TOP = 0.04
TITLE_MIN_HEIGHT = 0.32
TITLE_MAX = 0.9  # a long name wraps, then shrinks, rather than taking photo height
TITLE_SIZE, TITLE_MIN_SIZE = 18, 12
SPACING = 0.06  # title to photos, photos to table
TABLE_BOTTOM = 7.42
TABLE_MAX = 2.2  # the table never takes more, so the photos keep most of the slide
ROW_MIN = 0.7
TABLE_SIZE = 14
HEADER_DROP = 2  # header text below the value text, as on the reference
HEADER_FILL = "D9D9D9"


def is_inauguration(settings):
    return isinstance(settings, dict) and settings.get("design_template") == INAUGURATION_KEY


# ---- Data -----------------------------------------------------------------------------------


def _cell(row, key):
    value = row.get(key) if isinstance(row, dict) else None
    return "" if value is None else str(value).strip()


def _number(raw, places):
    """Up to ``places`` decimals without trailing zeros; a non-zero value that would round to
    zero keeps its stored digits. Text that isn't a number stays as it is."""
    text = str(raw or "").strip()
    try:
        value = Decimal(text)
        rounded = value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return text
    if rounded == 0 and value != 0:
        return text
    return format(rounded.normalize(), "f")


def latest_report_photos(project_ids, request=None):
    """{project id: up to two photos}, all from one report: the project's latest Physical
    Progress report that has photos, in their saved order. A project with none uses its latest
    Physical progress of work photos. Undated reports count as the oldest.
    """
    from .models import PhysicalProgressImage, PhysicalProgressPhoto
    from .presentations import WORK_PHOTO_SOURCE, _serialize_presentation_photo

    ids = list({pid for pid in project_ids if pid})
    if not ids:
        return {}
    chosen = defaultdict(list)
    report_of = {}
    photos = (
        PhysicalProgressPhoto.objects.filter(progress__project_id__in=ids)
        .exclude(image="")
        .select_related("progress", "progress__project", "progress__project__district")
        .order_by(
            "progress__project_id",
            F("progress__report_date").desc(nulls_last=True),
            "-progress_id",
            "sort_order",
            "id",
        )
    )
    for photo in photos:
        project_id = photo.progress.project_id
        # Rows arrive newest report first, so the first report seen is the latest one.
        report = report_of.setdefault(project_id, photo.progress_id)
        if photo.progress_id == report and len(chosen[project_id]) < PHOTOS_PER_SLIDE:
            chosen[project_id].append(_serialize_presentation_photo(photo, request))
    missing = [pid for pid in ids if pid not in chosen]
    if missing:
        images = (
            PhysicalProgressImage.objects.filter(progress__project_id__in=missing)
            .exclude(image="")
            .select_related("progress", "progress__project", "progress__project__district")
            .order_by(
                "progress__project_id", F("progress__report_date").desc(nulls_last=True), "-id"
            )
        )
        for image in images:
            project_id = image.progress.project_id
            if len(chosen[project_id]) < PHOTOS_PER_SLIDE:
                chosen[project_id].append(
                    {**_serialize_presentation_photo(image, request), "source": WORK_PHOTO_SOURCE}
                )
    return dict(chosen)


def fit_slide(title, row):
    """Sizes for one project slide, or ``fits: False`` when its text can't fit.

    The title wraps and shrinks inside TITLE_MAX, the table font steps down to 8pt inside
    TABLE_MAX, and the two photos take the height left between them. Text is never cut.
    """
    title_width = SLIDE_WIDTH - 2 * SIDE
    result = {"fits": False, "title_width": round(title_width, 4)}
    title_size = fit_size(title, title_width, TITLE_MAX, TITLE_SIZE, TITLE_MIN_SIZE, bold=True)
    if title_size is None:
        return result
    title_height = max(_text_lines_height(title, title_width, title_size, bold=True), TITLE_MIN_HEIGHT)
    widths = [round((SLIDE_WIDTH - 2 * SIDE) / len(HEADERS), 4)] * len(HEADERS)
    for size in range(TABLE_SIZE, MIN_FONT_SIZE - 1, -1):
        head = max(size - HEADER_DROP, MIN_FONT_SIZE)
        header_height = max(
            [ROW_MIN]
            + [
                text_height(text, width, head, True, TIMES_PROFILE)
                for text, width in zip(HEADERS, widths)
            ]
        )
        # The project name is bold; the amount and status are not.
        row_height = max(
            [ROW_MIN]
            + [
                text_height(text, width, size, index == 0, TIMES_PROFILE)
                for index, (text, width) in enumerate(zip(row, widths))
            ]
        )
        heights = [header_height, row_height]
        if sum(heights) <= TABLE_MAX + 1e-9:
            break
    else:
        return result
    photo_top = TITLE_TOP + title_height + SPACING
    table_top = TABLE_BOTTOM - sum(heights)
    return {
        **result,
        "fits": True,
        "title_size": title_size,
        "title_height": round(title_height, 4),
        "photo_top": round(photo_top, 4),
        "photo_height": round(table_top - SPACING - photo_top, 4),
        "table_top": round(table_top, 4),
        "font_size": size,
        "header_size": head,
        "col_widths": widths,
        "row_heights": [round(height, 4) for height in heights],
    }


def photo_boxes(fit):
    """(left, top, width, height) of the two photo areas of a project slide."""
    top, height = fit["photo_top"], fit["photo_height"]
    return [
        (SIDE, top, PHOTO_WIDTH, height),
        (SIDE + PHOTO_WIDTH + PHOTO_GAP, top, PHOTO_WIDTH, height),
    ]


def project_slides(rows, request=None):
    """One slide per project: its name, two photos and the Name / A.A. / Status row."""
    photos = latest_report_photos([row.get("id") for row in rows], request)
    slides = []
    for row in rows:
        name_parts = (_cell(row, "project_name"), _cell(row, "district"))
        name = ", ".join(part for part in name_parts if part) or "Project"
        cells = [
            name,
            _number(_cell(row, "aa_amount"), AMOUNT_PLACES),
            # Status is the physical progress, shown as the number alone (95, not 95%).
            _number(_cell(row, "physical_pct").removesuffix("%"), STATUS_PLACES),
        ]
        slides.append(
            {
                "type": "project_photos",
                "title": name,
                "headers": list(HEADERS),
                "row": cells,
                "photos": photos.get(row.get("id"), []),
                "project_id": row.get("id"),
                "fit": fit_slide(name, cells),
            }
        )
    return slides


def build_preview(rows, options, request=None, *, title, max_projects):
    """(slides, too_many, message) for the deck: the cover, then a slide per project.

    The cover shows the title and, only when one is typed, the subtitle: the reference title
    carries the inauguration date itself. ``max_projects`` is the highest limit Step 3 allows.
    """
    cover = {
        "type": "cover",
        "title": title,
        "subtitle": options.get("subtitle") or "",
        "logo_data_url": options.get("logo_data_url") or "",
    }
    limit = options["max_projects"]
    if len(rows) > limit:
        advice = (
            "Narrow filters or raise Max projects."
            if limit < max_projects
            else "Narrow the filters."
        )
        message = (
            f"The inauguration deck needs a slide for each of {len(rows)} projects but Max "
            f"projects is {limit}. {advice}"
        )
        return [cover], True, message
    slides = project_slides(rows, request)
    unfit = [slide["title"] for slide in slides if not slide["fit"]["fits"]]
    if unfit:
        return [cover, *slides], True, kpi_overflow_message(unfit)
    return [cover, *slides], False, ""


# ---- Drawing --------------------------------------------------------------------------------


def _place_photo(slide, stream, left, top, width, height):
    """Fill the box without stretching. A wide photo loses equal strips at its sides; a tall one
    loses only its top, so a GPS camera's stamp along the bottom stays whole."""
    stream.seek(0)
    with Image.open(stream) as image:
        ratio = image.width / max(image.height, 1)
    stream.seek(0)
    picture = slide.shapes.add_picture(
        stream, Inches(left), Inches(top), Inches(width), Inches(height)
    )
    box_ratio = width / height
    if ratio > box_ratio:
        picture.crop_left = picture.crop_right = (1 - box_ratio / ratio) / 2
    elif ratio < box_ratio:
        picture.crop_top = 1 - ratio / box_ratio
    return picture


def _draw_photo(slide, photo, box, base):
    """The photo, or the same area left empty and framed when there is none or it can't be read."""
    stream = base._photo_stream(photo.get("id"), photo.get("source")) if photo else None
    picture = None
    if stream is not None:
        try:
            picture = _place_photo(slide, stream, *box)
        except Exception:
            picture = None
    if picture is None:
        picture = _plain_shape(slide, *box)
        picture.fill.background()
    _photo_border(picture)


def _draw_table(slide, data, fit):
    tbl = _new_table(slide, SIDE, fit["table_top"], fit["col_widths"], fit["row_heights"])
    borders = _borders()
    margins = _margins()
    head_props = _props(fit["header_size"], BLACK, bold=True)
    name_props = _props(fit["font_size"], BLACK, bold=True)
    value_props = _props(fit["font_size"], BLACK)
    head_fill = _solid(HEADER_FILL)
    body_fill = _solid(WHITE)
    head_row, value_row = tbl.tr_lst
    for tc, text in zip(head_row.tc_lst, data.get("headers") or HEADERS):
        _write_cell(tc, text, head_props, "ctr", head_fill, borders, margins)
    for index, (tc, text) in enumerate(zip(value_row.tc_lst, data.get("row") or [])):
        props = name_props if index == 0 else value_props
        _write_cell(tc, text, props, "ctr", body_fill, borders, margins)


def _draw_project(slide, data, base):
    fit = data["fit"]
    _text(
        slide, SIDE, TITLE_TOP, fit["title_width"], fit["title_height"],
        data.get("title") or "Project",
        size=fit["title_size"], bold=True, align=PP_ALIGN.CENTER,
    )
    photos = data.get("photos") or []
    for index, box in enumerate(photo_boxes(fit)):
        _draw_photo(slide, photos[index] if index < len(photos) else None, box, base)
    _draw_table(slide, data, fit)


def render_deck(preview, options):
    from . import presentations as base

    if preview.get("too_many"):
        raise ValueError(preview.get("message") or "This deck cannot be exported.")
    theme = (preview.get("settings") or {}).get("theme") or INAUGURATION_TEMPLATE["theme"]
    prs = Presentation()
    prs.slide_width = Inches(SLIDE_WIDTH)
    prs.slide_height = Inches(SLIDE_HEIGHT)
    _apply_theme(prs)
    blank = prs.slide_layouts[6]
    for data in preview.get("slides") or []:
        slide = prs.slides.add_slide(blank)
        if data.get("type") == "cover":
            _draw_cover(slide, data, theme, options, base)
        elif data.get("type") == "project_photos":
            _draw_project(slide, data, base)
    payload = BytesIO()
    prs.save(payload)
    return payload.getvalue()
