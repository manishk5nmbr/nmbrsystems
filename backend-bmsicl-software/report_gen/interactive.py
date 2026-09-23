from __future__ import annotations

import re
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from .generators import (CENTER_WRAP, COMPLETED_STATUSES, TITLE_FILL,
                         _data_style, _header_style, excel_filename)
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
    ("facility_type", "Facility type"),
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
NUMBER_OPS = [
    ("eq", "="),
    ("neq", "≠"),
    ("gt", ">"),
    ("gte", "≥"),
    ("lt", "<"),
    ("lte", "≤"),
]


def raw_interactive_columns():
    from .column_layouts import master_register_pairs

    seen = set()
    columns = []
    for key, label in master_register_pairs():
        if key in SKIP_DATA_KEYS or key in seen:
            continue
        seen.add(key)
        columns.append({"key": key, "label": label})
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
                "label": "Status priority (ongoing → issues → tender → completed → others)",
            },
            *[{"key": col["key"], "label": col["label"]} for col in columns],
        ],
        "filter_ops": {"number": NUMBER_OPS, "date": NUMBER_OPS},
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


def _project_rows(as_on_date=None, request=None):
    from .master_grid import _serialize_master, master_report_qs

    rows = []
    for sl_no, row in enumerate(master_report_qs(request, as_on_date=as_on_date), 1):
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
        if key not in allowed_number or not isinstance(rule, dict):
            continue
        op = str(rule.get("op") or "").strip()
        value = str(rule.get("value") or "").strip()
        if op in {item[0] for item in NUMBER_OPS} and value:
            number[key] = {"op": op, "value": value}
    dates = {}
    allowed_dates = {key for key, _label, _group in FILTER_DATE}
    for key, rule in (data.get("date") or {}).items():
        if key not in allowed_dates or not isinstance(rule, dict):
            continue
        op = str(rule.get("op") or "").strip()
        value = str(rule.get("value") or "").strip()
        if op in {item[0] for item in NUMBER_OPS} and value:
            dates[key] = {"op": op, "value": value}
    return {"text": text, "number": number, "date": dates}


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
    if not text and not numbers and not dates:
        return rows
    text_sets = {key: set(values) for key, values in text.items()}
    number_rules = []
    for key, rule in numbers.items():
        amount, _raw = parse_number(rule["value"])
        if amount is None:
            continue
        number_rules.append((key, rule["op"], amount))
    date_rules = []
    for key, rule in dates.items():
        parsed = parse_date(rule["value"])
        if parsed is None:
            continue
        date_rules.append((key, rule["op"], parsed))
    matched = []
    for row in rows:
        keep = True
        for key, allowed in text_sets.items():
            if _cell(row, key) not in allowed:
                keep = False
                break
        if not keep:
            continue
        for key, op, target in number_rules:
            amount, _raw = parse_number(_cell(row, key))
            if amount is None or not _compare(op, amount, target):
                keep = False
                break
        if not keep:
            continue
        for key, op, target in date_rules:
            parsed = parse_date(_cell(row, key))
            if parsed is None or not _compare(op, parsed, target):
                keep = False
                break
        if keep:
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
    from .abstract import status_display_rank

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
        bucket["rows"].sort(
            key=lambda row: (
                status_display_rank(row.get("status") or ""),
                str(row.get("district") or "").lower(),
                str(row.get("project_name") or "").lower(),
                row.get("id") or 0,
            )
        )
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


def build_interactive_setup(sheet_by, as_on_date=None, setup_filters=None, request=None):
    sheet_by = _resolve_sheet_by(sheet_by)
    filters = _normalize_setup_filters(setup_filters)
    all_rows = _project_rows(as_on_date, request)
    rows = _apply_setup_filters(all_rows, filters)
    qualify = sheet_by in CHILD_SHEET_KEYS and len(_districts_in_filters(filters)) != 1
    sheet_count = _sheet_count(rows, sheet_by, qualify_child=qualify)
    text_specs = {key: (label, group) for key, label, group in FILTER_TEXT}
    text_filters = filters.get("text") or {}
    base_rows = _apply_setup_filters(
        all_rows,
        {
            "text": {},
            "number": filters.get("number") or {},
            "date": filters.get("date") or {},
        },
    )
    facets = []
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
        "ops": NUMBER_OPS,
        "text_groups": sorted({spec[1] for spec in text_specs.values()}),
    }


def build_interactive_preview(sheet_by, columns, as_on_date=None, setup_filters=None, request=None):
    sheet_by = _resolve_sheet_by(sheet_by)
    selected = _resolve_columns(columns)
    filters = _normalize_setup_filters(setup_filters)
    rows = _apply_setup_filters(_project_rows(as_on_date, request), filters)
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
    lookup = _column_lookup()
    selected_keys = {col["key"] for col in selected}
    if sheet_by and sheet_by not in selected_keys:
        selected.append(
            {
                "key": sheet_by,
                "label": lookup.get(sheet_by) or grouping.get("label") or sheet_by,
            }
        )
        selected_keys.add(sheet_by)
    if sheet_by in CHILD_SHEET_KEYS and "district" not in selected_keys:
        selected.append(
            {"key": "district", "label": lookup.get("district") or "District Name"}
        )
    # Keep the requested column sequence (preset / column-order editor). Do not re-rank.
    preview_columns = [{"key": "sl_no", "label": "Sl. No."}, *selected]

    keep = {"id", "sheet_code", "sheet_name", "sl_no", "status", "district"}
    keep.update(col["key"] for col in preview_columns)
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
        "name": "Interactive Report",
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


