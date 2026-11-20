"""Projects register download: the list on screen as Excel or PDF.

Columns follow the District wise report. Excel is one sheet per district or a single
sheet, as chosen. In the PDF, All districts starts each district on a new page.
"""

from datetime import date
from io import BytesIO
from xml.sax.saxutils import escape

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter

from .downloads import resolve_register, track_download
from .generators import excel_filename
from .interactive import _safe_sheet_title
from .master_grid import (
    _annotate_latest_subset,
    _matched_rows,
    _needed_annotations,
    _parse_filters,
    _register_querysets,
    _serialize_master,
    _sort_master,
)
from .scheme_dashboard import dashboard_filter_labels

#: (key, header, Excel width, PDF width in cm). The PDF widths fill A4 landscape.
EXPORT_COLUMNS = (
    ("sl_no", "Sl. No.", 8, 0.8),
    ("district", "District Name", 15, 1.4),
    ("constituency", "Vidhan Sabha", 15, 1.5),
    ("block", "Block", 15, 1.4),
    ("location", "Location", 20, 1.7),
    ("project_name", "Name of Project", 34, 2.75),
    ("fund", "Source of Fund", 15, 1.45),
    ("aa_amount", "A. A Amount (Cr)", 13, 1.1),
    ("agency", "Name of Agency", 25, 2.0),
    ("agreement_amount", "Agreement Amount (Cr.)", 17, 1.4),
    ("start_date", "Date of Start", 15, 1.4),
    ("completion_date", "Date of Completion", 15, 1.5),
    ("physical_pct", "Physical (%) Progress", 13, 1.25),
    ("financial_pct", "Financial (%) Progress", 13, 1.25),
    ("current_status", "Current Status", 36, 2.65),
    ("remarks", "Remarks", 36, 2.65),
    ("expected_completion", "Expected date of Completion", 17, 1.5),
)
_DATE_KEYS = {"start_date", "completion_date", "expected_completion"}
_PCT_KEYS = {"physical_pct", "financial_pct"}
_NUMBER_KEYS = {"aa_amount", "agreement_amount", *_PCT_KEYS}
#: Long values wrap in the PDF; the rest fit their column as plain strings.
_PDF_WRAP_KEYS = {
    "district",
    "constituency",
    "block",
    "location",
    "project_name",
    "fund",
    "agency",
    "current_status",
    "remarks",
}

_KNOWN_KEYS = {key for key, *_rest in EXPORT_COLUMNS}
#: Excel / PDF width of a column this report does not list (Interactive columns).
_OTHER_WIDTH = (18, 1.6)
_PDF_USABLE_CM = 27.7  # A4 landscape less the 1 cm margins.

_EXCEL_FONT = "Times New Roman"
_EXCEL_BORDER = Border(*[Side(style="thin")] * 4)
_EXCEL_CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
_INCH_PER_CM = 1 / 2.54


def scheme_columns(headers) -> list[tuple]:
    """Any (key, label) list as this report's columns; PDF widths scaled to fill A4."""
    widths = {key: (xl, pdf) for key, _label, xl, pdf in EXPORT_COLUMNS}
    columns = [(key, label, *widths.get(key, _OTHER_WIDTH)) for key, label in headers]
    scale = _PDF_USABLE_CM / (sum(pdf for *_rest, pdf in columns) or 1)
    return [(key, label, xl, pdf * scale) for key, label, xl, pdf in columns]


def _export_rows(request) -> list[dict]:
    _chip_qs, qs = _register_querysets(request)
    filters = _parse_filters(request)
    if filters:
        qs = qs.filter(pk__in=[pk for _, pk in _matched_rows(qs, filters, request)])
    keys = [key for key, *_rest in EXPORT_COLUMNS]
    needed = _needed_annotations([*keys, request.GET.get("sort") or ""])
    rows = _sort_master(_annotate_latest_subset(qs, only=needed), request)
    return [_serialize_master(row, request=request) for row in rows]


