from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from io import BytesIO

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


def cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (dt.datetime, dt.date)):
        return value.isoformat()[:10]
    return re.sub(r"\s+", " ", str(value).strip())


def header_row_index(rows: list[tuple], scan: int = 8) -> int:
    best_i, best = 0, -1.0
    for i, row in enumerate(rows[:scan]):
        # Count each distinct value once so a merged title row ("District - X"
        # spread across every column) does not outscore the real header row.
        filled = list(dict.fromkeys(c for c in row if c not in (None, "")))
        texts = [str(c) for c in filled if isinstance(c, str) and len(str(c)) > 2]
        score = len(filled) + 2 * sum(1 for t in texts if re.search(r"[A-Za-z]{3}", t))
        if score > best:
            best_i, best = i, score
    return best_i


def find_col(
    headers: list[str], *parts: str, exclude: tuple[str, ...] = ()
) -> int | None:
    needles = [p.lower() for p in parts]
    skips = [e.lower() for e in exclude]
    for i, header in enumerate(headers):
        hl = header.lower()
        if all(n in hl for n in needles) and not any(skip in hl for skip in skips):
            return i
    return None


def col_text(raw, index: int | None) -> str:
    if index is None or index >= len(raw):
        return ""
    return cell_text(raw[index])


def normalize_project_code(value) -> str:
    """'prj-000123 ' -> 'PRJ-000123' so stray spaces/case never miss a match."""
    return re.sub(r"\s+", "", cell_text(value)).upper()


_DATE_TOKEN_RE = re.compile(
    r"""
    (?P<dmy>\b\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}\b)
    |(?P<ymd>\b\d{4}[-/.]\d{1,2}[-/.]\d{1,2}\b)
    |(?P<dmon>\b\d{1,2}\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|
        Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|
        Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?\s+\d{2,4}\b)
    |(?P<mon>\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|
        Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|
        Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?\s+\d{4}\b)
    """,
    re.I | re.X,
)
_UNIT_NUMBER_RE = re.compile(
    r"(?P<num>[-+]?(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?|[-+]?\.\d+)\s*"
    r"(?P<unit>crores?|crs?|lakhs?|lacs?|%)\b",
    re.I,
)
_PLAIN_NUMBER_RE = re.compile(
    r"[-+]?(?:\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+\.?\d*|\.\d+)"
)
_INDIAN_GROUPED_RE = re.compile(r"^\d{1,3}(,\d{2})+(,\d{3})?(\.\d+)?$")
_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%d.%m.%Y",
    "%Y/%m/%d",
    "%Y.%m.%d",
    "%d-%m-%y",
    "%d/%m/%y",
    "%d.%m.%y",
    "%d %b %Y",
    "%d %B %Y",
    "%d-%b-%Y",
    "%d-%B-%Y",
    "%b %Y",
    "%B %Y",
)
_MDY_FORMATS = (
    "%m-%d-%Y",
    "%m/%d/%Y",
    "%m.%d.%Y",
    "%m-%d-%y",
    "%m/%d/%y",
    "%m.%d.%y",
)

CR_TO_RUPEES = Decimal("10000000")
LAKH_TO_RUPEES = Decimal("100000")
# Values at/above this without an explicit small-unit cue are treated as rupees.
RUPEE_AMOUNT_THRESHOLD = Decimal("100000")
ALL_PROJECTS_SHEET_NAMES = {
    "all projects",
    "all project",
    "total projects",
    "total project",
}
# District-wise download: sheet for projects with no district. Its name must
# never be read as a district name.
NO_DISTRICT_SHEET_TITLE = "No District"


def _to_decimal(text: str) -> Decimal | None:
    cleaned = (
        text.replace(",", "")
        .replace("\u2212", "-")
        .replace("\u2013", "-")
        .replace(" ", "")
        .strip()
    )
    if not cleaned or cleaned in {".", "-", "+"}:
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def _decimal_from_numeric(raw: int | float) -> Decimal:
    if isinstance(raw, bool):
        raise TypeError("bool is not a money value")
    if isinstance(raw, int):
        return Decimal(raw)
    # Avoid binary-float artifacts (e.g. 23.749999999) on Excel numbers.
    return Decimal(format(raw, ".12g"))


def _normalize_crore(value: Decimal) -> Decimal:
    quantized = value.quantize(Decimal("0.00000001"))
    normalized = quantized.normalize()
    if normalized == normalized.to_integral_value():
        return normalized.to_integral_value()
    return normalized


def _crore_from_rupees(rupees: Decimal) -> Decimal:
    return _normalize_crore(rupees / CR_TO_RUPEES)


def _looks_like_indian_grouped(text: str) -> bool:
    compact = text.replace(" ", "")
    return bool(_INDIAN_GROUPED_RE.match(compact))


def _extract_money_parts(text: str) -> tuple[Decimal | None, str | None, str]:
    """Return (amount, unit_or_None, leftover_comment_text)."""
    masked = _DATE_TOKEN_RE.sub(" ", text)
    unit_match = _UNIT_NUMBER_RE.search(masked)
    if unit_match:
        amount = _to_decimal(unit_match.group("num"))
        unit = unit_match.group("unit").lower()
        leftover = (masked[: unit_match.start()] + masked[unit_match.end() :]).strip(
            " -–—,;:|/()"
        )
        leftover = re.sub(r"\s+", " ", leftover).strip(" -–—,;:|/")
        return amount, unit, leftover

    match = _PLAIN_NUMBER_RE.search(masked)
    if not match:
        leftover = re.sub(r"\s+", " ", masked).strip(" -–—,;:|/")
        return None, None, leftover
    amount = _to_decimal(match.group(0))
    leftover = (masked[: match.start()] + masked[match.end() :]).strip(" -–—,;:|/")
    leftover = re.sub(r"\s+", " ", leftover).strip(" -–—,;:|/")
    return amount, None, leftover


def parse_number(raw) -> tuple[Decimal | None, str]:
    """Generic number extract (filters / previews). Import money uses parse_money."""
    if raw is None or raw == "":
        return None, ""
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return _decimal_from_numeric(raw), str(raw)
    text = cell_text(raw)
    amount, _unit, _leftover = _extract_money_parts(text)
    return amount, text


def parse_money(raw) -> tuple[Decimal, str, str]:
    """
    Canonical import money parse.

    Returns (crore_units, display_raw, comment_text) where crore_units is always
    crore for downstream ×10,000,000 conversion. Blank / unusable text → 0 crore.
    Values already in rupees (or Indian-grouped rupee figures) are not multiplied again.
    """
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return Decimal("0"), "0", ""

    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        amount = _decimal_from_numeric(raw)
        text = format(amount, "f").rstrip("0").rstrip(".") if amount % 1 else str(int(amount))
        if abs(amount) >= RUPEE_AMOUNT_THRESHOLD:
            crore = _crore_from_rupees(amount)
            return crore, text, ""
        return _normalize_crore(amount), text, ""

    text = cell_text(raw)
    if not text:
        return Decimal("0"), "0", ""

    amount, unit, leftover = _extract_money_parts(text)
    if amount is None:
        # Pure text / NA — store zero and keep wording for comments.
        return Decimal("0"), "0", text

    unit_key = (unit or "").lower()
    indian_grouped = _looks_like_indian_grouped(
        re.sub(r"[^\d,.]", "", text.split()[0]) if text else ""
    ) or ("," in text and abs(amount) >= Decimal("1000"))

    if unit_key in {"%", "percent", "percentage"}:
        return _normalize_crore(amount), text, leftover

    if unit_key in {"lakh", "lakhs", "lac", "lacs"}:
        rupees = amount * LAKH_TO_RUPEES
        crore = _crore_from_rupees(rupees)
        return crore, text, leftover

    if unit_key in {"crore", "crores", "cr", "crs"}:
        if abs(amount) >= RUPEE_AMOUNT_THRESHOLD or indian_grouped:
            crore = _crore_from_rupees(amount)
        else:
            crore = _normalize_crore(amount)
        return crore, text, leftover

    if indian_grouped or abs(amount) >= RUPEE_AMOUNT_THRESHOLD:
        crore = _crore_from_rupees(amount)
        return crore, text, leftover

    return _normalize_crore(amount), text, leftover


