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
        filled = [c for c in row if c not in (None, "")]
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
_PLAIN_NUMBER_RE = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)")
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


def _to_decimal(text: str) -> Decimal | None:
    cleaned = (
        text.replace(",", "").replace("\u2212", "-").replace("\u2013", "-").strip()
    )
    if not cleaned or cleaned in {".", "-", "+"}:
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def parse_number(raw) -> tuple[Decimal | None, str]:
    if raw is None or raw == "":
        return None, ""
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return Decimal(str(raw)), str(raw)
    text = cell_text(raw)
    masked = _DATE_TOKEN_RE.sub(" ", text)
    unit_match = _UNIT_NUMBER_RE.search(masked)
    if unit_match:
        amount = _to_decimal(unit_match.group("num"))
        if amount is not None:
            return amount, text
    match = _PLAIN_NUMBER_RE.search(masked.replace(",", ""))
    if not match:
        return None, text
    amount = _to_decimal(match.group(0))
    return (amount, text) if amount is not None else (None, text)


def _excel_serial_date(value) -> dt.date | None:
    try:
        serial = float(value)
    except (TypeError, ValueError):
        return None
    if serial != serial or serial < 20000 or serial > 80000:
        return None
    return dt.date(1899, 12, 30) + dt.timedelta(days=int(round(serial)))


def _strptime_date(text: str) -> dt.date | None:
    token = text.strip()
    if not token:
        return None
    for fmt in _DATE_FORMATS:
        try:
            parsed = dt.datetime.strptime(token, fmt)
        except ValueError:
            continue
        if fmt in {"%b %Y", "%B %Y"}:
            return dt.date(parsed.year, parsed.month, 1)
        return parsed.date()
    return None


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
    direct = _strptime_date(text)
    if direct:
        return direct
    for match in _DATE_TOKEN_RE.finditer(text):
        parsed = _strptime_date(match.group(0))
        if parsed:
            return parsed
    if re.fullmatch(r"\d{5}", text):
        return _excel_serial_date(text)
    return None


def parse_month(raw) -> dt.date | None:
    text = cell_text(raw)
    if text:
        try:
            return dt.datetime.strptime(text[:7], "%Y-%m").date().replace(day=1)
        except ValueError:
            pass
    parsed = parse_date(raw)
    return parsed.replace(day=1) if parsed else None


def parse_pct(raw) -> tuple[Decimal | None, str]:
    value, text = parse_number(raw)
    if value is None:
        return None, "AS_GIVEN"
    if value < 0:
        return value, "AS_GIVEN"
    if value <= 1:
        return value * 100, "RESCALED_FROM_FRACTION"
    if value > 100:
        return Decimal("100"), "AS_GIVEN"
    return value, "AS_GIVEN"


def slug(value: str) -> str:
    value = cell_text(value).lower()
    value = re.sub(r"[^a-z0-9]+", "-", value).strip("-")
    return value or "blank"


SKIP_SHEET_NAMES = {"notes", "instructions", "readme", "how to use"}

IMPORT_TEMPLATE_COLUMNS = [
    ("sl_no", "Sl. No."),
    ("district", "District Name"),
    ("constituency", "Vidhan Sabha"),
    ("block", "Block"),
    ("location", "Location"),
    ("fund", "Source of Fund"),
    ("project_group_name", "Project Group"),
    ("project_name", "Name of Project"),
    ("description", "Description"),
    ("project_letter_num", "Project Letter No."),
    ("aa_amount", "A. A Amount (Cr)"),
    ("aa_amount_comments", "A.A. Amount Comments"),
    ("revised_aa_amount", "Revised A.A. Amount (In Cr.)"),
    ("aa_amount_revision_date", "Revised A.A. Date"),
    ("revised_aa_comments", "Revised A.A. Comments"),
    ("nit_publish_date", "NIT Publish Date"),
    ("nit_publish_comment", "NIT Comments"),
    ("tec_completed", "TEC Completed"),
    ("tec_completed_comment", "TEC Comments"),
    ("financial_complete", "Financial Complete"),
    ("financial_complete_comment", "Financial Complete Comments"),
    ("loa_issued", "LoA Issued"),
    ("loa_issued_note", "LoA (Yes / No / comments)"),
    ("agency", "Name of Agency"),
    ("agency_notes", "Agency Notes"),
    ("agreement_amount", "Agreement Amount (Cr.)"),
    ("agreement_amount_comments", "Agreement Amount Comments"),
    ("revised_amount", "Revised Amount (In Cr.)"),
    ("agreement_date", "Agreement Date"),
    ("work_order_date", "Work Order Date"),
    ("start_date", "Date of Start"),
    ("duration_tentative", "Tentative Duration (Months)"),
    ("duration_actual", "Actual Duration (Months)"),
    ("completion_date", "Date of Completion"),
    ("physical_pct", "Physical (%) Progress"),
    ("financial_pct", "Financial (%) Progress"),
    ("current_status", "Current Status"),
    ("remarks", "Remarks"),
    ("expected_completion", "Expected date of Completion"),
    ("bill_submitted_date", "Bill submitted date"),
    ("bill_date", "Bill date"),
    ("bill_reimbursed_date", "Bill reimbursed date"),
    ("bill_amount_hq", "Bill Amount Submitted in (HQ)"),
    ("bill_remarks", "Bill remarks"),
    ("expenditure", "Total expenditure incurred (In Cr.)"),
    ("expenditure_as_of_month", "Expenditure as of month"),
    ("fund_requirement", "Fund requirement (In Cr.)"),
    ("fund_required_month", "Fund required month"),
    ("forecast_remarks", "Forecast remarks"),
]