def _heading(labels, count) -> str:
    title = "Scheme Wise Project Report"
    if labels:
        title = f"{title} - {' | '.join(labels)}"
    return f"{title} - {count} project{'' if count == 1 else 's'}"


def _sections(request, rows, by_district) -> list[tuple[str, str, list[dict]]]:
    """(sheet name, heading, rows) of each sheet in the download."""
    labels = [item["label"] for item in dashboard_filter_labels(request)]
    district = (request.GET.get("district") or "").strip()
    if not by_district or not rows:
        names = [name.strip() for name in district.split("||") if name.strip()]
        return [("Projects", _heading([*labels, *names], len(rows)), rows)]
    groups = {}
    for row in rows:
        groups.setdefault(row.get("district") or "Unassigned", []).append(row)
    return [
        (name, _heading([*labels, name], len(groups[name])), groups[name])
        for name in sorted(groups, key=str.casefold)
    ]


def _cell_text(row, key, sl_no) -> str:
    if key == "sl_no":
        return str(sl_no)
    raw = row.get(key)
    # Only a missing value is blank: 0 is a real amount / count.
    value = "" if raw is None else str(raw).strip()
    if value and key in _DATE_KEYS:
        try:
            return date.fromisoformat(value[:10]).strftime("%d-%m-%Y")
        except ValueError:
            return value
    return value.rstrip("%") if key in _PCT_KEYS else value


def _excel_value(text, key):
    if key == "sl_no" or (text and key in _NUMBER_KEYS):
        try:
            return float(text) if "." in text else int(text)
        except ValueError:
            return text
    return text


def write_scheme_sheet(
    workbook, used_titles, name, heading, rows, columns=EXPORT_COLUMNS
) -> None:
    sheet = workbook.create_sheet(_safe_sheet_title(name, used_titles))
    last_column = get_column_letter(len(columns))
    header_font = Font(name=_EXCEL_FONT, size=14, bold=True)
    data_font = Font(name=_EXCEL_FONT, size=12)

    sheet.merge_cells(f"A1:{last_column}1")
    title = sheet["A1"]
    title.value = heading
    title.font = header_font
    title.alignment = _EXCEL_CENTER
    sheet.row_dimensions[1].height = 30

    for index, (_key, label, width, _pdf_width) in enumerate(columns, 1):
        cell = sheet.cell(2, index, label)
        cell.font = header_font
        cell.alignment = _EXCEL_CENTER
        cell.border = _EXCEL_BORDER
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.row_dimensions[2].height = 60

    for sl_no, row in enumerate(rows, 1):
        for index, (key, *_rest) in enumerate(columns, 1):
            value = _excel_value(_cell_text(row, key, sl_no), key)
            cell = sheet.cell(sl_no + 2, index, value)
            cell.font = data_font
            cell.alignment = _EXCEL_CENTER
            cell.border = _EXCEL_BORDER

    sheet.freeze_panes = "A3"
    sheet.auto_filter.ref = f"A2:{last_column}{max(2, len(rows) + 2)}"
    sheet.sheet_view.showGridLines = False
    # Prints the same way as the PDF.
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.print_title_rows = "1:2"
    sheet.print_options.horizontalCentered = True
    sheet.page_margins.left = sheet.page_margins.right = _INCH_PER_CM
    sheet.page_margins.top = 1.5 * _INCH_PER_CM
    sheet.page_margins.bottom = _INCH_PER_CM
    sheet.page_margins.header = sheet.page_margins.footer = 0.8 * _INCH_PER_CM


