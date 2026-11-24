from __future__ import annotations

import re
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

from django.http import HttpResponse
from openpyxl import Workbook

from .generators import COMPLETED_STATUSES, _header_style, excel_filename
from .master_grid import STAGE_COLUMNS
from .parser import parse_date, parse_number, slug

MAX_SHEETS = 300
BLANK_SHEET = "(Blank)"
BLANK_FILTER = "__blank__"
INVALID_SHEET_CHARS = re.compile(r"[\\/*?:\[\]]+")
CHILD_SHEET_KEYS = {"block", "constituency", "subdivision", "panchayat"}

SHEET_BY_OPTIONS = [
    ("", "One sheet (no grouping)"),
    ("district", "District Name"),
    ("constituency", "Vidhan Sabha"),
    ("subdivision", "Sub Division"),
    ("block", "Block"),
    ("panchayat", "Panchayat"),
    ("region", "North / South"),
    ("fund", "Source of Fund"),
    ("project_group_name", "Project Group"),
    ("agency", "Name of Agency"),
    ("status_label", "Status"),
    ("current_status", "Current Status"),
    ("facility_type", "Facility Type"),
    ("major_project_class", "Major project class"),
    ("loa_issued_note", "LoA Issued"),
]

EXTRA_COLUMNS = []
SKIP_DATA_KEYS = {"sl_no", "loa_issued_file", "loa_issued_file_url"}
DEFAULT_COLUMNS = [
    "district",
    "constituency",
    "fund",
    "project_name",
    "aa_amount",
    "agency",
    "start_date",
    "physical_pct",
    "current_status",
    "expected_completion",
]
EXTRAS_AFTER = {}

FILTER_TEXT = [
    ("district", "District Name", "details"),
    ("constituency", "Vidhan Sabha", "details"),
    ("subdivision", "Subdivision", "details"),
    ("block", "Block", "details"),
    ("panchayat", "Panchayat", "details"),
    ("ward_no", "Ward", "details"),
    ("fund", "Source of Fund", "details"),
    ("facility_type", "Facility Type", "details"),
    ("agency", "Name of Agency", "details"),
    ("agency_notes", "Agency Notes", "details"),
    ("current_status", "Current Status", "other"),
    ("loa_issued", "LoA Issued", "other"),
    ("land_issue_details", "Land Issue Details", "other"),
    ("remarks", "Remarks", "other"),
]
FILTER_NUMBER = [
    ("aa_amount", "A. A Amount (Cr)", "amount"),
    ("revised_aa_amount", "Revised A.A. Amount (In Cr.)", "amount"),
    ("agreement_amount", "Agreement Amount (Cr.)", "amount"),
    ("revised_amount", "Revised Amount (In Cr.)", "amount"),
    ("duration_tentative", "Duration In Month", "amount"),
    ("physical_pct", "Present Physical (%)", "amount"),
    ("financial_pct", "Present Financial (%)", "amount"),
    ("previous_physical_pct", "Previous Physical (%)", "amount"),
    ("previous_financial_pct", "Previous Financial (%)", "amount"),
    ("difference_physical_pct", "Difference in Physical (%)", "amount"),
    ("difference_financial_pct", "Difference in Financial (%)", "amount"),
    ("bill_amount_hq", "Bill Amount Submitted in (HQ)", "amount"),
    ("expenditure", "Financial expenditure incurred (in Cr.)", "amount"),
    ("fund_requirement", "Up to Date Fund required in current month (In Cr)", "amount"),
    ("fund_requirement_2026_09", "Fund requirement for September'26 (In Cr)", "amount"),
    ("fund_requirement_2026_10", "Fund requirement for October'26 (In Cr)", "amount"),
    ("fund_requirement_2026_11", "Fund requirement for November'26 (In Cr)", "amount"),
    ("fund_requirement_2026_12", "Fund requirement for December'26 (In Cr)", "amount"),
]
FILTER_DATE = [
    ("nit_publish_date", "NIT Publish Date", "dates"),
    ("tec_completed", "TEC Completed", "dates"),
    ("financial_complete", "Financial Complete", "dates"),
    ("agreement_date", "Agreement Date", "dates"),
    ("work_order_date", "Work Order Date", "dates"),
    ("start_date", "Date of Start", "dates"),
    ("completion_date", "Date of Completion", "dates"),
    ("expected_completion", "Expected date of Completion", "dates"),
    ("actual_completion_date", "Actual Date of Completion", "dates"),
    ("bill_submitted_date", "Date of Bill Submitted", "dates"),
]
# Free-text columns that are too unique for a value checklist; filtered by rule only.
FILTER_MATCH = [
    ("project_name", "Name of Project", "search"),
    ("location", "Location", "search"),
]
# Project-form stage columns: long text is rule-searched, short text gets a checklist.
_STAGE_FILTERS = {
    "note": (FILTER_MATCH, "search"),
    "text": (FILTER_TEXT, "other"),
    "yesno": (FILTER_TEXT, "other"),
    "issue_status": (FILTER_TEXT, "other"),
    "amount": (FILTER_NUMBER, "amount"),
    "pct": (FILTER_NUMBER, "amount"),
    "int": (FILTER_NUMBER, "amount"),
    "date": (FILTER_DATE, "dates"),
}
for _col in STAGE_COLUMNS:
    _catalog, _group = _STAGE_FILTERS[_col.kind]
    _catalog.append((_col.key, _col.label, _group))
NUMBER_OPS = [
    ("eq", "="),
    ("neq", "≠"),
    ("gt", ">"),
    ("gte", "≥"),
    ("lt", "<"),
    ("lte", "≤"),
]
RANGE_OPS = [
    ("between", "between"),
    ("not_between", "not between"),
    ("blank", "is blank"),
    ("not_blank", "has a value"),
]
FILTER_OPS = NUMBER_OPS + RANGE_OPS
TEXT_MATCH_OPS = [
    ("contains", "contains"),
    ("not_contains", "does not contain"),
    ("starts_with", "starts with"),
    ("ends_with", "ends with"),
    ("equals", "equals"),
    ("blank", "is blank"),
    ("not_blank", "has a value"),
]
VALUELESS_OPS = {"blank", "not_blank"}
TWO_VALUE_OPS = {"between", "not_between"}
NEGATIVE_OPS = {"neq", "not_between"}
# A field may carry several conditions (e.g. amount > 50 AND < 100) joined by AND / OR.
MAX_CONDITIONS = 5
CONDITION_JOINS = {"and", "or"}
KEYWORD_MODES = {"all", "any"}
KEYWORD_MAX_LENGTH = 500
KEYWORD_TOKEN = re.compile(r'(-?)"([^"]+)"|(-?)(\S+)')