IMPORT_TEMPLATE_SAMPLE = {
    "sl_no": 1,
    "district": "Patna",
    "constituency": "Bankipur",
    "block": "Patna Sadar",
    "location": "Sample location",
    "fund": "PM-ABHIM",
    "project_group_name": "APHC",
    "project_name": "Sample APHC (replace this row)",
    "description": "Example row — replace with a real project before import.",
    "project_letter_num": "SAMPLE/AA/001",
    "aa_amount": 1.25,
    "aa_amount_comments": "Sanctioned for APHC building",
    "revised_aa_amount": 1.4,
    "aa_amount_revision_date": dt.date(2025, 6, 15),
    "revised_aa_comments": "Revision after site survey",
    "nit_publish_date": dt.date(2025, 7, 1),
    "nit_publish_comment": "Published on website",
    "tec_completed": dt.date(2025, 8, 10),
    "tec_completed_comment": "TEC recommended",
    "financial_complete": dt.date(2025, 8, 20),
    "financial_complete_comment": "L1 identified",
    "loa_issued": dt.date(2025, 9, 1),
    "loa_issued_note": "Yes",
    "agency": "Sample Construction Pvt. Ltd.",
    "agency_notes": "Selected after re-tender",
    "agreement_amount": 1.35,
    "agreement_amount_comments": "Work allotted in package",
    "revised_amount": "",
    "agreement_date": dt.date(2025, 9, 15),
    "work_order_date": dt.date(2025, 9, 20),
    "start_date": dt.date(2025, 10, 1),
    "duration_tentative": 18,
    "duration_actual": "",
    "completion_date": "",
    "physical_pct": 10,
    "financial_pct": 5,
    "current_status": "In Progress",
    "remarks": "Example remarks",
    "expected_completion": dt.date(2027, 3, 31),
    "bill_submitted_date": dt.date(2026, 9, 1),
    "bill_date": dt.date(2026, 8, 20),
    "bill_reimbursed_date": dt.date(2026, 9, 15),
    "bill_amount_hq": 0.45,
    "bill_remarks": "Bill at HQ",
    "expenditure": 0.9,
    "expenditure_as_of_month": dt.date(2026, 9, 1),
    "fund_requirement": 1.1,
    "fund_required_month": dt.date(2026, 9, 1),
    "forecast_remarks": "Fund needed this month",
}