def interactive_workbook_bytes(preview, rows, current_sheet=""):
    columns = [
        col
        for col in preview.get("columns") or []
        if col.get("key") not in {"created_date", "updated_date"}
    ]
    headers = [(col["key"], col["label"]) for col in columns]
    if not headers:
        raise ValueError("Select at least one column for the sheet.")

    workbook = Workbook()
    workbook.remove(workbook.active)
    used_titles = set()
    last_col = get_column_letter(len(headers))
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

    wrote = False
    for meta in sheets:
        sheet_rows = by_code.get(meta.get("code") or "all") or []
        if not sheet_rows:
            continue
        title = _safe_sheet_title(meta.get("name") or BLANK_SHEET, used_titles)
        ws = workbook.create_sheet(title)
        wrote = True
        ws.merge_cells(f"A1:{last_col}1")
        heading = ws["A1"]
        heading.value = meta.get("name") or title
        heading.font = Font(bold=True, size=12, color="1F4E79")
        heading.fill = TITLE_FILL
        heading.alignment = CENTER_WRAP
        for col in range(1, len(headers) + 1):
            cell = ws.cell(1, col)
            cell.fill = TITLE_FILL
            cell.alignment = CENTER_WRAP
        ws.row_dimensions[1].height = 24
        for col, (_key, label) in enumerate(headers, 1):
            cell = ws.cell(2, col, label)
            _header_style(cell)
            ws.column_dimensions[get_column_letter(col)].width = 18
        ws.row_dimensions[2].height = 30
        for index, row in enumerate(sheet_rows, 1):
            excel_row = 2 + index
            for col, (key, _label) in enumerate(headers, 1):
                value = row.get(key, "")
                if key == "sl_no":
                    value = index
                if value is None:
                    value = ""
                cell = ws.cell(excel_row, col, value)
                _data_style(cell)
            ws.row_dimensions[excel_row].height = 22
        ws.freeze_panes = "A3"
        ws.auto_filter.ref = f"A2:{last_col}{max(2, 2 + len(sheet_rows))}"
        ws.sheet_view.showGridLines = False

    if not wrote:
        ws = workbook.create_sheet("No data")
        ws["A1"] = "No rows matched the current filters."
        _header_style(ws["A1"])

    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def interactive_xlsx_response(preview, rows, filename, current_sheet=""):
    payload = interactive_workbook_bytes(preview, rows, current_sheet=current_sheet)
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


def interactive_export_response(preview, rows, as_on_date, current_sheet=""):
    sheet_by = preview.get("sheet_by") or ""
    label = preview.get("sheet_by_label") or "Interactive"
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
                    interactive_filename(as_on_date, label, district),
                    interactive_workbook_bytes(part, numbered),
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
            f"Interactive-{label}-by-district", as_on_date
        ).replace(".xlsx", ".zip")
        return interactive_zip_response(files, zip_name)
    district = (
        districts[0] if sheet_by in CHILD_SHEET_KEYS and len(districts) == 1 else ""
    )
    filename = interactive_filename(as_on_date, label, district)
    return interactive_xlsx_response(
        preview, rows, filename, current_sheet=current_sheet
    )


def interactive_filename(as_on_date, sheet_by_label="", district=""):
    parts = ["Interactive", sheet_by_label or "Custom"]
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
    return (
        len(data.get("text") or {})
        + len(data.get("number") or {})
        + len(data.get("date") or {})
    )


def _facet_label(key):
    for catalog in (FILTER_TEXT, FILTER_NUMBER, FILTER_DATE):
        for item_key, label, _group in catalog:
            if item_key == key:
                return label
    return _column_lookup().get(key) or key


def _op_label(op):
    return next((label for key, label in NUMBER_OPS if key == op), op or "")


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
    for kind in ("number", "date"):
        for key, rule in (data.get(kind) or {}).items():
            if not isinstance(rule, dict):
                continue
            op = str(rule.get("op") or "").strip()
            value = str(rule.get("value") or "").strip()
            items.append(
                {
                    "key": key,
                    "label": _facet_label(key),
                    "type": kind,
                    "op": op,
                    "op_label": _op_label(op),
                    "value": value,
                    "summary": f"{_op_label(op)} {value}".strip(),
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
        },
        "filter_count": _filter_count(filters),
        "column_items": _preset_column_items(columns),
        "filter_items": _preset_filter_items(filters),
        "created_by": actor,
        "created_date": row.created_date,
        "updated_date": row.updated_date,
    }