def raw_interactive_columns():
    from .column_layouts import master_register_pairs
    from .views import column_category

    seen = set()
    columns = []
    for key, label in master_register_pairs():
        if key in SKIP_DATA_KEYS or key in seen:
            continue
        seen.add(key)
        category, category_label = column_category(key)
        columns.append(
            {
                "key": key,
                "label": label,
                "category": category,
                "category_label": category_label,
            }
        )
        for extra_key, extra_label in EXTRAS_AFTER.get(key, ()):
            if extra_key in SKIP_DATA_KEYS or extra_key in seen:
                continue
            seen.add(extra_key)
            columns.append({"key": extra_key, "label": extra_label})
    for key, label in EXTRA_COLUMNS:
        if key in SKIP_DATA_KEYS or key in seen:
            continue
        seen.add(key)
        columns.append({"key": key, "label": label})
    return columns


def _column_catalog():
    from .column_layouts import ordered_column_dicts

    return ordered_column_dicts("interactive", raw_interactive_columns())


def interactive_meta():
    from .abstract import STATUS_PRIORITY_SORT_KEY

    columns = _column_catalog()
    allowed = {col["key"] for col in columns}
    sheet_by = [
        {"key": key, "label": label}
        for key, label in SHEET_BY_OPTIONS
        if not key or key in allowed
    ]
    default_keys = set(DEFAULT_COLUMNS)
    return {
        "sheet_by": sheet_by,
        "columns": columns,
        "defaults": {
            "sheet_by": "district",
            "columns": [col["key"] for col in columns if col["key"] in default_keys],
            "order_by": STATUS_PRIORITY_SORT_KEY,
            "order_dir": "asc",
        },
        "order_by": [
            {
                "key": STATUS_PRIORITY_SORT_KEY,
                "label": "Status priority (In Progress by A.A. Amount → … → Completed → In-tender)",
            },
            *[{"key": col["key"], "label": col["label"]} for col in columns],
        ],
        "filter_ops": {
            "number": FILTER_OPS,
            "date": FILTER_OPS,
            "text": TEXT_MATCH_OPS,
        },
        "max_sheets": MAX_SHEETS,
    }


def _column_lookup():
    return {col["key"]: col["label"] for col in _column_catalog()}


def _order_columns(columns):
    rank = {col["key"]: index for index, col in enumerate(_column_catalog())}
    return sorted(columns, key=lambda col: rank.get(col["key"], len(rank)))


def _resolve_columns(keys):
    lookup = _column_lookup()
    selected = []
    seen = set()
    for key in keys or []:
        key = str(key or "").strip()
        if not key or key in SKIP_DATA_KEYS or key in seen or key not in lookup:
            continue
        seen.add(key)
        selected.append({"key": key, "label": lookup[key]})
    if not selected:
        raise ValueError("Select at least one column for the sheet.")
    # Preserve the caller's order (preset / column-sequence). Do not re-rank by catalog.
    return selected


def _resolve_sheet_by(key):
    key = "" if key is None else str(key).strip()
    allowed = {item["key"] for item in interactive_meta()["sheet_by"]}
    if key not in allowed:
        raise ValueError("Unknown sheet grouping column.")
    return key


def _cell(row, key):
    value = row.get(key) if isinstance(row, dict) else None
    if value is None:
        return ""
    return str(value).strip()


def _sheet_identity(value):
    text = (value or "").strip()
    name = text or BLANK_SHEET
    code = slug(text) if text else "blank"
    return code, name


def _row_sheet_identity(row, sheet_by, qualify_child=False):
    if not sheet_by:
        return "all", "All projects"
    value = _cell(row, sheet_by)
    if qualify_child and sheet_by in CHILD_SHEET_KEYS:
        district = _cell(row, "district") or BLANK_SHEET
        child = value or BLANK_SHEET
        name = f"{district} · {child}"
        return slug(f"{district}-{child}"), name
    return _sheet_identity(value)


def _safe_sheet_title(name, used):
    cleaned = INVALID_SHEET_CHARS.sub(" ", name or BLANK_SHEET).strip() or BLANK_SHEET
    cleaned = " ".join(cleaned.split())
    base = cleaned[:31]
    title = base
    index = 2
    while title.lower() in used:
        suffix = f" ({index})"
        title = f"{base[: 31 - len(suffix)]}{suffix}"
        index += 1
    used.add(title.lower())
    return title


def _project_rows(as_on_date=None, request=None, register_view=None):
    """``register_view`` limits the rows to a list opened in the Projects register."""
    from .master_grid import (_serialize_master, master_report_qs,
                              register_view_filter)

    rows = []
    extra_filter = None
    if register_view and isinstance(register_view, dict):
        extra_filter = register_view_filter(request, register_view)
    qs = master_report_qs(
        request, as_on_date=as_on_date, extra_filter=extra_filter, stage_columns=True
    )
    for sl_no, row in enumerate(qs, 1):
        rows.append(_serialize_master(row, sl_no=sl_no, request=request))
    return rows


def _normalize_setup_filters(raw):
    data = raw if isinstance(raw, dict) else {}
    text = {}
    allowed_text = {key for key, _label, _group in FILTER_TEXT}
    for key, values in (data.get("text") or {}).items():
        if key not in allowed_text:
            continue
        picked = []
        seen = set()
        for item in values or []:
            value = "" if item in (None, "", BLANK_FILTER) else str(item).strip()
            if value in seen:
                continue
            seen.add(value)
            picked.append(value)
        # Empty list means "None selected" in the UI and always matches zero rows.
        # Treat it as no filter so a stray None click cannot wipe the report.
        if picked:
            text[key] = picked
    number = {}
    allowed_number = {key for key, _label, _group in FILTER_NUMBER}
    for key, rule in (data.get("number") or {}).items():
        if key not in allowed_number:
            continue
        normalized = _normalize_range_rule(rule)
        if normalized:
            number[key] = normalized
    dates = {}
    allowed_dates = {key for key, _label, _group in FILTER_DATE}
    for key, rule in (data.get("date") or {}).items():
        if key not in allowed_dates:
            continue
        normalized = _normalize_range_rule(rule)
        if normalized:
            dates[key] = normalized
    text_match = {}
    allowed_match = {key for key, _label, _group in FILTER_TEXT + FILTER_MATCH}
    for key, rule in (data.get("text_match") or {}).items():
        if key not in allowed_match:
            continue
        normalized = _normalize_condition_group(rule, _normalize_text_condition)
        if normalized:
            text_match[key] = normalized
    result = {"text": text, "number": number, "date": dates}
    if text_match:
        result["text_match"] = text_match
    keyword = _normalize_keyword(data.get("keyword"))
    if keyword:
        result["keyword"] = keyword
    return result