def _excel_serial_date(value) -> dt.date | None:
    try:
        serial = float(value)
    except (TypeError, ValueError):
        return None
    if serial != serial or serial < 20000 or serial > 80000:
        return None
    return dt.date(1899, 12, 30) + dt.timedelta(days=int(round(serial)))


def _strptime_date(text: str, formats: tuple[str, ...] = _DATE_FORMATS) -> dt.date | None:
    token = text.strip()
    if not token:
        return None
    for fmt in formats:
        try:
            parsed = dt.datetime.strptime(token, fmt)
        except ValueError:
            continue
        if fmt in {"%b %Y", "%B %Y"}:
            return dt.date(parsed.year, parsed.month, 1)
        return parsed.date()
    return None


def _parse_numeric_date_token(token: str) -> dt.date | None:
    """Prefer DD/MM/YYYY; recover swapped month/day when that reading is impossible."""
    text = token.strip()
    ymd = _strptime_date(text, ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d"))
    if ymd:
        return ymd

    parts = re.split(r"[-/.]", text)
    if len(parts) != 3:
        return _strptime_date(text) or _strptime_date(text, _MDY_FORMATS)

    try:
        a, b, c = (int(p) for p in parts)
    except ValueError:
        return _strptime_date(text) or _strptime_date(text, _MDY_FORMATS)

    year = c if c >= 100 else (2000 + c if c < 100 else c)
    if year < 100:
        year += 2000

    dmy_valid = 1 <= a <= 31 and 1 <= b <= 12
    mdy_valid = 1 <= a <= 12 and 1 <= b <= 31

    def _make(day: int, month: int) -> dt.date | None:
        try:
            return dt.date(year, month, day)
        except ValueError:
            return None

    # Unambiguous: first part can't be a month → day/month/year.
    if a > 12 and b <= 12:
        return _make(a, b)
    # Unambiguous: second part can't be a month → month/day/year (e.g. 3-21-2025).
    if b > 12 and a <= 12:
        return _make(b, a)

    dmy = _make(a, b) if dmy_valid else None
    mdy = _make(b, a) if mdy_valid else None
    if dmy and not mdy:
        return dmy
    if mdy and not dmy:
        return mdy
    # Both possible (e.g. 05-06-2024): Indian sheets use day-first.
    if dmy:
        return dmy
    return mdy


def parse_date(raw) -> dt.date | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, dt.datetime):
        return raw.date()
    if isinstance(raw, dt.date):
        return raw
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return _excel_serial_date(raw)
    text = cell_text(raw)
    if not text:
        return None
    # Skip yes/no style markers used in LoA / TEC columns.
    if re.fullmatch(r"(yes|no|na|n/?a|nil|-)", text, re.I):
        return None
    direct = _parse_numeric_date_token(text)
    if direct:
        return direct
    named = _strptime_date(text)
    if named:
        return named
    for match in _DATE_TOKEN_RE.finditer(text):
        token = match.group(0)
        parsed = _parse_numeric_date_token(token) or _strptime_date(token)
        if parsed:
            return parsed
    if re.fullmatch(r"\d{5}", text):
        return _excel_serial_date(text)
    return None


def format_import_date(value: dt.date | None) -> str:
    if value is None:
        return ""
    return value.strftime("%d/%m/%Y")


def clean_date_raw(raw) -> str:
    """Keep markers like Yes; otherwise rewrite to cleaned DD/MM/YYYY when parseable."""
    text = cell_text(raw)
    if not text:
        return ""
    if re.fullmatch(r"(yes|no|na|n/?a|nil|-)", text, re.I):
        return text
    parsed = parse_date(raw)
    return format_import_date(parsed) if parsed else text


def parse_month(raw) -> dt.date | None:
    text = cell_text(raw)
    if text:
        try:
            return dt.datetime.strptime(text[:7], "%Y-%m").date().replace(day=1)
        except ValueError:
            pass
    parsed = parse_date(raw)
    return parsed.replace(day=1) if parsed else None


def parse_pct(raw, *, rescale_fraction: bool = True) -> tuple[Decimal | None, str]:
    """rescale_fraction=False for our own download file, which always holds
    whole percents — there 1 means 1%, not 100%."""
    value, text = parse_number(raw)
    if value is None:
        return None, "AS_GIVEN"
    if value < 0:
        return Decimal("0"), "AS_GIVEN"
    if value <= 1 and rescale_fraction:
        return value * 100, "RESCALED_FROM_FRACTION"
    if value > 100:
        return Decimal("100"), "AS_GIVEN"
    return value, "AS_GIVEN"


def slug(value: str) -> str:
    value = cell_text(value).lower()
    value = re.sub(r"[^a-z0-9]+", "-", value).strip("-")
    return value or "blank"


def _append_comment(*parts: str) -> str:
    seen: list[str] = []
    for part in parts:
        text = re.sub(r"\s+", " ", (part or "").strip())
        if not text:
            continue
        if text not in seen:
            seen.append(text)
    return " | ".join(seen)


def _workbook_data_sheets(wb) -> list[str]:
    preferred = [
        name
        for name in wb.sheetnames
        if name.strip().lower() in ALL_PROJECTS_SHEET_NAMES
    ]
    if preferred:
        return preferred
    names = []
    for name in wb.sheetnames:
        folded = name.strip().lower()
        if folded in SKIP_SHEET_NAMES or re.fullmatch(r"sheet\d+", folded):
            continue
        names.append(name)
    return names


SKIP_SHEET_NAMES = {"notes", "instructions", "readme", "how to use"}

IMPORT_TEMPLATE_COLUMNS = [
    ("sl_no", "Sl. No."),
    ("district", "District Name"),
    ("constituency", "Vidhan Sabha"),
    ("subdivision", "Subdivision"),
    ("block", "Block"),
    ("panchayat", "Panchayat"),
    ("ward", "Ward"),
    ("location", "Location"),
    ("facility_type", "Facility Type"),
    ("project_name", "Name of Project"),
    ("fund", "Source of Fund"),
    ("aa_amount", "A. A Amount (Cr)"),
    ("aa_amount_comments", "A.A Comments"),
    ("revised_aa_amount", "Revised A.A. Amount (In Cr.)"),
    ("nit_publish_date", "NIT Publish Date"),
    ("tec_completed", "TEC Completed"),
    ("financial_complete", "Financial Complete"),
    ("loa_issued", "LoA Issued"),
    ("agency", "Name of Agency"),
    ("agency_notes", "Agency Notes"),
    ("agreement_amount", "Agreement Amount (Cr.)"),
    ("agreement_amount_comments", "Agreement Amount Comments"),
    ("revised_amount", "Revised Amount (In Cr.)"),
    ("agreement_date", "Agreement Date"),
    ("work_order_date", "Work Order Date"),
    ("start_date", "Date of Start"),
    ("duration_tentative", "Duration \n In Month"),
    ("completion_date", "Date of Completion"),
    ("physical_pct", "Present Physical (%)"),
    ("financial_pct", "Present Financial (%)"),
    ("previous_physical_pct", "Previous Physical \n (%)"),
    ("previous_financial_pct", "Previous Financial \n (%)"),
    ("difference_physical_pct", "Difference in Physical (%)"),
    ("difference_financial_pct", "Difference in Financial (%)"),
    ("status_label", "Status"),
    ("current_status", "Current Status"),
    ("remarks", "Remarks"),
    ("expected_completion", "Expected date of Completion"),
    ("land_issue_details", "Land Issue Details"),
    ("bill_amount_hq", "Bill Amount Submitted in (HQ)"),
    ("bill_submitted_date", "Date of Bill Submitted"),
    ("expenditure", "Financial expenditure incurred (in Cr.)"),
    ("fund_requirement", "Up to Date Fund required in current month (In Cr)"),
    ("fund_requirement_2026_09", "Fund requirement for September'26 (In Cr)"),
    ("fund_requirement_2026_10", "Fund requirement for October'26 (In Cr)"),
    ("fund_requirement_2026_11", "Fund requirement for November'26 (In Cr)"),
    ("fund_requirement_2026_12", "Fund requirement for December'26 (In Cr)"),
]