IMPORT_TEMPLATE_NOTES = [
    (
        "Required",
        "District Name and Name of Project are required. Blank project-name rows are skipped.",
    ),
    (
        "Matching",
        "Project Letter No. matches an existing project. If blank, district + name (+ location/block) is used.",
    ),
    (
        "As-on date",
        "Choose the as-on date in the Import form, not in this file. Physical and financial % become that month’s progress.",
    ),
    (
        "Dates",
        "Use YYYY-MM-DD or an Excel date cell. Tender dates (NIT, TEC, financial bid, LoA) and execution dates all import.",
    ),
    (
        "Amounts",
        "A.A., revised A.A., agreement, revised amounts, bill amount (HQ), expenditure, and fund requirement are in crore.",
    ),
    (
        "Finance rows",
        "Bill fields write a financial report. Expenditure / fund-required fields write a financial forecast (month defaults to the import as-on month when blank).",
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


PROJECT_REPORT_KEYS = {
    "physical_pct",
    "financial_pct",
    "current_status",
    "remarks",
}
FINANCIAL_REPORT_KEYS = {
    "bill_submitted_date",
    "bill_date",
    "bill_reimbursed_date",
    "bill_amount_hq",
    "bill_remarks",
}
FINANCIAL_FORECAST_KEYS = {
    "expenditure",
    "expenditure_as_of_month",
    "fund_requirement",
    "fund_required_month",
    "forecast_remarks",
}

FIELD_GROUP_LABELS = {
    "project": "Project",
    "project_report": "Project report",
    "financial_report": "Financial report",
    "financial_forecast": "Financial forecast",
}


def field_group_for(spec: ImportFieldSpec) -> str:
    if spec.group:
        return spec.group
    if spec.key in FINANCIAL_FORECAST_KEYS or spec.family == "forecast":
        return "financial_forecast"
    if spec.key in FINANCIAL_REPORT_KEYS or spec.family == "finance":
        return "financial_report"
    if spec.key in PROJECT_REPORT_KEYS:
        return "project_report"
    return "project"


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
        "block",
        "Block",
        "place",
        aliases=("block",),
        require=("block",),
    ),
    ImportFieldSpec(
        "location",
        "Location",
        "place",
        aliases=("location",),
        require=("location",),
    ),
    ImportFieldSpec(
        "fund",
        "Source of Fund",
        "project",
        aliases=("source of fund",),
        require=("source",),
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
        exclude=("group", "letter"),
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
        "A.A. Amount Comments",
        "aa",
        aliases=(
            "a a amount comments",
            "aa amount comments",
            "aaamount comments",
            "aaamountcomments",
            "a a comments",
            "aa comments",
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
        aliases=("physical progress",),
        require=("physical",),
    ),
    ImportFieldSpec(
        "financial_pct",
        "Financial (%) Progress",
        "execution",
        aliases=("financial progress",),
        require=("financial",),
        exclude=("complete", "expenditure", "incurred", "fund"),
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
        aliases=("bill remarks", "financial report remarks"),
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
        aliases=("forecast remarks", "financial forecast remarks"),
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
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            folded = sheet_name.strip().lower()
            if folded in SKIP_SHEET_NAMES or re.fullmatch(r"sheet\d+", folded):
                continue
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
class ParsedRow:
    source_sheet: str
    source_row: int
    district_raw: str
    constituency_raw: str
    block_raw: str
    location_raw: str
    project_name: str
    fund_raw: str
    aa_raw: str
    aa_value: Decimal | None
    agency_raw: str
    agreement_raw: str
    start_raw: str
    completion_raw: str
    physical_pct: Decimal | None
    financial_pct: Decimal | None
    pct_scale: str
    status_text: str
    remarks: str
    expected_completion_raw: str
    sanction_raw: str = ""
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
    issues: list[ParsedIssue] = field(default_factory=list)


def _parse_amount_at(raw, index: int | None) -> tuple[Decimal | None, str]:
    if index is None or index >= len(raw):
        return None, ""
    return parse_number(raw[index])


def _parse_pct_at(raw, index: int | None) -> tuple[Decimal | None, str]:
    if index is None or index >= len(raw):
        return None, "AS_GIVEN"
    return parse_pct(raw[index])


def parse_district_wise(path, column_map: dict | None = None) -> list[ParsedRow]:
    wb = load_workbook(path, data_only=True)
    rows: list[ParsedRow] = []
    try:
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            folded = sheet_name.strip().lower()
            if folded in SKIP_SHEET_NAMES or re.fullmatch(r"sheet\d+", folded):
                continue
            sheet_rows = _sheet_rows_with_merges(ws)
            preview = sheet_rows[:8]
            if not preview or not any(
                any(c not in (None, "") for c in r) for r in preview
            ):
                continue
            hr = header_row_index(preview)
            headers = [cell_text(c) for c in preview[hr]]
            indices = indices_from_headers(headers, column_map)
            i_proj = indices.get("project_name")
            if i_proj is None:
                i_proj = find_col(headers, "name of project")
            if i_proj is None:
                i_proj = find_col(headers, "project", exclude=("group", "letter"))
            if i_proj is None:
                continue
            indices.setdefault("project_name", i_proj)
            excel_row = hr + 1
            for raw in sheet_rows[hr + 1 :]:
                excel_row += 1
                project_name = col_text(raw, indices.get("project_name"))
                if not project_name:
                    continue
                aa_value, aa_raw = _parse_amount_at(raw, indices.get("aa_amount"))
                rev_aa_value, rev_aa_raw = _parse_amount_at(
                    raw, indices.get("revised_aa_amount")
                )
                rev_amt_value, rev_amt_raw = _parse_amount_at(
                    raw, indices.get("revised_amount")
                )
                phys, phys_scale = _parse_pct_at(raw, indices.get("physical_pct"))
                fin, _ = _parse_pct_at(raw, indices.get("financial_pct"))
                bill_hq_value, bill_hq_raw = _parse_amount_at(
                    raw, indices.get("bill_amount_hq")
                )
                fund_req_value, fund_req_raw = _parse_amount_at(
                    raw, indices.get("fund_requirement")
                )
                expenditure_value, expenditure_raw = _parse_amount_at(
                    raw, indices.get("expenditure")
                )
                parsed = ParsedRow(
                    source_sheet=sheet_name,
                    source_row=excel_row,
                    district_raw=col_text(raw, indices.get("district")) or sheet_name,
                    constituency_raw=col_text(raw, indices.get("constituency")),
                    block_raw=col_text(raw, indices.get("block")),
                    location_raw=col_text(raw, indices.get("location")),
                    project_name=project_name,
                    fund_raw=col_text(raw, indices.get("fund")),
                    aa_raw=aa_raw,
                    aa_value=aa_value,
                    agency_raw=col_text(raw, indices.get("agency")),
                    agreement_raw=col_text(raw, indices.get("agreement_amount")),
                    start_raw=col_text(raw, indices.get("start_date")),
                    completion_raw=col_text(raw, indices.get("completion_date")),
                    physical_pct=phys,
                    financial_pct=fin,
                    pct_scale=phys_scale,
                    status_text=col_text(raw, indices.get("current_status")),
                    remarks=col_text(raw, indices.get("remarks")),
                    expected_completion_raw=col_text(
                        raw, indices.get("expected_completion")
                    ),
                    sanction_raw=col_text(raw, indices.get("project_letter_num")),
                    revised_aa_raw=rev_aa_raw,
                    revised_aa_value=rev_aa_value,
                    nit_publish_raw=col_text(raw, indices.get("nit_publish_date")),
                    tec_completed_raw=col_text(raw, indices.get("tec_completed")),
                    financial_complete_raw=col_text(
                        raw, indices.get("financial_complete")
                    ),
                    loa_issued_raw=col_text(raw, indices.get("loa_issued")),
                    revised_amount_raw=rev_amt_raw,
                    revised_amount_value=rev_amt_value,
                    agreement_date_raw=col_text(raw, indices.get("agreement_date")),
                    work_order_date_raw=col_text(raw, indices.get("work_order_date")),
                    duration_months_raw=col_text(
                        raw, indices.get("duration_tentative")
                    )[:80],
                    project_group_raw=col_text(raw, indices.get("project_group_name"))[
                        :255
                    ],
                    description_raw=col_text(raw, indices.get("description")),
                    revised_aa_date_raw=col_text(
                        raw, indices.get("aa_amount_revision_date")
                    ),
                    revised_aa_comments=col_text(
                        raw, indices.get("revised_aa_comments")
                    ),
                    aa_amount_comments=col_text(raw, indices.get("aa_amount_comments")),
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
                    agreement_amount_comments=col_text(
                        raw, indices.get("agreement_amount_comments")
                    ),
                    bill_submitted_date_raw=col_text(
                        raw, indices.get("bill_submitted_date")
                    ),
                    bill_date_raw=col_text(raw, indices.get("bill_date")),
                    bill_reimbursed_date_raw=col_text(
                        raw, indices.get("bill_reimbursed_date")
                    ),
                    bill_amount_hq_raw=bill_hq_raw,
                    bill_amount_hq_value=bill_hq_value,
                    bill_remarks=col_text(raw, indices.get("bill_remarks")),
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
    sheet.title = "Project metadata"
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
            28, max(14, len(label) + 2)
        )
    for col, (key, _label) in enumerate(IMPORT_TEMPLATE_COLUMNS, 1):
        cell = sheet.cell(2, col, IMPORT_TEMPLATE_SAMPLE.get(key, ""))
        cell.alignment = wrap
        cell.border = thin
        cell.font = Font(size=9)
    last_col = get_column_letter(len(IMPORT_TEMPLATE_COLUMNS))
    sheet.auto_filter.ref = f"A1:{last_col}2"
    sheet.freeze_panes = "A2"
    sheet.row_dimensions[1].height = 28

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