def _normalize_range_rule(rule):
    return _normalize_condition_group(rule, _normalize_range_condition)


def _normalize_condition_group(rule, normalize_one):
    """Normalize a field rule that may hold several conditions.

    Accepts the legacy single-condition shape ``{op, value[, value_to]}`` or
    ``{join, conditions: [...]}``. One surviving condition is stored flat; two or
    more keep the first condition's fields on top (so older readers still see a
    valid ``op``/``value``) plus ``join`` and ``conditions``.
    """
    if not isinstance(rule, dict):
        return None
    raw_conditions = rule.get("conditions")
    if not isinstance(raw_conditions, list) or not raw_conditions:
        raw_conditions = [rule]
    conditions = []
    for item in raw_conditions[:MAX_CONDITIONS]:
        normalized = normalize_one(item)
        if normalized:
            conditions.append(normalized)
    if not conditions:
        return None
    if len(conditions) == 1:
        return conditions[0]
    join = str(rule.get("join") or "and").strip().lower()
    if join not in CONDITION_JOINS:
        join = "and"
    return {**conditions[0], "join": join, "conditions": conditions}


def _rule_conditions(rule):
    conditions = rule.get("conditions") if isinstance(rule, dict) else None
    if isinstance(conditions, list) and conditions:
        join = rule.get("join") if rule.get("join") in CONDITION_JOINS else "and"
        return conditions, join
    return ([rule] if isinstance(rule, dict) else []), "and"


def _normalize_range_condition(rule):
    if not isinstance(rule, dict):
        return None
    op = str(rule.get("op") or "").strip()
    if op not in {item[0] for item in FILTER_OPS}:
        return None
    if op in VALUELESS_OPS:
        return {"op": op, "value": ""}
    value = str(rule.get("value") or "").strip()
    if op in TWO_VALUE_OPS:
        # Either end may be left open: "between 5 and (blank)" means ≥ 5.
        value_to = str(rule.get("value_to") or "").strip()
        if not value and not value_to:
            return None
        return {"op": op, "value": value, "value_to": value_to}
    if not value:
        return None
    return {"op": op, "value": value}


def _normalize_text_condition(rule):
    if not isinstance(rule, dict):
        return None
    op = str(rule.get("op") or "").strip()
    if op not in {item[0] for item in TEXT_MATCH_OPS}:
        return None
    if op in VALUELESS_OPS:
        return {"op": op, "value": ""}
    value = str(rule.get("value") or "").strip()
    if not value:
        return None
    return {"op": op, "value": value[:KEYWORD_MAX_LENGTH]}


def _normalize_keyword(raw):
    if isinstance(raw, str):
        raw = {"value": raw}
    if not isinstance(raw, dict):
        return None
    value = str(raw.get("value") or "").strip()[:KEYWORD_MAX_LENGTH]
    if not value:
        return None
    field = str(raw.get("field") or "").strip()
    if field and field not in _column_lookup():
        field = ""
    mode = str(raw.get("mode") or "all").strip()
    if mode not in KEYWORD_MODES:
        mode = "all"
    return {"value": value, "field": field, "mode": mode}


def _keyword_terms(text):
    include = []
    exclude = []
    for match in KEYWORD_TOKEN.finditer(text or ""):
        negate = match.group(1) or match.group(3)
        term = (match.group(2) or match.group(4) or "").strip().casefold()
        if not term or term == "-":
            continue
        (exclude if negate else include).append(term)
    return include, exclude


def _keyword_matcher(keyword):
    """Build a row predicate for the global keyword search.

    Words are AND-ed (or OR-ed when mode is "any"), "quoted phrases" match
    exactly, and a leading "-" excludes rows containing that word/phrase.
    """
    if not keyword:
        return None
    include, exclude = _keyword_terms(keyword.get("value"))
    if not include and not exclude:
        return None
    field = keyword.get("field") or ""
    keys = [field] if field else [col["key"] for col in _column_catalog()]
    match_any = keyword.get("mode") == "any"

    def matches(row):
        hay = "\n".join(_cell(row, key) for key in keys).casefold()
        if any(term in hay for term in exclude):
            return False
        if not include:
            return True
        if match_any:
            return any(term in hay for term in include)
        return all(term in hay for term in include)

    return matches


def _text_match(op, cell, needle):
    if op == "blank":
        return cell == ""
    if op == "not_blank":
        return cell != ""
    hay = cell.casefold()
    needle = needle.casefold()
    if op == "contains":
        return needle in hay
    if op == "not_contains":
        return needle not in hay
    if op == "starts_with":
        return hay.startswith(needle)
    if op == "ends_with":
        return hay.endswith(needle)
    if op == "equals":
        return hay == needle
    return True


def _joined(join, results):
    return any(results) if join == "or" else all(results)


def _compile_range_condition(rule, parse):
    op = rule.get("op")
    if op in VALUELESS_OPS:
        return op, None, None
    low = parse(rule.get("value") or "")
    if op in TWO_VALUE_OPS:
        high = parse(rule.get("value_to") or "")
        if low is None and high is None:
            return None
        if low is not None and high is not None and low > high:
            low, high = high, low
        return op, low, high
    if low is None:
        return None
    return op, low, None


def _compile_range_rules(rules, parse):
    """Return ``[(key, join, [(op, low, high), ...]), ...]``."""
    compiled = []
    for key, rule in rules.items():
        conditions, join = _rule_conditions(rule)
        parts = []
        for condition in conditions:
            part = _compile_range_condition(condition, parse)
            if part:
                parts.append(part)
        if parts:
            compiled.append((key, join, parts))
    return compiled