IMPORT_TEMPLATE_SAMPLE = {
    "sl_no": 1,
    "district": "Patna",
    "constituency": "Bankipur",
    "subdivision": "Patna Sadar",
    "block": "Patna Sadar",
    "panchayat": "Sample panchayat",
    "ward": "12",
    "location": "District Hospital",
    "facility_type": "APHC",
    "fund": "PM-ABHIM",
    "project_name": "Sample APHC (replace this row)",
    "aa_amount": 1.25,
    "aa_amount_comments": "Sanctioned for APHC building",
    "revised_aa_amount": 1.4,
    "nit_publish_date": dt.date(2025, 7, 1),
    "tec_completed": dt.date(2025, 8, 10),
    "financial_complete": dt.date(2025, 8, 20),
    "loa_issued": dt.date(2025, 9, 1),
    "agency": "Sample Construction Pvt. Ltd.",
    "agency_notes": "Selected after re-tender",
    "agreement_amount": 1.35,
    "agreement_amount_comments": "Work allotted in package",
    "revised_amount": "",
    "agreement_date": dt.date(2025, 9, 15),
    "work_order_date": dt.date(2025, 9, 20),
    "start_date": dt.date(2025, 10, 1),
    "duration_tentative": 18,
    "completion_date": dt.date(2027, 3, 31),
    "physical_pct": 10,
    "financial_pct": 5,
    "previous_physical_pct": 8,
    "previous_financial_pct": 4,
    "difference_physical_pct": 2,
    "difference_financial_pct": 1,
    "status_label": "In progress",
    "current_status": "In Progress",
    "remarks": "Example remarks — replace with a real project before import.",
    "expected_completion": dt.date(2027, 3, 31),
    "land_issue_details": "Sample land issue",
    "bill_amount_hq": 0.45,
    "bill_submitted_date": dt.date(2026, 9, 1),
    "expenditure": 0.9,
    "fund_requirement": 1.1,
    "fund_requirement_2026_09": 0.5,
    "fund_requirement_2026_10": 0.6,
    "fund_requirement_2026_11": 0.7,
    "fund_requirement_2026_12": 0.8,
}

IMPORT_TEMPLATE_NOTES = [
    (
        "Required",
        "District Name and Name of Project are required. Blank project-name rows are skipped. "
        "Put all projects on a single 'All Projects' sheet (district-per-sheet workbooks still work). "
        "Rows that share the same district, block, location and project name are still imported "
        "as separate projects.",
    ),
    (
        "Matching",
        "Project Letter No. is optional on this sheet. Matching uses district + name (+ location/block) when letter no. is absent.",
    ),
    (
        "Project Code",
        "To update existing projects, use 'Download full data' — each row carries a Project Code "
        "(PRJ-000123). Rows with a code update that exact project, even if the name changed, and "
        "blank cells keep the saved value. Leave the code blank only for brand-new projects.",
    ),
    (
        "As-on date",
        "Choose the as-on date in the Import form, not in this file. Physical and financial % become that month’s progress.",
    ),
    (
        "Dates",
        "Day-first (DD/MM/YYYY or DD-MM-YYYY) is preferred. Swapped month/day values (e.g. 3-21-2025) are corrected automatically.",
    ),
    (
        "Amounts",
        "Blank A.A. / agreement cells become 0. Crore figures (e.g. 2.5) convert to rupees; values already in rupees "
        "(e.g. 25000000 or 1,46,26,708) are kept as-is. Text beside a number moves into the matching comments column.",
    ),
    (
        "Finance rows",
        "Bill fields write a project bill. Expenditure / fund-required fields feed financial "
        "projection amounts (month defaults to the import as-on month when blank).",
    ),
    (
        "Status",
        "Use a value from the project form's Status list: Not started, In tender, "
        "Tender finalised, LOA issued, In progress, Completed, Handed over, To be dropped, "
        "Dropped, On hold, Land Issue. Leave blank to work it out from Current Status. "
        "Any other text is flagged on the Import screen and the saved status is kept.",
    ),
    (
        "LoA file",
        "Attach the LoA file on the project metadata form. Excel cannot carry that upload.",
    ),
    (
        "Sample row",
        "Replace the example row with real projects. Keep the header row as-is so columns are recognised.",
    ),
    (
        "Column mapping",
        "If a header is ambiguous (for example a bare Comments column), the Import screen asks which field it belongs to before Apply.",
    ),
]