def _excel_bytes(sections) -> bytes:
    workbook = Workbook()
    workbook.remove(workbook.active)
    used_titles = set()
    for name, heading, rows in sections:
        write_scheme_sheet(workbook, used_titles, name, heading, rows)
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def scheme_pdf_bytes(
    sections, columns=EXPORT_COLUMNS, title="Scheme Wise Project Report"
) -> bytes:
    # Imported here so a server without reportlab loses only the PDF download.
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.platypus import (
        BaseDocTemplate,
        Frame,
        LongTable,
        NextPageTemplate,
        PageBreak,
        PageTemplate,
        Paragraph,
        TableStyle,
    )
    from reportlab.platypus.doctemplate import LayoutError

    page_width, page_height = landscape(A4)
    usable_width = page_width - 2 * cm
    body = ParagraphStyle(
        "body", fontName="Times-Roman", fontSize=7, leading=8.4, alignment=TA_CENTER
    )
    header = ParagraphStyle(
        "header", parent=body, fontName="Times-Bold", fontSize=7.5, leading=9
    )
    table_style = TableStyle(
        [
            ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
            ("FONT", (0, 0), (-1, -1), "Times-Roman", 7),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 2),
            ("RIGHTPADDING", (0, 0), (-1, -1), 2),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ]
    )
    widths = [pdf_width * cm for *_rest, pdf_width in columns]

    def template(index, heading):
        def draw_page(canvas, doc):
            canvas.saveState()
            full_width = stringWidth(heading, "Times-Bold", 11)
            canvas.setFont("Times-Bold", min(11, 11 * usable_width / full_width))
            canvas.drawCentredString(page_width / 2, page_height - 1.15 * cm, heading)
            canvas.setFont("Times-Roman", 8)
            canvas.drawRightString(page_width - cm, 0.45 * cm, f"Page {doc.page}")
            canvas.restoreState()

        frame = Frame(
            cm,
            cm,
            usable_width,
            page_height - 2.5 * cm,
            leftPadding=0,
            rightPadding=0,
            topPadding=0,
            bottomPadding=0,
        )
        return PageTemplate(id=f"section-{index}", frames=[frame], onPage=draw_page)

    def cell(row, key, sl_no):
        text = _cell_text(row, key, sl_no)
        # Columns this report does not list may hold long text, so they wrap too.
        wrap = key in _PDF_WRAP_KEYS or key not in _KNOWN_KEYS
        return Paragraph(escape(text), body) if text and wrap else text

    def build(split_in_row):
        story = []
        for index, (_name, _heading_text, rows) in enumerate(sections):
            if index:
                story += [NextPageTemplate(f"section-{index}"), PageBreak()]
            data = [
                [
                    Paragraph(escape(label), header)
                    for _key, label, *_rest in columns
                ]
            ]
            data += [
                [cell(row, key, sl_no) for key, *_rest in columns]
                for sl_no, row in enumerate(rows, 1)
            ]
            story.append(
                LongTable(
                    data,
                    colWidths=widths,
                    repeatRows=1,
                    splitInRow=split_in_row,
                    style=table_style,
                )
            )
        buffer = BytesIO()
        BaseDocTemplate(
            buffer,
            pagesize=landscape(A4),
            pageTemplates=[
                template(index, heading)
                for index, (_name, heading, _rows) in enumerate(sections)
            ],
            title=title,
        ).build(story)
        return buffer.getvalue()

    try:
        return build(split_in_row=0)
    except LayoutError:
        # A row taller than a page cannot move to the next page, so rows may split.
        return build(split_in_row=1)


@login_required
@csrf_exempt
@require_GET
@track_download(resolve_register)
def project_master_export(request):
    rows = _export_rows(request)
    file = request.GET.get("file")
    filename = excel_filename("Scheme Wise Project Report")
    if file == "pdf":
        by_district = not (request.GET.get("district") or "").strip()
        response = HttpResponse(
            scheme_pdf_bytes(_sections(request, rows, by_district)),
            content_type="application/pdf",
        )
        filename = filename.replace(".xlsx", ".pdf")
    else:
        sections = _sections(request, rows, by_district=file != "xlsx_single")
        response = HttpResponse(
            _excel_bytes(sections),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response