def _range_matches(op, raw, parsed, low, high):
    if op == "blank":
        return raw == ""
    if op == "not_blank":
        return raw != ""
    if parsed is None:
        # Like Excel: a blank/non-numeric cell is "not equal" to any value and
        # "not between" any range, so negative ops keep it.
        return op in NEGATIVE_OPS
    if op in TWO_VALUE_OPS:
        inside = (low is None or parsed >= low) and (high is None or parsed <= high)
        return inside if op == "between" else not inside
    return _compare(op, parsed, low)


def _range_group_matches(row, key, join, parts, parse):
    raw = _cell(row, key)
    parsed = parse(raw)
    return _joined(
        join, (_range_matches(op, raw, parsed, low, high) for op, low, high in parts)
    )


def _compare(op, left, right):
    if op == "eq":
        return left == right
    if op == "neq":
        return left != right
    if op == "gt":
        return left > right
    if op == "gte":
        return left >= right
    if op == "lt":
        return left < right
    if op == "lte":
        return left <= right
    return True


def _apply_setup_filters(rows, filters):
    text = filters.get("text") or {}
    numbers = filters.get("number") or {}
    dates = filters.get("date") or {}
    text_match = filters.get("text_match") or {}
    keyword = _keyword_matcher(filters.get("keyword"))
    if not text and not numbers and not dates and not text_match and not keyword:
        return rows
    text_sets = {key: set(values) for key, values in text.items()}

    def number_parse(value):
        return parse_number(value)[0]

    number_rules = _compile_range_rules(numbers, number_parse)
    date_rules = _compile_range_rules(dates, parse_date)
    match_rules = []
    for key, rule in text_match.items():
        conditions, join = _rule_conditions(rule)
        parts = [
            (item.get("op"), item.get("value") or "")
            for item in conditions
            if isinstance(item, dict)
        ]
        if parts:
            match_rules.append((key, join, parts))
    matched = []
    for row in rows:
        if any(_cell(row, key) not in allowed for key, allowed in text_sets.items()):
            continue
        if not all(
            _joined(join, (_text_match(op, _cell(row, key), needle) for op, needle in parts))
            for key, join, parts in match_rules
        ):
            continue
        if not all(
            _range_group_matches(row, key, join, parts, number_parse)
            for key, join, parts in number_rules
        ):
            continue
        if not all(
            _range_group_matches(row, key, join, parts, parse_date)
            for key, join, parts in date_rules
        ):
            continue
        if keyword and not keyword(row):
            continue
        matched.append(row)
    return matched


def _districts_in_filters(filters):
    values = [
        value for value in (filters.get("text") or {}).get("district") or [] if value
    ]
    return values


def should_split_by_district(sheet_by, filters):
    return sheet_by in CHILD_SHEET_KEYS and len(_districts_in_filters(filters)) > 1


def _group_rows(rows, sheet_by, qualify_child=False):
    from .abstract import status_priority_row_key

    grouped = []
    by_code = {}
    for row in rows:
        code, name = _row_sheet_identity(row, sheet_by, qualify_child=qualify_child)
        bucket = by_code.get(code)
        if bucket is None:
            bucket = {
                "code": code,
                "name": name,
                "rows": [],
                "sanctioned": 0,
                "completed": 0,
                "progress": 0,
            }
            by_code[code] = bucket
            grouped.append(bucket)
        item = dict(row)
        item["sheet_code"] = code
        item["sheet_name"] = name
        bucket["rows"].append(item)
        bucket["sanctioned"] += 1
        if (item.get("status") or "") in COMPLETED_STATUSES:
            bucket["completed"] += 1
        else:
            bucket["progress"] += 1
    for bucket in grouped:
        bucket["rows"].sort(key=status_priority_row_key)
    return grouped


def _sheet_count(rows, sheet_by, qualify_child=False):
    if not sheet_by:
        return 1 if rows else 0
    seen = set()
    for row in rows:
        code, _name = _row_sheet_identity(row, sheet_by, qualify_child=qualify_child)
        seen.add(code)
    return len(seen)


def _too_many_message(count, sheet_by):
    hint = (
        " Use the Filters step to narrow the data — for Block or Vidhan Sabha sheets, "
        "pick one or more districts first."
        if sheet_by in CHILD_SHEET_KEYS
        else " Pick a broader grouping, or filter the register first."
    )
    return (
        f"This grouping would create {count} Excel sheets (limit {MAX_SHEETS})." + hint
    )


def _text_facet_values(rows, key):
    counts = {}
    for row in rows:
        value = _cell(row, key)
        counts[value] = counts.get(value, 0) + 1
    values = []
    for value, count in sorted(
        counts.items(), key=lambda item: (item[0] != "", item[0].casefold())
    ):
        values.append(
            {
                "value": value,
                "label": "(Blank)" if value == "" else value,
                "count": count,
            }
        )
    return values


def _facet_conditions(rule):
    if not rule:
        return {"join": "and", "conditions": []}
    conditions, join = _rule_conditions(rule)
    return {"join": join, "conditions": conditions}