def fold_header(value: str) -> str:
    text = cell_text(value).lower().replace("&", " and ")
    text = re.sub(r"[./]", " ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def compact_header(value: str) -> str:
    return fold_header(value).replace(" ", "")


@dataclass(frozen=True)
class ImportFieldSpec:
    key: str
    label: str
    family: str
    aliases: tuple[str, ...] = ()
    require: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    any_of: tuple[str, ...] = ()
    skip_parse: bool = False
    group: str = ""


PROJECT_MASTER_KEYS = {
    "project_code",
    "district",
    "constituency",
    "subdivision",
    "block",
    "panchayat",
    "ward",
    "location",
    "gps_location",
    "latitude",
    "longitude",
    "facility_type",
    "fund",
    "project_group_name",
    "project_name",
    "description",
    "project_letter_num",
}
ADMINISTRATIVE_APPROVAL_KEYS = {
    "aa_amount",
    "aa_amount_comments",
}
ADMINISTRATIVE_REVISION_KEYS = {
    "revised_aa_amount",
    "aa_amount_revision_date",
    "revised_aa_comments",
}
TENDER_DETAIL_KEYS = {
    "nit_publish_date",
    "nit_publish_comment",
    "tec_completed",
    "tec_completed_comment",
    "financial_complete",
    "financial_complete_comment",
    "loa_issued",
    "loa_issued_note",
}
PROJECT_AGREEMENT_KEYS = {
    "agency",
    "agency_notes",
    "agreement_amount",
    "agreement_amount_comments",
    "agreement_date",
    "work_order_date",
    "start_date",
    "duration_tentative",
    "duration_actual",
    "completion_date",
}
TECHNICAL_REVISION_KEYS = {
    "revised_amount",
}
PHYSICAL_PROGRESS_KEYS = {
    "physical_pct",
    "current_status",
    "remarks",
}
FINANCIAL_PROGRESS_KEYS = {
    "financial_pct",
}
SUPPLEMENTARY_DETAIL_KEYS = {
    "expected_completion",
}
PROJECT_BILL_KEYS = {
    "bill_submitted_date",
    "bill_date",
    "bill_reimbursed_date",
    "bill_amount_hq",
    "bill_remarks",
}
PROJECT_ISSUE_KEYS = {
    "land_issue_details",
}
FINANCIAL_PROJECTION_KEYS = {
    "expenditure",
    "expenditure_as_of_month",
    "fund_requirement",
    "fund_required_month",
    "forecast_remarks",
}

FIELD_GROUP_LABELS = {
    "project_master": "Project master",
    "administrative_approval": "Administrative approval",
    "administrative_revision": "Administrative revision",
    "tender_detail": "Tender detail",
    "project_agreement": "Project agreement",
    "technical_revision": "Technical revision",
    "physical_progress": "Physical progress",
    "financial_progress": "Financial progress",
    "supplementary_detail": "Supplementary detail",
    "project_bill": "Project bill",
    "project_issue": "Project issue",
    "financial_projection": "Financial projection",
}

FIELD_GROUP_ORDER = tuple(FIELD_GROUP_LABELS.keys())


def field_group_for(spec: ImportFieldSpec) -> str:
    if spec.group:
        return spec.group
    if spec.key in FINANCIAL_PROJECTION_KEYS or spec.family == "forecast":
        return "financial_projection"
    if spec.key in PROJECT_BILL_KEYS or spec.family == "finance":
        return "project_bill"
    if spec.key in PROJECT_ISSUE_KEYS:
        return "project_issue"
    if spec.key in FINANCIAL_PROGRESS_KEYS:
        return "financial_progress"
    if spec.key in PHYSICAL_PROGRESS_KEYS:
        return "physical_progress"
    if spec.key in SUPPLEMENTARY_DETAIL_KEYS:
        return "supplementary_detail"
    if spec.key in TECHNICAL_REVISION_KEYS:
        return "technical_revision"
    if spec.key in PROJECT_AGREEMENT_KEYS or spec.family == "agreement":
        return "project_agreement"
    if spec.key in TENDER_DETAIL_KEYS or spec.family == "tender":
        return "tender_detail"
    if spec.key in ADMINISTRATIVE_REVISION_KEYS:
        return "administrative_revision"
    if spec.key in ADMINISTRATIVE_APPROVAL_KEYS or spec.family == "aa":
        return "administrative_approval"
    if spec.key in PROJECT_MASTER_KEYS or spec.family in {"place", "project", "other"}:
        return "project_master"
    if spec.family == "execution":
        return "project_agreement"
    return "project_master"


IMPORT_FIELD_SPECS: tuple[ImportFieldSpec, ...] = (
    ImportFieldSpec(
        "sl_no",
        "Sl. No.",
        "other",
        aliases=("sl no", "s no", "serial no"),
        require=("sl", "no"),
        skip_parse=True,
    ),
    ImportFieldSpec(
        "district",
        "District Name",
        "place",
        aliases=("district name", "district"),
        require=("district",),
    ),
    ImportFieldSpec(
        "constituency",
        "Vidhan Sabha",
        "place",
        aliases=("vidhan sabha",),
        require=("vidhan",),
    ),
    ImportFieldSpec(
        "subdivision",
        "Sub Division",
        "place",
        aliases=("sub division", "subdivision", "sub-division"),
        require=("sub", "division"),
    ),
    ImportFieldSpec(
        "block",
        "Block",
        "place",
        aliases=("block",),
        require=("block",),
    ),
    ImportFieldSpec(
        "panchayat",
        "Panchayat",
        "place",
        aliases=("panchayat", "gram panchayat"),
        require=("panchayat",),
    ),
    ImportFieldSpec(
        "ward",
        "Ward",
        "place",
        aliases=("ward", "ward no", "ward number"),
        require=("ward",),
    ),
    ImportFieldSpec(
        "location",
        "Location",
        "place",
        aliases=("location",),
        require=("location",),
        exclude=("gps",),
    ),
    ImportFieldSpec(
        "gps_location",
        "GPS Location",
        "place",
        aliases=("gps location", "gps"),
        require=("gps",),
    ),
    ImportFieldSpec(
        "latitude",
        "Latitude",
        "place",
        aliases=("latitude",),
        require=("latitude",),
    ),
    ImportFieldSpec(
        "longitude",
        "Longitude",
        "place",
        aliases=("longitude",),
        require=("longitude",),
    ),
    ImportFieldSpec(
        "fund",
        "Source of Fund",
        "project",
        aliases=("source of fund",),
        require=("source",),
    ),
    ImportFieldSpec(
        "facility_type",
        "Facility Type",
        "project",
        aliases=("facility type",),
        require=("facility", "type"),
    ),
    ImportFieldSpec(
        "project_code",
        "Project Code",
        "project",
        aliases=("project code",),
        require=("project", "code"),
    ),
    ImportFieldSpec(
        "project_group_name",
        "Project Group",
        "project",
        aliases=("project group",),
        require=("project", "group"),
    ),
    ImportFieldSpec(
        "project_name",
        "Name of Project",
        "project",
        aliases=("name of project",),
        require=("project",),
        exclude=("group", "letter", "code"),
    ),
    ImportFieldSpec(
        "description",
        "Description",
        "project",
        aliases=("description",),
        require=("description",),
    ),
    ImportFieldSpec(
        "project_letter_num",
        "Project Letter No.",
        "project",
        aliases=("project letter no", "letter no", "sanction no", "sanction number"),
        any_of=("letter no", "letter", "sanction"),
    ),
    ImportFieldSpec(
        "aa_amount",
        "A. A Amount (Cr)",
        "aa",
        aliases=("a a amount cr", "a a amount", "aa amount", "amount of a a"),
        any_of=("a a", "aaamount"),
        exclude=("revised", "comment", "date"),
    ),
    ImportFieldSpec(
        "aa_amount_comments",
        "A.A Comments",
        "aa",
        aliases=(
            "a a amount comments",
            "aa amount comments",
            "aaamount comments",
            "aaamountcomments",
            "a a comments",
            "aa comments",
            "a a comment",
            "aa comment",
        ),
        require=("comment",),
        any_of=("a a", "aaamount", "administrative"),
        exclude=("revised", "nit", "tec", "financial", "loa"),
    ),
    ImportFieldSpec(
        "revised_aa_amount",
        "Revised A.A. Amount (In Cr.)",
        "aa",
        aliases=("revised a a amount in cr", "revised a a amount"),
        require=("revised",),
        any_of=("a a", "aaamount"),
        exclude=("date", "comment"),
    ),
    ImportFieldSpec(
        "aa_amount_revision_date",
        "Revised A.A. Date",
        "aa",
        aliases=("revised a a date", "revised aa date"),
        require=("revised", "date"),
    ),
    ImportFieldSpec(
        "revised_aa_comments",
        "Revised A.A. Comments",
        "aa",
        aliases=("revised a a comments", "revised aa comments"),
        require=("revised", "comment"),
    ),
    ImportFieldSpec(
        "nit_publish_date",
        "NIT Publish Date",
        "tender",
        aliases=("nit publish date",),
        require=("nit",),
        exclude=("comment",),
    ),
    ImportFieldSpec(
        "nit_publish_comment",
        "NIT Comments",
        "tender",
        aliases=("nit comments",),
        require=("nit", "comment"),
    ),
    ImportFieldSpec(
        "tec_completed",
        "TEC Completed",
        "tender",
        aliases=("tec completed",),
        require=("tec",),
        exclude=("comment",),
    ),
    ImportFieldSpec(
        "tec_completed_comment",
        "TEC Comments",
        "tender",
        aliases=("tec comments",),
        require=("tec", "comment"),
    ),
    ImportFieldSpec(
        "financial_complete",
        "Financial Complete",
        "tender",
        aliases=("financial complete",),
        require=("financial", "complete"),
        exclude=("comment",),
    ),
    ImportFieldSpec(
        "financial_complete_comment",
        "Financial Complete Comments",
        "tender",
        aliases=("financial complete comments",),
        require=("financial", "complete", "comment"),
    ),
    ImportFieldSpec(
        "loa_issued",
        "LoA Issued",
        "tender",
        aliases=("loa issued",),
        require=("loa",),
        exclude=("file", "comment", "yes"),
    ),
    ImportFieldSpec(
        "loa_issued_note",
        "LoA (Yes / No / comments)",
        "tender",
        aliases=("loa yes no comments", "loa comments"),
        require=("loa",),
        any_of=("comment", "yes"),
    ),
    ImportFieldSpec(
        "agency",
        "Name of Agency",
        "agreement",
        aliases=("name of agency", "agency name", "agency"),
        require=("agency",),
        exclude=("note", "comment"),
    ),
    ImportFieldSpec(
        "agency_notes",
        "Agency Notes",
        "agreement",
        aliases=("agency notes", "name of agency notes", "agency comments"),
        require=("agency",),
        any_of=("note", "comment"),
    ),
    ImportFieldSpec(
        "agreement_amount",
        "Agreement Amount (Cr.)",
        "agreement",
        aliases=("agreement amount cr", "agreement amount"),
        require=("agreement",),
        exclude=("date", "comment", "note"),
    ),
    ImportFieldSpec(
        "agreement_amount_comments",
        "Agreement Amount Comments",
        "agreement",
        aliases=(
            "agreement amount comments",
            "agreement comments",
            "agreement amount notes",
        ),
        require=("comment",),
        any_of=("agreement",),
        exclude=("date", "revised", "agency"),
    ),
    ImportFieldSpec(
        "revised_amount",
        "Revised Amount (In Cr.)",
        "agreement",
        aliases=("revised amount in cr", "revised amount"),
        require=("revised", "amount"),
        exclude=("a a", "date", "comment"),
    ),
    ImportFieldSpec(
        "agreement_date",
        "Agreement Date",
        "agreement",
        aliases=("agreement date",),
        require=("agreement", "date"),
    ),
    ImportFieldSpec(
        "work_order_date",
        "Work Order Date",
        "execution",
        aliases=("work order date", "work order"),
        require=("work", "order"),
    ),
    ImportFieldSpec(
        "start_date",
        "Date of Start",
        "execution",
        aliases=("date of start",),
        require=("date", "start"),
    ),
    ImportFieldSpec(
        "duration_tentative",
        "Tentative Duration (Months)",
        "execution",
        aliases=("tentative duration months", "tentative duration"),
        require=("duration",),
        exclude=("actual",),
    ),
    ImportFieldSpec(
        "duration_actual",
        "Actual Duration (Months)",
        "execution",
        aliases=("actual duration months", "actual duration"),
        require=("actual", "duration"),
    ),
    ImportFieldSpec(
        "completion_date",
        "Date of Completion",
        "execution",
        aliases=("date of completion",),
        require=("date", "completion"),
        exclude=("expected",),
    ),
    ImportFieldSpec(
        "physical_pct",
        "Physical (%) Progress",
        "execution",
        aliases=("physical progress", "present physical", "present physical progress"),
        require=("physical",),
        exclude=("previous", "difference"),
    ),
    ImportFieldSpec(
        "financial_pct",
        "Financial (%) Progress",
        "execution",
        aliases=("financial progress", "present financial", "present financial progress"),
        require=("financial",),
        exclude=(
            "complete",
            "expenditure",
            "incurred",
            "fund",
            "previous",
            "difference",
        ),
    ),
        ImportFieldSpec(
        "status_label",
        "Status",
        "project",
        # Exact headers only: "Physical Status with %age." etc. must stay
        # with their own fields, never land here.
        aliases=("status", "project status"),
    ),

    ImportFieldSpec(
        "current_status",
        "Current Status",
        "execution",
        aliases=("current status",),
        require=("current", "status"),
    ),
    ImportFieldSpec(
        "remarks",
        "Remarks",
        "execution",
        aliases=("remarks", "remark"),
        require=("remark",),
    ),
    ImportFieldSpec(
        "expected_completion",
        "Expected date of Completion",
        "execution",
        aliases=("expected date of completion",),
        require=("expected",),
    ),
    ImportFieldSpec(
        "land_issue_details",
        "Land Issue Details",
        "execution",
        aliases=("land issue details", "land issue"),
        require=("land", "issue"),
    ),
    ImportFieldSpec(
        "bill_submitted_date",
        "Bill submitted date",
        "finance",
        aliases=(
            "bill submitted date",
            "date of bill submitted",
            "bill submission date",
        ),
        require=("bill", "submitted"),
        exclude=("amount", "reimbursed"),
    ),
    ImportFieldSpec(
        "bill_date",
        "Bill date",
        "finance",
        aliases=("bill date",),
        require=("bill", "date"),
        exclude=("submitted", "reimbursed", "amount"),
    ),
    ImportFieldSpec(
        "bill_reimbursed_date",
        "Bill reimbursed date",
        "finance",
        aliases=("bill reimbursed date", "reimbursed date"),
        require=("reimbursed",),
    ),
    ImportFieldSpec(
        "bill_amount_hq",
        "Bill Amount Submitted in (HQ)",
        "finance",
        aliases=(
            "bill amount submitted in hq",
            "bill amount hq",
            "bill amount submitted",
        ),
        require=("bill", "amount"),
    ),
    ImportFieldSpec(
        "bill_remarks",
        "Bill remarks",
        "finance",
        aliases=("bill remarks", "project bill remarks"),
        require=("bill", "remark"),
    ),
    ImportFieldSpec(
        "expenditure",
        "Total expenditure incurred (In Cr.)",
        "forecast",
        aliases=(
            "total expenditure incurred in cr",
            "financial expenditure incurred in cr",
            "financial expenditure incurred",
            "expenditure incurred",
            "expenditure rupees",
            "expenditure",
        ),
        require=("expenditure",),
        exclude=("month",),
    ),
    ImportFieldSpec(
        "expenditure_as_of_month",
        "Expenditure as of month",
        "forecast",
        aliases=("expenditure as of month", "expenditure month"),
        require=("expenditure", "month"),
    ),
    ImportFieldSpec(
        "fund_requirement",
        "Fund requirement (In Cr.)",
        "forecast",
        aliases=(
            "up to date fund required in current month in cr",
            "fund required in current month",
            "fund required",
            "fund requirement",
            "fund requirement in cr",
            "fund requirement rupees",
        ),
        require=("fund",),
        any_of=("required", "requirement"),
        exclude=("source", "month"),
    ),
    ImportFieldSpec(
        "fund_required_month",
        "Fund required month",
        "forecast",
        aliases=("fund required month", "fund requirement month"),
        require=("fund", "month"),
        exclude=("source",),
    ),
    ImportFieldSpec(
        "forecast_remarks",
        "Forecast remarks",
        "forecast",
        aliases=("forecast remarks", "financial projection remarks"),
        require=("forecast", "remark"),
    ),
)

IMPORT_FIELD_BY_KEY = {spec.key: spec for spec in IMPORT_FIELD_SPECS}
IMPORT_FIELD_OPTIONS = [
    {
        "key": spec.key,
        "label": spec.label,
        "family": spec.family,
        "group": field_group_for(spec),
        "group_label": FIELD_GROUP_LABELS[field_group_for(spec)],
    }
    for spec in IMPORT_FIELD_SPECS
    if not spec.skip_parse
]
GENERIC_HEADERS = {
    "comment",
    "comments",
    "amount",
    "date",
    "status",
}
LOOKS_RELEVANT_RE = re.compile(
    r"\b(comment|amount|date|aaamount|remarks?|nit|tec|loa|agreement|status|a a)\b"
)


def header_map_key(header: str, index: int, seen: dict[str, int]) -> str:
    if header in seen:
        return f"{header}##{index}"
    seen[header] = index
    return header


def _spec_score(header: str, spec: ImportFieldSpec) -> int:
    folded = fold_header(header)
    compact = compact_header(header)
    if not folded:
        return 0
    alias_folds = {fold_header(alias) for alias in spec.aliases}
    alias_compacts = {compact_header(alias) for alias in spec.aliases}
    if folded in alias_folds or compact in alias_compacts:
        return 100
    if spec.exclude and any(token in folded for token in spec.exclude):
        return 0
    if spec.require and not all(token in folded for token in spec.require):
        return 0
    if spec.any_of and not any(
        token in folded or token in compact for token in spec.any_of
    ):
        return 0
    if spec.require or spec.any_of:
        return 60 + 8 * len(spec.require) + 4 * len(spec.any_of)
    return 0


def _generic_family(folded: str) -> str:
    if folded in {"comment", "comments"}:
        return "comment"
    if folded == "amount":
        return "amount"
    if folded == "date":
        return "date"
    if folded in {"remark", "remarks"}:
        return "remarks"
    return ""


def _family_candidates(family: str) -> list[str]:
    if family == "comment":
        return [
            spec.key
            for spec in IMPORT_FIELD_SPECS
            if "comment" in spec.key
            or spec.key in {"loa_issued_note", "remarks", "agency_notes"}
        ]
    if family == "amount":
        return [
            "aa_amount",
            "revised_aa_amount",
            "agreement_amount",
            "revised_amount",
            "bill_amount_hq",
            "expenditure",
            "fund_requirement",
        ]
    if family == "date":
        return [
            spec.key
            for spec in IMPORT_FIELD_SPECS
            if "date" in spec.key
            or "month" in spec.key
            or spec.key in {"tec_completed", "financial_complete", "loa_issued"}
        ]
    if family == "remarks":
        return [
            "remarks",
            "aa_amount_comments",
            "revised_aa_comments",
            "agency_notes",
            "bill_remarks",
            "forecast_remarks",
        ]
    return []


def propose_header_mapping(headers: list[str]) -> list[dict]:
    seen: dict[str, int] = {}
    scored: list[tuple[int, str, str, list[tuple[int, str]]]] = []
    for index, header in enumerate(headers):
        if not fold_header(header):
            continue
        matches = sorted(
            (
                (score, spec.key)
                for spec in IMPORT_FIELD_SPECS
                if (score := _spec_score(header, spec)) > 0
            ),
            reverse=True,
        )
        map_key = header_map_key(header, index, seen)
        scored.append((index, header, map_key, matches))

    assigned: dict[str, str] = {}
    taken_fields: set[str] = set()
    ranked = sorted(
        scored,
        key=lambda item: (
            -(item[3][0][0] if item[3] else 0),
            0 if item[3] and item[3][0][0] == 100 else 1,
            item[0],
        ),
    )
    for index, header, map_key, matches in ranked:
        unique = [(score, key) for score, key in matches if key not in taken_fields]
        if not unique:
            continue
        best_score, best_key = unique[0]
        tied = [key for score, key in unique if score == best_score]
        folded = fold_header(header)
        if len(tied) != 1 or (folded in GENERIC_HEADERS and best_score < 100):
            continue
        assigned[map_key] = best_key
        taken_fields.add(best_key)

    columns = []
    for index, header, map_key, matches in scored:
        folded = fold_header(header)
        suggested = assigned.get(map_key, "")
        generic = _generic_family(folded)
        candidates = [key for _score, key in matches]
        if generic:
            for key in _family_candidates(generic):
                if key not in candidates:
                    candidates.append(key)
        if not candidates and LOOKS_RELEVANT_RE.search(folded):
            if "comment" in folded:
                candidates = _family_candidates("comment")
            elif "amount" in folded:
                candidates = _family_candidates("amount")
            elif "date" in folded:
                candidates = _family_candidates("date")
        if not suggested and candidates:
            for key in candidates:
                if key not in taken_fields:
                    suggested = key
                    break
            if not suggested:
                suggested = candidates[0]
        exact = bool(matches and matches[0][0] == 100 and assigned.get(map_key))
        ambiguous = (folded in GENERIC_HEADERS and not exact) or (
            len(matches) > 1 and not exact and not assigned.get(map_key)
        )
        unmapped_relevant = map_key not in assigned and bool(
            LOOKS_RELEVANT_RE.search(folded)
        )
        if exact:
            confidence = "exact"
        elif map_key in assigned and not ambiguous:
            confidence = "token"
        elif ambiguous or unmapped_relevant:
            confidence = "ambiguous"
        elif map_key in assigned:
            confidence = "token"
        else:
            confidence = "ignored"
        reason = ""
        if confidence == "ambiguous":
            if folded in GENERIC_HEADERS:
                reason = f'"{header}" could belong to more than one field.'
            elif unmapped_relevant:
                reason = f'"{header}" is not a unique match.'
            else:
                reason = f'"{header}" matches more than one field.'
        columns.append(
            {
                "map_key": map_key,
                "header": header,
                "index": index,
                "suggested_key": suggested,
                "confidence": confidence,
                "reason": reason,
                "candidates": candidates,
                "needs_user": confidence == "ambiguous",
            }
        )
    return columns


def indices_from_headers(
    headers: list[str], column_map: dict | None = None
) -> dict[str, int]:
    auto: dict[str, int] = {}
    for item in propose_header_mapping(headers):
        key = item.get("suggested_key") or ""
        if key and key not in auto:
            auto[key] = item["index"]
    if not column_map:
        return _fix_start_completion(auto, headers)
    seen: dict[str, int] = {}
    indices: dict[str, int] = {}
    used_fields: set[str] = set()
    covered: set[int] = set()
    for index, header in enumerate(headers):
        map_key = header_map_key(header, index, seen)
        key = column_map.get(map_key)
        if key is None:
            key = column_map.get(header)
        if key is None:
            continue
        covered.add(index)
        if not key:
            continue
        indices[str(key)] = index
        used_fields.add(str(key))
    for field, index in auto.items():
        if field not in used_fields and index not in covered:
            indices[field] = index
    return _fix_start_completion(indices, headers)


def _fix_start_completion(
    indices: dict[str, int], headers: list[str]
) -> dict[str, int]:
    start = indices.get("start_date")
    end = indices.get("completion_date")
    if start is not None and end is not None and start == end:
        nxt = start + 1
        if nxt < len(headers):
            indices["completion_date"] = nxt
    return indices


def suggested_column_map(columns: list[dict]) -> dict[str, str]:
    mapping = {}
    for item in columns:
        key = item.get("suggested_key") or ""
        if key:
            mapping[item["map_key"]] = key
    return mapping


def inspect_workbook_mapping(
    path, column_map: dict | None = None, confirmed: bool = False
) -> dict:
    wb = load_workbook(path, data_only=True)
    merged: dict[str, dict] = {}
    try:
        for sheet_name in _workbook_data_sheets(wb):
            ws = wb[sheet_name]
            sheet_rows = _sheet_rows_with_merges(ws)
            preview = sheet_rows[:8]
            if not preview or not any(
                any(c not in (None, "") for c in r) for r in preview
            ):
                continue
            hr = header_row_index(preview)
            headers = [cell_text(c) for c in preview[hr]]
            if (
                find_col(headers, "name of project") is None
                and find_col(headers, "project", exclude=("group", "letter")) is None
            ):
                continue
            proposals = propose_header_mapping(headers)
            samples_by_index: dict[int, list[str]] = {}
            for raw in sheet_rows[hr + 1 : hr + 6]:
                for index, _header in enumerate(headers):
                    text = col_text(raw, index)
                    if not text:
                        continue
                    bucket = samples_by_index.setdefault(index, [])
                    if text not in bucket and len(bucket) < 3:
                        bucket.append(text)
            for item in proposals:
                current = merged.get(item["map_key"])
                if current is None:
                    current = dict(item)
                    current["sheets"] = [sheet_name]
                    current["samples"] = list(samples_by_index.get(item["index"], []))
                    merged[item["map_key"]] = current
                    continue
                if sheet_name not in current["sheets"]:
                    current["sheets"].append(sheet_name)
                for sample in samples_by_index.get(item["index"], []):
                    if sample not in current["samples"] and len(current["samples"]) < 3:
                        current["samples"].append(sample)
    finally:
        wb.close()
    columns = list(merged.values())
    if column_map:
        for item in columns:
            override = column_map.get(item["map_key"])
            if override is None:
                override = column_map.get(item["header"])
            if override is not None:
                item["suggested_key"] = override
                if confirmed:
                    item["needs_user"] = False
                    if override:
                        item["confidence"] = "chosen"
                        item["reason"] = ""
    needs_mapping = (not confirmed) and any(item.get("needs_user") for item in columns)
    confusing = [item for item in columns if item.get("needs_user")]
    families = {
        IMPORT_FIELD_BY_KEY[item["suggested_key"]].family
        for item in confusing
        if item.get("suggested_key") in IMPORT_FIELD_BY_KEY
    }
    families.update(
        IMPORT_FIELD_BY_KEY[key].family
        for item in confusing
        for key in item.get("candidates") or []
        if key in IMPORT_FIELD_BY_KEY
    )
    visible = [
        item
        for item in columns
        if item.get("needs_user")
        or (
            families
            and item.get("suggested_key") in IMPORT_FIELD_BY_KEY
            and IMPORT_FIELD_BY_KEY[item["suggested_key"]].family in families
        )
    ]
    return {
        "needs_mapping": needs_mapping,
        "fields": IMPORT_FIELD_OPTIONS,
        "columns": columns,
        "visible_columns": visible
        or ([item for item in columns if item.get("needs_user")]),
        "suggested_map": suggested_column_map(columns),
    }


def _merged_value_overlay(ws) -> dict[tuple[int, int], object]:
    overlay: dict[tuple[int, int], object] = {}
    merged = getattr(ws, "merged_cells", None)
    ranges = list(getattr(merged, "ranges", []) or [])
    for rng in ranges:
        value = ws.cell(rng.min_row, rng.min_col).value
        if value in (None, ""):
            continue
        for row in range(rng.min_row, rng.max_row + 1):
            for col in range(rng.min_col, rng.max_col + 1):
                overlay[(row, col)] = value
    return overlay


def _sheet_rows_with_merges(ws) -> list[tuple]:
    overlay = _merged_value_overlay(ws)
    max_fill_col = max((col for _, col in overlay), default=0)
    rows: list[tuple] = []
    for excel_row, raw in enumerate(ws.iter_rows(values_only=True), start=1):
        if not overlay:
            rows.append(tuple(raw))
            continue
        width = max(len(raw), max_fill_col)
        cells = list(raw) + [None] * (width - len(raw))
        for col in range(1, width + 1):
            fill = overlay.get((excel_row, col))
            if fill is not None and cells[col - 1] in (None, ""):
                cells[col - 1] = fill
        rows.append(tuple(cells))
    return rows


@dataclass
class ParsedIssue:
    column_name: str
    raw_value: str
    issue_type: str
    severity: str
    suggested_value: str = ""


@dataclass
class ParsedMonthlyFundRequirement:
    month: dt.date
    raw_value: str
    value: Decimal | None


_FUND_MONTH_HEADER_RE = re.compile(
    r"\b(?P<month>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|"
    r"jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|"
    r"nov(?:ember)?|dec(?:ember)?)\s*['’\-/ ]*\s*(?P<year>\d{2,4})\b",
    re.I,
)


def monthly_fund_requirement_columns(headers: list[str]) -> list[tuple[int, dt.date]]:
    result = []
    for index, header in enumerate(headers):
        folded = fold_header(header)
        if "fund" not in folded or "requirement" not in folded:
            continue
        match = _FUND_MONTH_HEADER_RE.search(cell_text(header))
        if not match:
            continue
        year = int(match.group("year"))
        if year < 100:
            year += 2000
        month = dt.datetime.strptime(match.group("month")[:3], "%b").month
        result.append((index, dt.date(year, month, 1)))
    return result


@dataclass
class ParsedRow:
    source_sheet: str
    source_row: int
    district_raw: str
    constituency_raw: str
    subdivision_raw: str
    block_raw: str
    panchayat_raw: str
    ward_raw: str
    location_raw: str
    gps_location_raw: str
    latitude_raw: str
    longitude_raw: str
    project_name: str
    fund_raw: str
    aa_raw: str
    aa_value: Decimal | None
    agency_raw: str
    agreement_raw: str
    agreement_value: Decimal | None
    start_raw: str
    completion_raw: str
    physical_pct: Decimal | None
    financial_pct: Decimal | None
    pct_scale: str
    status_text: str
    remarks: str
    expected_completion_raw: str
    sanction_raw: str = ""
    # Set only on rows from the "Download full data" file. Rows with a code
    # update that exact project and keep existing values for blank cells.
    project_code: str = ""
    # Filled during issue collection; the apply step skips these rows.
    skip_reason: str = ""
    facility_type_raw: str = ""
    revised_aa_raw: str = ""
    revised_aa_value: Decimal | None = None
    nit_publish_raw: str = ""
    tec_completed_raw: str = ""
    financial_complete_raw: str = ""
    loa_issued_raw: str = ""
    revised_amount_raw: str = ""
    revised_amount_value: Decimal | None = None
    agreement_date_raw: str = ""
    work_order_date_raw: str = ""
    duration_months_raw: str = ""
    project_group_raw: str = ""
    description_raw: str = ""
    # The "Status" column (project form status); "" when the sheet has none.
    project_status_raw: str = ""
    revised_aa_date_raw: str = ""
    revised_aa_comments: str = ""
    aa_amount_comments: str = ""
    nit_publish_comment: str = ""
    tec_completed_comment: str = ""
    financial_complete_comment: str = ""
    loa_issued_note: str = ""
    duration_actual_raw: str = ""
    agency_notes: str = ""
    agreement_amount_comments: str = ""
    bill_submitted_date_raw: str = ""
    bill_date_raw: str = ""
    bill_reimbursed_date_raw: str = ""
    bill_amount_hq_raw: str = ""
    bill_amount_hq_value: Decimal | None = None
    bill_remarks: str = ""
    expenditure_raw: str = ""
    expenditure_value: Decimal | None = None
    expenditure_as_of_month_raw: str = ""
    fund_requirement_raw: str = ""
    fund_requirement_value: Decimal | None = None
    fund_required_month_raw: str = ""
    forecast_remarks: str = ""
    land_issue_details: str = ""
    monthly_fund_requirements: list[ParsedMonthlyFundRequirement] = field(
        default_factory=list
    )
    issues: list[ParsedIssue] = field(default_factory=list)


def _parse_amount_at(raw, index: int | None) -> tuple[Decimal | None, str, str]:
    """Return (crore_units, display_raw, leftover_comment).

    A blank cell, or text with no number in it, has no amount, so it stays None.
    Only a 0 that is really typed in the cell is saved as 0.
    """
    if index is None or index >= len(raw) or not cell_text(raw[index]):
        return None, "", ""
    amount, display, comment = parse_money(raw[index])
    if display == "0" and comment:
        return None, "", comment
    return amount, display, comment


def _parse_pct_at(
    raw, index: int | None, *, rescale_fraction: bool = True
) -> tuple[Decimal | None, str]:
    if index is None or index >= len(raw):
        return None, "AS_GIVEN"
    return parse_pct(raw[index], rescale_fraction=rescale_fraction)


def _column_holds_fractions(rows, index: int | None, name_index: int | None) -> bool:
    """Decide a sheet's percent column scale from all its project rows.

    A column is in fraction form (0.45 = 45%) only when it has a true fraction
    (0 < v < 1) and no value above 1. Any value above 1 (2, 10, ...) means the
    column holds whole percents, so 1 there is 1%, not 100%.
    """
    if index is None:
        return False
    has_fraction = False
    for raw in rows:
        if index >= len(raw) or not col_text(raw, name_index):
            continue
        value, _ = parse_number(raw[index])
        if value is None or value < 0:
            continue
        if value > 1:
            return False
        if 0 < value < 1:
            has_fraction = True
    return has_fraction


def _clean_date_at(raw, index: int | None) -> str:
    if index is None or index >= len(raw):
        return ""
    return clean_date_raw(raw[index])


def parse_district_wise(path, column_map: dict | None = None) -> list[ParsedRow]:
    wb = load_workbook(path, data_only=True)
    rows: list[ParsedRow] = []
    try:
        for sheet_name in _workbook_data_sheets(wb):
            ws = wb[sheet_name]
            sheet_rows = _sheet_rows_with_merges(ws)
            preview = sheet_rows[:8]
            if not preview or not any(
                any(c not in (None, "") for c in r) for r in preview
            ):
                continue
            hr = header_row_index(preview)
            headers = [cell_text(c) for c in preview[hr]]
            indices = indices_from_headers(headers, column_map)
            monthly_fund_columns = monthly_fund_requirement_columns(headers)
            i_proj = indices.get("project_name")
            if i_proj is None:
                i_proj = find_col(headers, "name of project")
            if i_proj is None:
                i_proj = find_col(
                    headers, "project", exclude=("group", "letter", "code")
                )
            if i_proj is None:
                continue
            indices.setdefault("project_name", i_proj)
            excel_row = hr + 1
            data_rows = sheet_rows[hr + 1 :]
            physical_fractions = _column_holds_fractions(
                data_rows, indices.get("physical_pct"), indices.get("project_name")
            )
            financial_fractions = _column_holds_fractions(
                data_rows, indices.get("financial_pct"), indices.get("project_name")
            )
            for raw in data_rows:
                excel_row += 1
                project_name = col_text(raw, indices.get("project_name"))
                if not project_name:
                    continue
                project_code = normalize_project_code(
                    col_text(raw, indices.get("project_code"))
                )
                # Code rows come from our own download: percents are whole numbers
                # (1 = 1%).
                legacy_row = not project_code
                aa_value, aa_raw, aa_extra = _parse_amount_at(
                    raw, indices.get("aa_amount")
                )
                rev_aa_value, rev_aa_raw, rev_aa_extra = _parse_amount_at(
                    raw, indices.get("revised_aa_amount")
                )
                rev_amt_value, rev_amt_raw, rev_amt_extra = _parse_amount_at(
                    raw, indices.get("revised_amount")
                )
                agreement_value, agreement_raw, agreement_extra = _parse_amount_at(
                    raw, indices.get("agreement_amount")
                )
                phys, phys_scale = _parse_pct_at(
                    raw,
                    indices.get("physical_pct"),
                    rescale_fraction=legacy_row and physical_fractions,
                )
                fin, _ = _parse_pct_at(
                    raw,
                    indices.get("financial_pct"),
                    rescale_fraction=legacy_row and financial_fractions,
                )
                bill_hq_value, bill_hq_raw, bill_extra = _parse_amount_at(
                    raw, indices.get("bill_amount_hq")
                )
                fund_req_value, fund_req_raw, fund_extra = _parse_amount_at(
                    raw, indices.get("fund_requirement")
                )
                expenditure_value, expenditure_raw, expenditure_extra = _parse_amount_at(
                    raw, indices.get("expenditure")
                )
                monthly_fund_requirements = []
                for fund_index, fund_month in monthly_fund_columns:
                    cell = raw[fund_index] if fund_index < len(raw) else None
                    if cell in (None, ""):
                        continue
                    value, text, _comment = _parse_amount_at(raw, fund_index)
                    monthly_fund_requirements.append(
                        ParsedMonthlyFundRequirement(fund_month, text, value)
                    )
                district_raw = col_text(raw, indices.get("district"))
                folded_sheet = sheet_name.strip().lower()
                if (
                    not district_raw
                    and folded_sheet not in ALL_PROJECTS_SHEET_NAMES
                    and folded_sheet != NO_DISTRICT_SHEET_TITLE.lower()
                ):
                    district_raw = sheet_name
                parsed = ParsedRow(
                    source_sheet=sheet_name,
                    source_row=excel_row,
                    district_raw=district_raw,
                    constituency_raw=col_text(raw, indices.get("constituency")),
                    subdivision_raw=col_text(raw, indices.get("subdivision")),
                    block_raw=col_text(raw, indices.get("block")),
                    panchayat_raw=col_text(raw, indices.get("panchayat")),
                    ward_raw=col_text(raw, indices.get("ward")),
                    location_raw=col_text(raw, indices.get("location")),
                    gps_location_raw=col_text(raw, indices.get("gps_location")),
                    latitude_raw=col_text(raw, indices.get("latitude")),
                    longitude_raw=col_text(raw, indices.get("longitude")),
                    project_name=project_name,
                    fund_raw=col_text(raw, indices.get("fund")),
                    facility_type_raw=col_text(raw, indices.get("facility_type")),
                    aa_raw=aa_raw,
                    aa_value=aa_value,
                    agency_raw=col_text(raw, indices.get("agency")),
                    agreement_raw=agreement_raw,
                    agreement_value=agreement_value,
                    start_raw=_clean_date_at(raw, indices.get("start_date")),
                    completion_raw=_clean_date_at(raw, indices.get("completion_date")),
                    physical_pct=phys,
                    financial_pct=fin,
                    pct_scale=phys_scale,
                    status_text=col_text(raw, indices.get("current_status")),
                    remarks=_append_comment(
                        col_text(raw, indices.get("remarks")),
                        expenditure_extra,
                        fund_extra,
                    ),
                    expected_completion_raw=_clean_date_at(
                        raw, indices.get("expected_completion")
                    ),
                    sanction_raw=col_text(raw, indices.get("project_letter_num")),
                    project_code=project_code,
                    revised_aa_raw=rev_aa_raw,
                    revised_aa_value=rev_aa_value,
                    nit_publish_raw=_clean_date_at(
                        raw, indices.get("nit_publish_date")
                    ),
                    tec_completed_raw=_clean_date_at(raw, indices.get("tec_completed")),
                    financial_complete_raw=_clean_date_at(
                        raw, indices.get("financial_complete")
                    ),
                    loa_issued_raw=_clean_date_at(raw, indices.get("loa_issued")),
                    revised_amount_raw=rev_amt_raw,
                    revised_amount_value=rev_amt_value,
                    agreement_date_raw=_clean_date_at(
                        raw, indices.get("agreement_date")
                    ),
                    work_order_date_raw=_clean_date_at(
                        raw, indices.get("work_order_date")
                    ),
                    duration_months_raw=col_text(
                        raw, indices.get("duration_tentative")
                    )[:80],
                    project_group_raw=col_text(raw, indices.get("project_group_name"))[
                        :255
                    ],
                    description_raw=col_text(raw, indices.get("description")),
                    project_status_raw=col_text(raw, indices.get("status_label")),
                    revised_aa_date_raw=_clean_date_at(
                        raw, indices.get("aa_amount_revision_date")
                    ),
                    revised_aa_comments=_append_comment(
                        col_text(raw, indices.get("revised_aa_comments")),
                        rev_aa_extra,
                        rev_amt_extra,
                    ),
                    aa_amount_comments=_append_comment(
                        col_text(raw, indices.get("aa_amount_comments")),
                        aa_extra,
                    ),
                    nit_publish_comment=col_text(
                        raw, indices.get("nit_publish_comment")
                    ),
                    tec_completed_comment=col_text(
                        raw, indices.get("tec_completed_comment")
                    ),
                    financial_complete_comment=col_text(
                        raw, indices.get("financial_complete_comment")
                    ),
                    loa_issued_note=col_text(raw, indices.get("loa_issued_note"))[:255],
                    duration_actual_raw=col_text(raw, indices.get("duration_actual"))[
                        :80
                    ],
                    agency_notes=col_text(raw, indices.get("agency_notes")),
                    agreement_amount_comments=_append_comment(
                        col_text(raw, indices.get("agreement_amount_comments")),
                        agreement_extra,
                    ),
                    bill_submitted_date_raw=_clean_date_at(
                        raw, indices.get("bill_submitted_date")
                    ),
                    bill_date_raw=_clean_date_at(raw, indices.get("bill_date")),
                    bill_reimbursed_date_raw=_clean_date_at(
                        raw, indices.get("bill_reimbursed_date")
                    ),
                    bill_amount_hq_raw=bill_hq_raw,
                    bill_amount_hq_value=bill_hq_value,
                    bill_remarks=_append_comment(
                        col_text(raw, indices.get("bill_remarks")),
                        bill_extra,
                    ),
                    expenditure_raw=expenditure_raw,
                    expenditure_value=expenditure_value,
                    expenditure_as_of_month_raw=col_text(
                        raw, indices.get("expenditure_as_of_month")
                    ),
                    fund_requirement_raw=fund_req_raw,
                    fund_requirement_value=fund_req_value,
                    fund_required_month_raw=col_text(
                        raw, indices.get("fund_required_month")
                    ),
                    forecast_remarks=col_text(raw, indices.get("forecast_remarks")),
                    land_issue_details=col_text(
                        raw, indices.get("land_issue_details")
                    ),
                    monthly_fund_requirements=monthly_fund_requirements,
                )
                if "package" in parsed.agreement_raw.lower():
                    parsed.issues.append(
                        ParsedIssue(
                            "Agreement Amount",
                            parsed.agreement_raw,
                            "PACKAGE_AMOUNT",
                            "WARN",
                        )
                    )
                rows.append(parsed)
    finally:
        wb.close()
    return rows


def build_import_template_bytes() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "All Projects"
    header_fill = PatternFill("solid", fgColor="1F4E79")
    wrap = Alignment(wrap_text=True, horizontal="center", vertical="center")
    thin = Border(
        left=Side(style="thin", color="D0D5DD"),
        right=Side(style="thin", color="D0D5DD"),
        top=Side(style="thin", color="D0D5DD"),
        bottom=Side(style="thin", color="D0D5DD"),
    )
    for col, (_key, label) in enumerate(IMPORT_TEMPLATE_COLUMNS, 1):
        cell = sheet.cell(1, col, label)
        cell.font = Font(bold=True, color="FFFFFF", size=10)
        cell.fill = header_fill
        cell.alignment = wrap
        cell.border = thin
        sheet.column_dimensions[get_column_letter(col)].width = min(
            28, max(14, len(label.replace("\n", " ")) + 2)
        )
    for col, (key, _label) in enumerate(IMPORT_TEMPLATE_COLUMNS, 1):
        cell = sheet.cell(2, col, IMPORT_TEMPLATE_SAMPLE.get(key, ""))
        cell.alignment = wrap
        cell.border = thin
        cell.font = Font(size=9)
    last_col = get_column_letter(len(IMPORT_TEMPLATE_COLUMNS))
    sheet.auto_filter.ref = f"A1:{last_col}2"
    sheet.freeze_panes = "A2"
    sheet.row_dimensions[1].height = 36

    notes = workbook.create_sheet("Notes")
    notes["A1"] = "Topic"
    notes["B1"] = "How this file is used"
    notes["A1"].font = Font(bold=True, color="FFFFFF", size=10)
    notes["B1"].font = Font(bold=True, color="FFFFFF", size=10)
    notes["A1"].fill = header_fill
    notes["B1"].fill = header_fill
    notes.column_dimensions["A"].width = 18
    notes.column_dimensions["B"].width = 88
    for index, (topic, detail) in enumerate(IMPORT_TEMPLATE_NOTES, 2):
        notes.cell(index, 1, topic)
        notes.cell(index, 2, detail)
        notes.cell(index, 2).alignment = Alignment(wrap_text=True, vertical="center")
        notes.row_dimensions[index].height = 36
    notes.freeze_panes = "A2"

    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