def build_interactive_setup(
    sheet_by, as_on_date=None, setup_filters=None, request=None, register_view=None
):
    sheet_by = _resolve_sheet_by(sheet_by)
    filters = _normalize_setup_filters(setup_filters)
    all_rows = _project_rows(as_on_date, request, register_view)
    rows = _apply_setup_filters(all_rows, filters)
    qualify = sheet_by in CHILD_SHEET_KEYS and len(_districts_in_filters(filters)) != 1
    sheet_count = _sheet_count(rows, sheet_by, qualify_child=qualify)
    text_specs = {key: (label, group) for key, label, group in FILTER_TEXT}
    text_filters = filters.get("text") or {}
    text_match = filters.get("text_match") or {}
    # Everything except the checklist selections narrows the facet value lists.
    base_rows = _apply_setup_filters(all_rows, {**filters, "text": {}})
    facets = []
    for key, label, group in FILTER_MATCH:
        rule = text_match.get(key) or {}
        facets.append(
            {
                "key": key,
                "label": label,
                "group": group,
                "type": "match",
                "op": rule.get("op") or "contains",
                "value": rule.get("value") or "",
                **_facet_conditions(rule),
            }
        )
    for key, label, group in FILTER_TEXT:
        other_text = {
            item: values for item, values in text_filters.items() if item != key
        }
        facet_rows = (
            _apply_setup_filters(base_rows, {"text": other_text})
            if other_text
            else base_rows
        )
        facets.append(
            {
                "key": key,
                "label": label,
                "group": group,
                "type": "text",
                "values": _text_facet_values(facet_rows, key),
                "selected": text_filters.get(key) or [],
                "match": text_match.get(key) or {"op": "contains", "value": ""},
            }
        )
    for key, label, group in FILTER_NUMBER:
        rule = (filters.get("number") or {}).get(key) or {}
        facets.append(
            {
                "key": key,
                "label": label,
                "group": group,
                "type": "number",
                "op": rule.get("op") or "gte",
                "value": rule.get("value") or "",
                "value_to": rule.get("value_to") or "",
                **_facet_conditions(rule),
            }
        )
    for key, label, group in FILTER_DATE:
        rule = (filters.get("date") or {}).get(key) or {}
        facets.append(
            {
                "key": key,
                "label": label,
                "group": group,
                "type": "date",
                "op": rule.get("op") or "gte",
                "value": rule.get("value") or "",
                "value_to": rule.get("value_to") or "",
                **_facet_conditions(rule),
            }
        )
    return {
        "sheet_by": sheet_by,
        "row_count": len(rows),
        "sheet_count": sheet_count,
        "max_sheets": MAX_SHEETS,
        "too_many": sheet_count > MAX_SHEETS,
        "message": (
            _too_many_message(sheet_count, sheet_by) if sheet_count > MAX_SHEETS else ""
        ),
        "split_by_district": should_split_by_district(sheet_by, filters),
        "facets": facets,
        "ops": FILTER_OPS,
        "text_ops": TEXT_MATCH_OPS,
        "keyword": filters.get("keyword")
        or {"value": "", "field": "", "mode": "all"},
        "text_groups": sorted({spec[1] for spec in text_specs.values()}),
    }


def build_interactive_preview(
    sheet_by,
    columns,
    as_on_date=None,
    setup_filters=None,
    request=None,
    register_view=None,
):
    sheet_by = _resolve_sheet_by(sheet_by)
    selected = _resolve_columns(columns)
    filters = _normalize_setup_filters(setup_filters)
    rows = _apply_setup_filters(
        _project_rows(as_on_date, request, register_view), filters
    )
    qualify = sheet_by in CHILD_SHEET_KEYS and len(_districts_in_filters(filters)) != 1
    grouped = _group_rows(rows, sheet_by, qualify_child=qualify)
    if len(grouped) > MAX_SHEETS:
        raise ValueError(_too_many_message(len(grouped), sheet_by))

    preview_rows = []
    sheets = []
    for bucket in grouped:
        numbered = []
        for index, row in enumerate(bucket["rows"], 1):
            item = dict(row)
            item["sl_no"] = index
            numbered.append(item)
        bucket["rows"] = numbered
        preview_rows.extend(numbered)
        sheets.append(
            {
                "code": bucket["code"],
                "name": bucket["name"],
                "sanctioned": bucket["sanctioned"],
                "completed": bucket["completed"],
                "progress": bucket["progress"],
            }
        )

    grouping = next(
        (item for item in interactive_meta()["sheet_by"] if item["key"] == sheet_by),
        {"key": sheet_by, "label": "Sheet"},
    )
    # Keep the requested column sequence (preset / column-order editor). Do not re-rank.
    preview_columns = [{"key": "sl_no", "label": "Sl. No."}, *selected]

    # aa_amount / project_name: the status-priority order needs them even when unticked.
    keep = {
        "id",
        "sheet_code",
        "sheet_name",
        "sl_no",
        "status",
        "district",
        "aa_amount",
        "project_name",
    }
    keep.update(col["key"] for col in preview_columns)
    # The per-district ZIP regroups these rows, so the value stays even when the column is unticked.
    if sheet_by:
        keep.add(sheet_by)
    trimmed = [{key: row.get(key, "") for key in keep} for row in preview_rows]
    districts = _districts_in_filters(filters)
    how = (
        f"{len(trimmed)} project{'s' if len(trimmed) != 1 else ''} match the setup filters. "
        + (
            f'Rows are split onto one Excel sheet per {grouping["label"]}. '
            if sheet_by
            else "All rows stay on a single sheet. "
        )
        + (
            "Download writes one Excel file per selected district. "
            if should_split_by_district(sheet_by, filters)
            else "Only the columns you selected are shown. "
        )
        + "Progress % uses the latest Physical / Financial Progress row on or before the as-on date. "
        + "Agreement / agency fields come from Project Agreements; NIT / LoA come from Tender Details. "
        + "Amounts are stored in rupees and shown in crore."
    )
    return {
        "code": "INTERACTIVE",
        "name": "Interactive Excel Report",
        "how": how,
        "significance": (
            "Build a custom Excel from the live register: choose the sheet split, "
            "filter the register, pick columns, then download."
        ),
        "sheet_axis": "district",
        "sheet_by": sheet_by,
        "sheet_by_label": grouping.get("label") or "",
        "columns": preview_columns,
        "sheets": sheets,
        "rows": trimmed,
        "total": len(trimmed),
        "split_by_district": should_split_by_district(sheet_by, filters),
        "districts": districts,
    }


def _district_summary_rows_by_name(rows, as_on_date=None, request=None):
    """Abstract-style project-type rollups per district for the filtered project set."""
    from collections import defaultdict

    from .abstract import (_aa_cr, _grouped_rows, _type_sort_key, bucket_key,
                           project_type_label, status_label)
    from .master_grid import master_report_qs

    project_ids = []
    seen = set()
    for row in rows or []:
        pk = row.get("id")
        if pk in (None, "") or pk in seen:
            continue
        try:
            pk = int(pk)
        except (TypeError, ValueError):
            continue
        seen.add(pk)
        project_ids.append(pk)
    if not project_ids:
        return {}

    by_district_type = defaultdict(lambda: defaultdict(list))
    qs = master_report_qs(request, as_on_date=as_on_date).filter(pk__in=project_ids)
    qs = qs.select_related("district", "facility_type", "scheme")
    for project in qs:
        district = (
            project.district.name_en
            if project.district_id and project.district
            else BLANK_SHEET
        )
        status = project.status or ""
        fact = {
            "type": project_type_label(project),
            "major_class": project.major_project_class or "",
            "bucket": bucket_key(status),
            "status_label": status_label(status),
            "aa_cr": _aa_cr(project),
        }
        by_district_type[district][fact["type"]].append(fact)

    summaries = {}
    for district, by_type in by_district_type.items():
        code = f"SUM:{district}"
        title = f"Summary of {district}"
        summaries[district] = _grouped_rows(by_type, code, title, _type_sort_key)
    return summaries


def _summary_rows_for_district(summaries, district):
    if not summaries:
        return []
    if district in summaries:
        return summaries[district]
    needle = (district or "").strip().casefold()
    for name, rows in summaries.items():
        if (name or "").strip().casefold() == needle:
            return rows
    return []


def _copy_block(source, target, top):
    """Copy ``source``'s cells, styles, merges and row heights into ``target`` from row
    ``top``. Both sheets are in one workbook. Returns the next free row after a gap."""
    from copy import copy

    shift = top - 1
    for row in source.iter_rows():
        for cell in row:
            out = target.cell(cell.row + shift, cell.column)
            if cell.value is not None:
                out.value = cell.value
            if cell.has_style:
                out._style = copy(cell._style)
    for merged in source.merged_cells.ranges:
        target.merge_cells(
            start_row=merged.min_row + shift,
            start_column=merged.min_col,
            end_row=merged.max_row + shift,
            end_column=merged.max_col,
        )
    for index, dimension in source.row_dimensions.items():
        if dimension.height:
            target.row_dimensions[index + shift].height = dimension.height
    for letter, dimension in source.column_dimensions.items():
        if dimension.width:
            target.column_dimensions[letter].width = dimension.width
    return top + source.max_row + 1


def _write_combined_summary_sheet(workbook, used_titles, summaries, as_on_date):
    """One "Summary" sheet holding each district's summary table, one below another."""
    from .abstract import (COST_COLUMNS, NAME_LABELS, _date_suffix,
                           _write_summary_sheet)

    districts = [name for name in sorted(summaries) if summaries[name]]
    if not districts:
        return False
    sheet = workbook.create_sheet(_safe_sheet_title("Summary", used_titles))
    top = 1
    for district in districts:
        # The Abstract writer always starts at row 1, so write to a scratch sheet first.
        scratch = _write_summary_sheet(
            workbook,
            set(),
            "summary-scratch",
            f"Summary of {district}{_date_suffix(as_on_date)}",
            list(COST_COLUMNS),
            NAME_LABELS["PROJECTS"],
            summaries[district],
        )
        top = _copy_block(scratch, sheet, top)
        workbook.remove(scratch)
    sheet.sheet_view.showGridLines = False
    return True


def _write_district_summary_sheet(workbook, used_titles, district, summary_rows, as_on_date):
    from .abstract import (COST_COLUMNS, NAME_LABELS, _date_suffix,
                           _write_summary_sheet)

    if not summary_rows:
        return False
    # Use the Abstract cost columns as-is (do not apply ABS column-layout hiding),
    # so interactive summary sheets cannot end up with zero columns.
    _write_summary_sheet(
        workbook,
        used_titles,
        f"{district} Summary",
        f"Summary of {district}{_date_suffix(as_on_date)}",
        list(COST_COLUMNS),
        NAME_LABELS["PROJECTS"],
        summary_rows,
    )
    return True


INTERACTIVE_TITLE = "Interactive Excel Report"


def interactive_heading(title, sheet_name, count):
    """Row-1 heading of a sheet, as in the Scheme Wise Project Report."""
    parts = [title or INTERACTIVE_TITLE]
    if sheet_name and sheet_name != "All projects":
        parts.append(sheet_name)
    return f"{' - '.join(parts)} - {count} project{'' if count == 1 else 's'}"


def _write_detail_sheet(workbook, used_titles, meta, sheet_rows, headers, title=""):
    """One sheet in the Scheme Wise Project Report format, with the chosen columns."""
    from .register_export import scheme_columns, write_scheme_sheet

    name = meta.get("name") or BLANK_SHEET
    if meta.get("code") == "all":
        # One sheet (no grouping): the saved report's name is the tab and the row-1 heading.
        tab = title or name
        heading = title or INTERACTIVE_TITLE
    else:
        # Grouped: tab and row 1 stay exactly as before.
        tab = name
        heading = interactive_heading(title, name, len(sheet_rows))
    write_scheme_sheet(
        workbook,
        used_titles,
        tab,
        heading,
        sheet_rows,
        scheme_columns(headers),
    )
    return True


def category_runs(keys):
    """Consecutive (start, end, category_id, label) runs of the given column keys."""
    from .views import column_category

    runs = []
    for index, key in enumerate(keys):
        category, label = column_category(key)
        if runs and runs[-1][2] == category:
            runs[-1][1] = index
        else:
            runs.append([index, index, category, label])
    return [tuple(run) for run in runs]


def interactive_workbook_bytes(
    preview,
    rows,
    current_sheet="",
    include_district_summary=False,
    as_on_date=None,
    request=None,
    force_district_summary="",
):
    columns = [
        col
        for col in preview.get("columns") or []
        if col.get("key") not in {"created_date", "updated_date"}
    ]
    headers = [(col["key"], col["label"]) for col in columns]
    if not headers:
        raise ValueError("Select at least one column for the sheet.")

    # Empty when the report is not saved: the single sheet then keeps its "All projects" tab.
    title = preview.get("report_title") or ""
    workbook = Workbook()
    workbook.remove(workbook.active)
    used_titles = set()
    sheets = preview.get("sheets") or []
    if current_sheet:
        sheets = [item for item in sheets if item.get("code") == current_sheet]
    by_code = {}
    for row in rows:
        by_code.setdefault(row.get("sheet_code") or "all", []).append(row)

    if not sheets:
        sheets = [
            {
                "code": "all",
                "name": "All projects",
                "sanctioned": 0,
                "completed": 0,
                "progress": 0,
            }
        ]

    sheet_by = preview.get("sheet_by") or ""
    summaries = {}
    if include_district_summary:
        summaries = _district_summary_rows_by_name(rows, as_on_date, request)

    wrote = False
    # ZIP-per-district parts: one forced district summary, then that district's detail sheets.
    if include_district_summary and force_district_summary:
        wrote = (
            _write_district_summary_sheet(
                workbook,
                used_titles,
                force_district_summary,
                _summary_rows_for_district(summaries, force_district_summary),
                as_on_date,
            )
            or wrote
        )
        for meta in sheets:
            sheet_rows = by_code.get(meta.get("code") or "all") or []
            if not sheet_rows:
                continue
            wrote = (
                _write_detail_sheet(
                    workbook, used_titles, meta, sheet_rows, headers, title
                )
                or wrote
            )
    elif include_district_summary and sheet_by == "district":
        for meta in sheets:
            sheet_rows = by_code.get(meta.get("code") or "all") or []
            if not sheet_rows:
                continue
            district = (meta.get("name") or "").strip() or BLANK_SHEET
            wrote = (
                _write_district_summary_sheet(
                    workbook,
                    used_titles,
                    district,
                    _summary_rows_for_district(summaries, district),
                    as_on_date,
                )
                or wrote
            )
            wrote = (
                _write_detail_sheet(
                    workbook, used_titles, meta, sheet_rows, headers, title
                )
                or wrote
            )
    else:
        if include_district_summary and preview.get("single_sheet"):
            # Excel Single Sheet: every district's summary together on one sheet.
            wrote = (
                _write_combined_summary_sheet(
                    workbook, used_titles, summaries, as_on_date
                )
                or wrote
            )
        elif include_district_summary:
            for district in sorted(summaries):
                wrote = (
                    _write_district_summary_sheet(
                        workbook,
                        used_titles,
                        district,
                        _summary_rows_for_district(summaries, district),
                        as_on_date,
                    )
                    or wrote
                )
        for meta in sheets:
            sheet_rows = by_code.get(meta.get("code") or "all") or []
            if not sheet_rows:
                continue
            wrote = (
                _write_detail_sheet(
                    workbook, used_titles, meta, sheet_rows, headers, title
                )
                or wrote
            )

    if not wrote:
        ws = workbook.create_sheet("No data")
        ws["A1"] = "No rows matched the current filters."
        _header_style(ws["A1"])

    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def interactive_pdf_bytes(preview, rows, current_sheet=""):
    """The Interactive sheets as a PDF in the Scheme Wise Project Report format.

    Each sheet starts on a new page with its own heading; columns are the chosen ones.
    """
    from .register_export import scheme_columns, scheme_pdf_bytes

    headers = [
        (col["key"], col["label"])
        for col in preview.get("columns") or []
        if col.get("key") not in {"created_date", "updated_date"}
    ]
    if not headers:
        raise ValueError("Select at least one column for the sheet.")
    title = preview.get("report_title") or INTERACTIVE_TITLE
    sheets = preview.get("sheets") or []
    if current_sheet:
        sheets = [item for item in sheets if item.get("code") == current_sheet]
    by_code = {}
    for row in rows:
        by_code.setdefault(row.get("sheet_code") or "all", []).append(row)
    sections = []
    for meta in sheets or [{"code": "all", "name": "All projects"}]:
        sheet_rows = by_code.get(meta.get("code") or "all") or []
        if sheet_rows:
            name = meta.get("name") or BLANK_SHEET
            sections.append(
                (name, interactive_heading(title, name, len(sheet_rows)), sheet_rows)
            )
    if not sections:
        sections = [("All projects", interactive_heading(title, "", 0), [])]
    return scheme_pdf_bytes(sections, scheme_columns(headers), title)


def interactive_pdf_response(preview, rows, as_on_date, current_sheet=""):
    label = preview.get("sheet_by_label") or "Interactive"
    filename = interactive_filename(
        as_on_date, label, title=preview.get("report_title") or ""
    ).replace(".xlsx", ".pdf")
    response = HttpResponse(
        interactive_pdf_bytes(preview, rows, current_sheet),
        content_type="application/pdf",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def interactive_xlsx_response(
    preview,
    rows,
    filename,
    current_sheet="",
    include_district_summary=False,
    as_on_date=None,
    request=None,
    force_district_summary="",
):
    payload = interactive_workbook_bytes(
        preview,
        rows,
        current_sheet=current_sheet,
        include_district_summary=include_district_summary,
        as_on_date=as_on_date,
        request=request,
        force_district_summary=force_district_summary,
    )
    response = HttpResponse(
        payload,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def interactive_zip_response(files, filename):
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        for name, payload in files:
            archive.writestr(name, payload)
    response = HttpResponse(buffer.getvalue(), content_type="application/zip")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def interactive_export_response(
    preview,
    rows,
    as_on_date,
    current_sheet="",
    include_district_summary=False,
    request=None,
):
    sheet_by = preview.get("sheet_by") or ""
    label = preview.get("sheet_by_label") or "Interactive"
    report_title = preview.get("report_title") or ""
    districts = sorted(
        {
            (row.get("district") or "").strip()
            for row in rows
            if (row.get("district") or "").strip()
        }
    )
    split = bool(preview.get("split_by_district")) and not current_sheet
    if split and len(districts) > 1:
        files = []
        for district in districts:
            subset = [
                row for row in rows if (row.get("district") or "").strip() == district
            ]
            if not subset:
                continue
            grouped = _group_rows(subset, sheet_by, qualify_child=False)
            numbered = []
            sheets = []
            for bucket in grouped:
                for index, row in enumerate(bucket["rows"], 1):
                    item = dict(row)
                    item["sl_no"] = index
                    numbered.append(item)
                sheets.append(
                    {
                        "code": bucket["code"],
                        "name": bucket["name"],
                        "sanctioned": bucket["sanctioned"],
                        "completed": bucket["completed"],
                        "progress": bucket["progress"],
                    }
                )
            part = {
                **preview,
                "sheets": sheets,
                "rows": numbered,
                "total": len(numbered),
            }
            files.append(
                (
                    interactive_filename(as_on_date, label, district, report_title),
                    interactive_workbook_bytes(
                        part,
                        numbered,
                        include_district_summary=include_district_summary,
                        as_on_date=as_on_date,
                        request=request,
                        force_district_summary=district if include_district_summary else "",
                    ),
                )
            )
        if len(files) == 1:
            name, payload = files[0]
            response = HttpResponse(
                payload,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            response["Content-Disposition"] = f'attachment; filename="{name}"'
            return response
        zip_name = excel_filename(
            f"{report_title or f'Interactive-{label}'}-by-district", as_on_date
        ).replace(".xlsx", ".zip")
        return interactive_zip_response(files, zip_name)
    district = (
        districts[0] if sheet_by in CHILD_SHEET_KEYS and len(districts) == 1 else ""
    )
    filename = interactive_filename(as_on_date, label, district, report_title)
    return interactive_xlsx_response(
        preview,
        rows,
        filename,
        current_sheet=current_sheet,
        include_district_summary=include_district_summary,
        as_on_date=as_on_date,
        request=request,
        force_district_summary=district if include_district_summary and district else "",
    )


def interactive_filename(as_on_date, sheet_by_label="", district="", title=""):
    parts = [title] if title else ["Interactive", sheet_by_label or "Custom"]
    if district:
        parts.append(district)
    return excel_filename("-".join(parts), as_on_date)


def _sheet_by_label(key):
    return next(
        (label for item_key, label in SHEET_BY_OPTIONS if item_key == key),
        "One sheet (no grouping)",
    )


def _filter_count(filters):
    data = filters if isinstance(filters, dict) else {}
    keyword = data.get("keyword")
    has_keyword = bool(
        (keyword.get("value") if isinstance(keyword, dict) else keyword) or ""
    )
    return (
        len(data.get("text") or {})
        + len(data.get("number") or {})
        + len(data.get("date") or {})
        + len(data.get("text_match") or {})
        + (1 if has_keyword else 0)
    )


def _facet_label(key):
    for catalog in (FILTER_TEXT, FILTER_MATCH, FILTER_NUMBER, FILTER_DATE):
        for item_key, label, _group in catalog:
            if item_key == key:
                return label
    return _column_lookup().get(key) or key


def _op_label(op):
    return next(
        (label for key, label in FILTER_OPS + TEXT_MATCH_OPS if key == op), op or ""
    )


def _condition_summary(rule):
    op = str(rule.get("op") or "").strip()
    value = str(rule.get("value") or "").strip()
    if op in VALUELESS_OPS:
        return _op_label(op)
    if op in TWO_VALUE_OPS:
        value_to = str(rule.get("value_to") or "").strip()
        if value and value_to:
            return f"{_op_label(op)} {value} and {value_to}"
        if op == "between":
            return f"≥ {value}" if value else f"≤ {value_to}"
        return f"< {value}" if value else f"> {value_to}"
    if op in {item[0] for item in TEXT_MATCH_OPS}:
        return f'{_op_label(op)} "{value}"'
    return f"{_op_label(op)} {value}".strip()


def _rule_summary(rule):
    conditions, join = _rule_conditions(rule)
    return f" {join.upper()} ".join(_condition_summary(item) for item in conditions)


def _preset_column_items(columns):
    lookup = _column_lookup()
    return [{"key": key, "label": lookup.get(key) or key} for key in columns]


def _preset_filter_items(filters):
    data = filters if isinstance(filters, dict) else {}
    items = []
    for key, values in (data.get("text") or {}).items():
        picked = list(values or [])
        labels = ["(Blank)" if not value else value for value in picked]
        items.append(
            {
                "key": key,
                "label": _facet_label(key),
                "type": "text",
                "values": picked,
                "summary": ", ".join(labels) if labels else "None",
            }
        )
    for kind in ("text_match", "number", "date"):
        for key, rule in (data.get(kind) or {}).items():
            if not isinstance(rule, dict):
                continue
            op = str(rule.get("op") or "").strip()
            items.append(
                {
                    "key": key,
                    "label": _facet_label(key),
                    "type": "match" if kind == "text_match" else kind,
                    "op": op,
                    "op_label": _op_label(op),
                    "value": str(rule.get("value") or "").strip(),
                    "value_to": str(rule.get("value_to") or "").strip(),
                    "summary": _rule_summary(rule),
                }
            )
    keyword = data.get("keyword")
    if isinstance(keyword, dict) and keyword.get("value"):
        field = keyword.get("field") or ""
        scope = _column_lookup().get(field) or field if field else "all columns"
        mode = "any word" if keyword.get("mode") == "any" else "all words"
        items.append(
            {
                "key": "keyword",
                "label": "Keyword search",
                "type": "keyword",
                "value": keyword["value"],
                "summary": f'"{keyword["value"]}" in {scope} ({mode})',
            }
        )
    return items


def preset_config_from_payload(payload):
    data = payload if isinstance(payload, dict) else {}
    title = str(data.get("title") or "").strip()
    if not title:
        raise ValueError("Give this saved report a title.")
    if len(title) > 160:
        raise ValueError("Title must be 160 characters or fewer.")
    description = str(data.get("description") or "").strip()
    if len(description) > 2000:
        raise ValueError("Description must be 2000 characters or fewer.")
    sheet_by = _resolve_sheet_by(data.get("sheet_by"))
    columns = [col["key"] for col in _resolve_columns(data.get("columns") or [])]
    filters = _normalize_setup_filters(data.get("setup_filters"))
    return {
        "title": title,
        "description": description,
        "sheet_by": sheet_by,
        "columns": columns,
        "setup_filters": filters,
    }


def serialize_preset(row):
    actor = ""
    if getattr(row, "created_by_id", None) and row.created_by:
        actor = row.created_by.get_full_name() or row.created_by.username
    filters = row.setup_filters if isinstance(row.setup_filters, dict) else {}
    columns = row.columns if isinstance(row.columns, list) else []
    return {
        "id": row.id,
        "title": row.title,
        "description": row.description or "",
        "sheet_by": row.sheet_by or "",
        "sheet_by_label": _sheet_by_label(row.sheet_by or ""),
        "columns": columns,
        "column_count": len(columns),
        "setup_filters": {
            "text": filters.get("text") or {},
            "number": filters.get("number") or {},
            "date": filters.get("date") or {},
            "text_match": filters.get("text_match") or {},
            "keyword": filters.get("keyword") or None,
        },
        "filter_count": _filter_count(filters),
        "column_items": _preset_column_items(columns),
        "filter_items": _preset_filter_items(filters),
        "created_by": actor,
        "created_date": row.created_date,
        "updated_date": row.updated_date,
    }
