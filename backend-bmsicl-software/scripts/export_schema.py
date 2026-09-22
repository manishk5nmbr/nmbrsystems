"""Export the live report_gen schema to Excel and an ER diagram.

Reads the Django model registry, so the output can never drift from the code.
Run from backend-bmsicl-software/ with the venv active:

    python scripts/export_schema.py

Writes into <repo>/docs/:
    report_gen-schema.xlsx
    report_gen-er-diagram.png
    report_gen-er-diagram.svg
    report_gen-er-diagram.mmd
"""

from __future__ import annotations

import math
import os
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
DOCS = REPO_ROOT / "docs"
sys.path.insert(0, str(BACKEND_ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "BMSICL.settings")

import django  # noqa: E402

django.setup()

from django.apps import apps  # noqa: E402
from django.db import connection  # noqa: E402
from openpyxl import Workbook  # noqa: E402
from openpyxl.styles import (Alignment, Border, Font,  # noqa: E402
                             PatternFill, Side)
from openpyxl.utils import get_column_letter  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

APP_LABEL = "report_gen"

# --------------------------------------------------------------------------
# Curated metadata: grouping, purpose and who writes each table.
# Field-level facts are introspected; these are the judgements a reader needs.
# --------------------------------------------------------------------------

GROUPS = {
    "masters": "1 Masters",
    "core": "2 Core register",
    "progress": "3 Progress",
    "finance": "4 Finance",
    "ingest": "5 Ingest & audit",
}

TABLE_META = {
    "rg_districts": (
        "masters",
        "The 38 Bihar districts. Seeded, then kept in sync with the official list.",
        "seed_reference_data, get_or_create_district, names_* views",
    ),
    "rg_constituencies": (
        "masters",
        "Vidhan Sabha (assembly) segments, scoped to a district.",
        "get_or_create_constituency, names_* views",
    ),
    "rg_blocks": (
        "masters",
        "Administrative blocks, scoped to a district.",
        "get_or_create_block, names_* views",
    ),
    "rg_schemes": (
        "masters",
        "Funding sources (NHM, XV-FC, PM-ABHIM...). report_code binds a scheme to an R2-R5 extract.",
        "seed_reference_data, get_or_create_scheme, names_* views",
    ),
    "rg_facility_types": (
        "masters",
        "Health-facility classes. major_project_class decides which R1 sheet a project lands on.",
        "seed_reference_data, classify_facility, names_* views",
    ),
    "rg_agencies": (
        "masters",
        "Canonical contractor names. Renaming here rewrites every contract at once. company_type links to rg_agency_types.",
        "resolve_agency, names_* views",
    ),
    "rg_agency_types": (
        "masters",
        "Agency company types used on the agency master form. Super Users manage the list in Software configuration.",
        "seed_agency_types, agency_types views",
    ),
    "rg_projects": (
        "core",
        "THE register. One row per construction project. Every parsed value is paired with a *_raw "
        "column holding the original spreadsheet text.",
        "apply_project_field, _apply_rows, merge_column, project_create/delete",
    ),
    "rg_contracts": (
        "core",
        "Links a project to the agency executing it, with agreement and revised amounts.",
        "apply_project_field (_active_contract), _apply_rows, merge_column",
    ),
    "rg_progress_snapshots": (
        "progress",
        "Imported physical/financial progress as of a date. One row per (project, as_on_date).",
        "_apply_rows, apply_project_field (_active_snapshot)",
    ),
    "rg_project_progressions": (
        "progress",
        "Manually entered progress reports. Takes priority over snapshots when both exist for a date.",
        "progression_* views, _apply_rows, apply_project_field",
    ),
    "rg_progression_photos": (
        "progress",
        "Site photos attached to a progression. Capped at PROGRESSION_PHOTO_LIMIT = 6.",
        "progression_photo_* views",
    ),
    "rg_progression_files": (
        "progress",
        "Documents attached to a progression. Capped at PROGRESSION_FILE_LIMIT = 6.",
        "progression_file_* views",
    ),
    "rg_financial_reports": (
        "finance",
        "Bills submitted. Attaches to a project OR to a free-text project_group_name, enforced by a "
        "CheckConstraint.",
        "financial_report_* views, _apply_rows",
    ),
    "rg_financial_forecasts": (
        "finance",
        "Fund required per month, plus expenditure to date. One row per (project, fund_required_month).",
        "financial_forecast_* views, _apply_rows",
    ),
    "rg_import_batches": (
        "ingest",
        "One uploaded workbook. Stores the sha256, the confirmed column_map, and the whole parsed "
        "workbook as JSON so apply can be chunked and resumed.",
        "create_import_batch, remap_import_batch, apply_import_batch_chunk",
    ),
    "rg_import_issues": (
        "ingest",
        "Per-row parse problems for a batch, at BLOCKER / WARN / INFO severity.",
        "create_import_batch, remap_import_batch",
    ),
    "rg_activity_events": (
        "ingest",
        "Append-only audit log of every cell edit, import and undo. parent_event self-FK links an "
        "undo back to the event it reversed.",
        "record_activity (called from every write path)",
    ),
    "rg_report_runs": (
        "ingest",
        "One generated Excel report: code, as-on date and the stored output file.",
        "_save_run via generate_report / generate_abstract",
    ),
    "rg_interactive_presets": (
        "ingest",
        "A saved Interactive-report definition: group-by, chosen columns and filters, all as JSON.",
        "interactive_preset_* views",
    ),
}

DATE_IN_UI = (
    "date picker (the column is in " "reports-projects.component.ts DATE_FIELD_KEYS)"
)
NO_DATE_QUERY = (
    "The UI offers a date picker and the importer runs parse_date on it, but the parsed value is "
    "thrown away — only the original text is stored. Postgres cannot range-filter, sort "
    "chronologically or index this as a date, so no 'approvals older than N days' query is possible "
    "without a schema change."
)

UI_PRESENTATION = {
    "nit_publish_date_raw": DATE_IN_UI,
    "tec_completed_raw": DATE_IN_UI,
    "financial_complete_raw": DATE_IN_UI,
    "loa_issued_raw": DATE_IN_UI,
    "agreement_date_raw": DATE_IN_UI,
    "work_order_date_raw": DATE_IN_UI,
    "duration_tentative_raw": "free text",
    "duration_actual_raw": "free text",
}

CONSEQUENCE = {
    "nit_publish_date_raw": NO_DATE_QUERY,
    "tec_completed_raw": NO_DATE_QUERY,
    "financial_complete_raw": NO_DATE_QUERY,
    "loa_issued_raw": NO_DATE_QUERY,
    "agreement_date_raw": NO_DATE_QUERY,
    "work_order_date_raw": NO_DATE_QUERY,
    "duration_tentative_raw": "Durations arrive as '18 months', '540 days' and similar, so text is a "
    "reasonable choice — but it also means duration cannot be aggregated or compared.",
    "duration_actual_raw": "Same as duration_tentative_raw: no numeric duration is derivable in SQL.",
}

RELATION_MEANING = {
    (
        "rg_constituencies",
        "district",
    ): "A Vidhan Sabha belongs to exactly one district.",
    ("rg_blocks", "district"): "A block belongs to exactly one district.",
    (
        "rg_projects",
        "district",
    ): "Where the project is. The only geo field the importer requires.",
    (
        "rg_projects",
        "constituency",
    ): "Optional; resolved from the sheet, created if unseen.",
    (
        "rg_projects",
        "block",
    ): "Optional; part of the natural key used to match re-imports.",
    ("rg_projects", "scheme"): "Source of fund. Drives the R2-R5 scheme extracts.",
    ("rg_projects", "facility_type"): "Facility class. Drives the R1 sheet split.",
    (
        "rg_contracts",
        "project",
    ): "A project may have several contracts; is_active marks the live one.",
    (
        "rg_contracts",
        "agency",
    ): "The contractor. SET_NULL so deleting an agency never drops a contract.",
    (
        "rg_progress_snapshots",
        "project",
    ): "Imported progress history, one row per as-on date.",
    (
        "rg_project_progressions",
        "project",
    ): "Hand-entered progress history, one row per report date.",
    (
        "rg_project_progressions",
        "created_by",
    ): "Who filed the report; shown in the activity log.",
    (
        "rg_progression_photos",
        "progression",
    ): "CASCADE: photos die with their progression.",
    (
        "rg_progression_files",
        "progression",
    ): "CASCADE: files die with their progression.",
    (
        "rg_financial_reports",
        "project",
    ): "Nullable, because a bill can belong to a project group instead.",
    ("rg_financial_forecasts", "project"): "Forecasts are always project-scoped.",
    ("rg_import_issues", "batch"): "CASCADE: issues die with their batch.",
    (
        "rg_activity_events",
        "parent_event",
    ): "Self-reference: an undo points at the event it reversed.",
}

# --------------------------------------------------------------------------
# Introspection
# --------------------------------------------------------------------------


def db_type(field) -> str:
    try:
        return field.db_type(connection) or field.get_internal_type()
    except Exception:
        return field.get_internal_type()


def precision(field) -> str:
    bits = []
    if getattr(field, "max_length", None):
        bits.append(f"max_length={field.max_length}")
    if getattr(field, "max_digits", None):
        bits.append(f"max_digits={field.max_digits}")
    if (
        getattr(field, "decimal_places", None) is not None
        and field.get_internal_type() == "DecimalField"
    ):
        bits.append(f"decimal_places={field.decimal_places}")
    if getattr(field, "upload_to", None):
        bits.append(
            f"upload_to={getattr(field.upload_to, '__name__', field.upload_to)}"
        )
    return ", ".join(bits)


def default_of(field) -> str:
    from django.db.models import NOT_PROVIDED

    if field.default is NOT_PROVIDED:
        return ""
    if callable(field.default):
        return f"{field.default.__name__}()"
    if field.default == "":
        return "'' (empty string)"
    return repr(field.default)


TYPED_SUFFIXES = ("_rupees", "_date")


def raw_pairing(name: str, siblings: set[str]) -> str:
    """Describe how a column relates to the *_raw / typed-value convention.

    A raw column keeps the original spreadsheet text. Its typed sibling is
    either the same base name, base + '_rupees' for money, or base + '_date'
    for dates. Several raw columns have no typed sibling at all — those values
    are only ever stored as text.
    """
    if name.endswith("_raw"):
        base = name[: -len("_raw")]
        for candidate in (base, *(f"{base}{s}" for s in TYPED_SUFFIXES)):
            if candidate in siblings:
                return f"raw text for {candidate}"
        return "RAW ONLY - never parsed to a typed column"
    if f"{name}_raw" in siblings:
        return f"typed value; raw text in {name}_raw"
    for suffix in TYPED_SUFFIXES:
        if name.endswith(suffix):
            twin = f"{name[: -len(suffix)]}_raw"
            if twin in siblings:
                return f"typed value; raw text in {twin}"
    return ""


def choices_of(field) -> str:
    if not getattr(field, "choices", None):
        return ""
    return " | ".join(str(value) for value, _label in field.choices)


def collect():
    models = list(apps.get_app_config(APP_LABEL).get_models())
    models.sort(
        key=lambda m: (GROUPS[TABLE_META[m._meta.db_table][0]], m._meta.db_table)
    )

    tables, columns, relations, constraints, enums = [], [], [], [], []
    seen_enums = set()

    for model in models:
        meta = model._meta
        table = meta.db_table
        group_key, purpose, writers = TABLE_META[table]
        group = GROUPS[group_key]

        local = list(meta.local_fields) + list(meta.local_many_to_many)
        fk_count = 0

        for field in local:
            rel = field.related_model
            fk_target = ""
            on_delete = ""
            related_name = ""
            if rel is not None:
                fk_count += 1
                fk_target = f"{rel._meta.db_table}.{rel._meta.pk.column}"
                remote = getattr(field, "remote_field", None)
                if remote is not None and getattr(remote, "on_delete", None):
                    on_delete = remote.on_delete.__name__
                    related_name = remote.get_accessor_name() or ""
                relations.append(
                    {
                        "from_table": table,
                        "from_column": field.column,
                        "cardinality": "N : 1",
                        "to_table": rel._meta.db_table,
                        "to_column": rel._meta.pk.column,
                        "on_delete": on_delete,
                        "related_name": related_name,
                        "nullable": "yes" if field.null else "no",
                        "meaning": RELATION_MEANING.get((table, field.name), ""),
                    }
                )

            raw_twin = raw_pairing(field.name, {f.name for f in local})

            columns.append(
                {
                    "group": group,
                    "table": table,
                    "model": model.__name__,
                    "column": field.column,
                    "attname": field.name,
                    "django_field": type(field).__name__,
                    "db_type": db_type(field),
                    "null": "yes" if field.null else "no",
                    "blank": "yes" if field.blank else "no",
                    "default": default_of(field),
                    "precision": precision(field),
                    "unique": "yes" if field.unique else "",
                    "indexed": "yes" if field.db_index else "",
                    "pk": "PK" if field.primary_key else "",
                    "fk_target": fk_target,
                    "on_delete": on_delete,
                    "related_name": related_name,
                    "raw_twin": raw_twin,
                    "choices": choices_of(field),
                }
            )

            if getattr(field, "choices", None):
                owner = f"{table}.{field.column}"
                for value, label in field.choices:
                    key = (owner, str(value))
                    if key in seen_enums:
                        continue
                    seen_enums.add(key)
                    enums.append(
                        {
                            "owner": owner,
                            "field": field.name,
                            "value": str(value),
                            "label": str(label),
                        }
                    )

        n_constraints = 0
        for ut in meta.unique_together:
            n_constraints += 1
            constraints.append(
                {
                    "table": table,
                    "kind": "unique_together",
                    "name": "",
                    "definition": ", ".join(ut),
                }
            )
        for con in meta.constraints:
            n_constraints += 1
            kind = type(con).__name__
            if kind == "UniqueConstraint":
                definition = ", ".join(con.fields or [])
            elif kind == "CheckConstraint":
                definition = str(
                    getattr(con, "condition", None) or getattr(con, "check", "")
                )
            else:
                definition = str(con)
            constraints.append(
                {
                    "table": table,
                    "kind": kind,
                    "name": con.name,
                    "definition": definition,
                }
            )
        for idx in meta.indexes:
            constraints.append(
                {
                    "table": table,
                    "kind": "Index",
                    "name": idx.name,
                    "definition": ", ".join(idx.fields),
                }
            )

        tables.append(
            {
                "group": group,
                "table": table,
                "model": model.__name__,
                "purpose": purpose,
                "columns": len(local),
                "fks": fk_count,
                "constraints": n_constraints,
                "indexes": len(meta.indexes),
                "ordering": ", ".join(meta.ordering) if meta.ordering else "",
                "writers": writers,
            }
        )

    return tables, columns, relations, constraints, enums


# --------------------------------------------------------------------------
# Excel
# --------------------------------------------------------------------------

INK = "1F2937"
HEAD_FILL = PatternFill("solid", fgColor="1F3A5F")
GROUP_FILL = PatternFill("solid", fgColor="EEF2F8")
THIN = Side(style="thin", color="C9D2DF")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def write_sheet(wb, title, headers, rows, widths, wrap_cols=(), freeze="A2"):
    ws = wb.create_sheet(title)
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF", size=10)
        cell.fill = HEAD_FILL
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        cell.border = BOX
    ws.row_dimensions[1].height = 30

    for row in rows:
        ws.append(row)

    for i, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = width

    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, max_col=len(headers)):
        for cell in row:
            cell.border = BOX
            cell.font = Font(size=10, color=INK)
            cell.alignment = Alignment(
                vertical="top",
                wrap_text=cell.column_letter in wrap_cols,
            )

    ws.freeze_panes = freeze
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{ws.max_row}"
    return ws


def build_workbook(tables, columns, relations, constraints, enums, dest: Path):
    wb = Workbook()
    wb.remove(wb.active)

    # --- Read me ---------------------------------------------------------
    ws = wb.create_sheet("Read me")
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 118
    lines = [
        ("BMSICL report_gen schema", ""),
        ("", ""),
        (
            "Generated from",
            "the live Django model registry (apps.get_app_config('report_gen'))",
        ),
        (
            "Regenerate with",
            "cd backend-bmsicl-software && python scripts/export_schema.py",
        ),
        ("Django app", "report_gen — every product table lives here"),
        ("Table prefix", "rg_"),
        ("Tables", str(len(tables))),
        ("Columns", str(len(columns))),
        ("Foreign keys", str(len(relations))),
        ("Constraints & indexes", str(len(constraints))),
        ("", ""),
        ("Sheets", ""),
        (
            "  Tables",
            "One row per table: group, purpose, column and FK counts, and which functions write it.",
        ),
        (
            "  Columns",
            "Every column with its Django field, DB type, nullability, default and FK target.",
        ),
        (
            "  Relationships",
            "Every foreign key as an edge, with on_delete and what the link means.",
        ),
        (
            "  Constraints",
            "unique_together, UniqueConstraint, CheckConstraint and Index definitions.",
        ),
        ("  Enums", "Every choices list, expanded to value and label."),
        (
            "  Text-only fields",
            "The eight _raw columns that have NO typed sibling. Six of them are shown as dates in the "
            "UI but stored as varchar, so they cannot be range-filtered or sorted chronologically.",
        ),
        ("", ""),
        ("Conventions", ""),
        (
            "  BaseModel",
            "Every table inherits created_date (auto_now_add) and updated_date (auto_now).",
        ),
        (
            "  *_raw columns",
            "A _raw column holds the original spreadsheet text. Its typed sibling is the same base name, "
            "or base + '_rupees' for money, or base + '_date' for dates — see the Raw pairing column. "
            "Eight raw columns have no typed sibling at all.",
        ),
        (
            "  Amounts",
            "Money is Decimal in rupees (aa_amount_rupees and friends); the spreadsheets speak crore, "
            "and services.CR_TO_RUPEES = 10,000,000 converts on import.",
        ),
        (
            "  Percentages",
            "physical_pct / financial_pct are 0-100. A value <= 1 in the source is rescaled and the row "
            "is tagged pct_scale_inferred = RESCALED_FROM_FRACTION.",
        ),
        ("", ""),
        ("Caveat", ""),
        (
            "  Stale docs",
            "docs/SCHEMA_REQUIREMENTS.md and CLAUDE.md describe the deleted core_app GPMS models, not "
            "these tables. This workbook is the accurate picture.",
        ),
    ]
    for label, value in lines:
        ws.append([label, value])
    ws["A1"].font = Font(bold=True, size=16, color=INK)
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, max_col=2):
        row[0].font = Font(bold=True, size=10, color=INK)
        row[0].alignment = Alignment(vertical="top")
        row[1].font = Font(size=10, color=INK)
        row[1].alignment = Alignment(vertical="top", wrap_text=True)

    # --- Tables ----------------------------------------------------------
    write_sheet(
        wb,
        "Tables",
        [
            "#",
            "Group",
            "Table",
            "Model",
            "Purpose",
            "Cols",
            "FKs",
            "Constraints",
            "Indexes",
            "Default ordering",
            "Written by",
        ],
        [
            [
                i,
                t["group"],
                t["table"],
                t["model"],
                t["purpose"],
                t["columns"],
                t["fks"],
                t["constraints"],
                t["indexes"],
                t["ordering"],
                t["writers"],
            ]
            for i, t in enumerate(tables, start=1)
        ],
        widths=[4, 16, 26, 22, 66, 6, 5, 11, 9, 22, 46],
        wrap_cols=("E", "J", "K"),
    )

    # --- Columns ---------------------------------------------------------
    write_sheet(
        wb,
        "Columns",
        [
            "Group",
            "Table",
            "Model",
            "Column",
            "Python attr",
            "Django field",
            "DB type",
            "Null",
            "Blank",
            "Default",
            "Size / precision",
            "Unique",
            "Indexed",
            "PK",
            "FK target",
            "on_delete",
            "Reverse accessor",
            "Raw pairing",
            "Choices",
        ],
        [
            [
                c["group"],
                c["table"],
                c["model"],
                c["column"],
                c["attname"],
                c["django_field"],
                c["db_type"],
                c["null"],
                c["blank"],
                c["default"],
                c["precision"],
                c["unique"],
                c["indexed"],
                c["pk"],
                c["fk_target"],
                c["on_delete"],
                c["related_name"],
                c["raw_twin"],
                c["choices"],
            ]
            for c in columns
        ],
        widths=[15, 25, 21, 30, 27, 17, 16, 6, 6, 20, 24, 8, 9, 5, 28, 12, 22, 44, 48],
        wrap_cols=("S",),
    )

    # --- Relationships ---------------------------------------------------
    write_sheet(
        wb,
        "Relationships",
        [
            "Child table",
            "Child column",
            "Cardinality",
            "Parent table",
            "Parent column",
            "on_delete",
            "Reverse accessor",
            "Nullable",
            "What the link means",
        ],
        [
            [
                r["from_table"],
                r["from_column"],
                r["cardinality"],
                r["to_table"],
                r["to_column"],
                r["on_delete"],
                r["related_name"],
                r["nullable"],
                r["meaning"],
            ]
            for r in relations
        ],
        widths=[26, 22, 12, 26, 14, 13, 24, 9, 72],
        wrap_cols=("I",),
    )

    # --- Constraints -----------------------------------------------------
    write_sheet(
        wb,
        "Constraints",
        ["Table", "Kind", "Name", "Definition"],
        [[c["table"], c["kind"], c["name"], c["definition"]] for c in constraints],
        widths=[26, 20, 30, 96],
        wrap_cols=("D",),
    )

    # --- Enums -----------------------------------------------------------
    write_sheet(
        wb,
        "Enums",
        ["Used by", "Field", "Stored value", "Display label"],
        [[e["owner"], e["field"], e["value"], e["label"]] for e in enums],
        widths=[42, 24, 28, 34],
    )

    # --- Text-only fields ------------------------------------------------
    unparsed = [c for c in columns if c["raw_twin"].startswith("RAW ONLY")]
    write_sheet(
        wb,
        "Text-only fields",
        ["Table", "Column", "DB type", "Presented in the UI as", "Consequence"],
        [
            [
                c["table"],
                c["column"],
                c["db_type"],
                UI_PRESENTATION.get(c["column"], "free text"),
                CONSEQUENCE.get(
                    c["column"], "Stored as text only; no typed column exists."
                ),
            ]
            for c in unparsed
        ],
        widths=[24, 30, 16, 26, 92],
        wrap_cols=("E",),
    )

    dest.parent.mkdir(parents=True, exist_ok=True)
    wb.save(dest)
    return dest


# --------------------------------------------------------------------------
# ER diagram
# --------------------------------------------------------------------------

# Hand-placed layout: column index -> ordered table list. Reading order is
# masters -> register -> per-project detail -> attachments, ingest and audit.
LAYOUT = [
    [
        "rg_districts",
        "rg_constituencies",
        "rg_blocks",
        "rg_schemes",
        "rg_facility_types",
    ],
    ["rg_projects"],
    [
        "rg_agencies",
        "rg_agency_types",
        "rg_contracts",
        "rg_progress_snapshots",
        "rg_project_progressions",
        "rg_financial_reports",
        "rg_financial_forecasts",
    ],
    [
        "authentication_user",
        "rg_progression_photos",
        "rg_progression_files",
        "rg_import_batches",
        "rg_import_issues",
        "rg_activity_events",
        "rg_report_runs",
        "rg_interactive_presets",
    ],
]

# Columns shown inside each box. Everything else is summarised as "+N more".
SHOWN = {
    "rg_districts": ["id", "name_en", "division", "region"],
    "rg_constituencies": ["id", "district_id", "name_en"],
    "rg_blocks": ["id", "district_id", "name_en"],
    "rg_schemes": ["id", "code", "name_en", "report_code"],
    "rg_facility_types": ["id", "code", "name_en", "major_project_class"],
    "rg_agencies": ["id", "name", "company_type_id", "is_jv", "is_blacklisted"],
    "rg_agency_types": ["id", "code", "name", "is_active"],
    "rg_projects": [
        "id",
        "district_id",
        "constituency_id",
        "block_id",
        "scheme_id",
        "facility_type_id",
        "natural_key",
        "natural_key_collision_seq",
        "project_letter_num",
        "project_name",
        "location_text",
        "aa_amount_rupees",
        "aa_amount_raw",
        "status",
        "count_in_rollups",
    ],
    "rg_contracts": [
        "id",
        "project_id",
        "agency_id",
        "agreement_amount_rupees",
        "start_date",
        "is_active",
    ],
    "rg_progress_snapshots": [
        "id",
        "project_id",
        "as_on_date",
        "physical_pct",
        "financial_pct",
        "pct_scale_inferred",
    ],
    "rg_project_progressions": [
        "id",
        "project_id",
        "created_by_id",
        "report_date",
        "physical_pct",
        "financial_pct",
    ],
    "rg_progression_photos": [
        "id",
        "progression_id",
        "image",
        "caption",
        "sort_order",
        "latitude",
        "longitude",
        "address",
    ],
    "rg_progression_files": ["id", "progression_id", "file", "sort_order"],
    "rg_financial_reports": [
        "id",
        "project_id",
        "created_by_id",
        "project_group_name",
        "bill_submitted_date",
        "bill_amount_hq_rupees",
    ],
    "rg_financial_forecasts": [
        "id",
        "project_id",
        "created_by_id",
        "fund_required_month",
        "fund_requirement_rupees",
    ],
    "rg_import_batches": [
        "id",
        "imported_by_id",
        "file_sha256",
        "as_on_date",
        "status",
        "column_map",
        "parsed_rows",
    ],
    "rg_import_issues": [
        "id",
        "batch_id",
        "resolved_by_id",
        "source_row",
        "issue_type",
        "severity",
    ],
    "rg_activity_events": [
        "id",
        "actor_id",
        "parent_event_id",
        "source",
        "entity_type",
        "field",
    ],
    "rg_report_runs": ["id", "generated_by_id", "code", "as_on_date", "output_file"],
    "rg_interactive_presets": [
        "id",
        "created_by_id",
        "title",
        "sheet_by",
        "columns",
        "setup_filters",
    ],
    "authentication_user": ["id", "username", "email", "role"],
}

GROUP_COLOR = {
    "masters": ((233, 240, 250), (91, 133, 184)),
    "core": ((226, 238, 232), (58, 122, 84)),
    "progress": ((249, 240, 227), (176, 122, 43)),
    "finance": ((243, 235, 247), (128, 90, 156)),
    "ingest": ((238, 238, 242), (104, 104, 124)),
    "external": ((238, 238, 242), (150, 150, 160)),
}

EDGE_COLOR = {
    "masters": (91, 133, 184),
    "core": (58, 122, 84),
    "progress": (176, 122, 43),
    "finance": (128, 90, 156),
    "ingest": (104, 104, 124),
    "external": (168, 168, 178),
}


def group_of(table: str) -> str:
    if table == "authentication_user":
        return "external"
    return TABLE_META[table][0]


def er_model(columns, relations):
    """Reduce the introspected data to what the diagram needs."""
    by_table: dict[str, list[dict]] = {}
    for c in columns:
        by_table.setdefault(c["table"], []).append(c)

    boxes = {}
    for table, shown in SHOWN.items():
        if table == "authentication_user":
            rows = [
                {"column": "id", "pk": True, "fk": False, "type": "bigint"},
                {"column": "username", "pk": False, "fk": False, "type": "varchar"},
                {"column": "email", "pk": False, "fk": False, "type": "varchar"},
                {"column": "role", "pk": False, "fk": False, "type": "varchar"},
            ]
            boxes[table] = {"rows": rows, "extra": 0, "model": "User (AUTH_USER_MODEL)"}
            continue
        cols = by_table[table]
        index = {c["column"]: c for c in cols}
        rows = []
        for name in shown:
            c = index.get(name)
            if not c:
                raise KeyError(
                    f"SHOWN[{table!r}] names {name!r}, which is not a column. "
                    f"Available: {sorted(index)}"
                )
            rows.append(
                {
                    "column": name,
                    "pk": bool(c["pk"]),
                    "fk": bool(c["fk_target"]),
                    "type": c["db_type"],
                }
            )
        boxes[table] = {
            "rows": rows,
            "extra": len(cols) - len(rows),
            "model": cols[0]["model"],
        }

    edges = []
    for r in relations:
        child, parent = r["from_table"], r["to_table"]
        if parent not in SHOWN:
            parent = "authentication_user"
        edges.append(
            {
                "child": child,
                "child_column": r["from_column"],
                "parent": parent,
                "on_delete": r["on_delete"],
                "nullable": r["nullable"] == "yes",
            }
        )
    return boxes, edges


# --- geometry --------------------------------------------------------------

BOX_W = 300
PAD_X = 78
PAD_Y = 26
MARGIN = 60
HEADER_H = 46
ROW_H = 21
FOOT_H = 20
TITLE_H = 116
LEGEND_H = 54
RIGHT_CHANNEL = 130  # room for same-column edges routed around the last column

# table -> (column index, position within the column), for edge routing.
SLOT = {
    table: (ci, pi) for ci, col in enumerate(LAYOUT) for pi, table in enumerate(col)
}
LAST_COL = len(LAYOUT) - 1


def place(boxes):
    geo = {}
    col_x = []
    x = MARGIN + 34  # leave a routing channel on the far left
    for col in LAYOUT:
        col_x.append(x)
        x += BOX_W + PAD_X
    width = x - PAD_X + MARGIN + RIGHT_CHANNEL

    max_bottom = 0
    for ci, col in enumerate(LAYOUT):
        y = TITLE_H
        for table in col:
            box = boxes[table]
            h = (
                HEADER_H
                + ROW_H * len(box["rows"])
                + (FOOT_H if box["extra"] else 0)
                + 8
            )
            geo[table] = {"x": col_x[ci], "y": y, "w": BOX_W, "h": h}
            y += h + PAD_Y
        max_bottom = max(max_bottom, y)

    # Centre the single-box register column against its neighbours.
    tall = max_bottom - TITLE_H - PAD_Y
    pg = geo["rg_projects"]
    pg["y"] = TITLE_H + max(0, (tall - pg["h"]) // 2)

    height = max_bottom + LEGEND_H + MARGIN
    return geo, width, height


def anchor(geo, table, side, slot, slots):
    g = geo[table]
    frac = (slot + 1) / (slots + 1)
    if side == "right":
        return g["x"] + g["w"], g["y"] + g["h"] * frac
    return g["x"], g["y"] + g["h"] * frac


def bezier(p0, p1, p2, p3, steps=48):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        u = 1 - t
        x = u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0]
        y = u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1]
        pts.append((x, y))
    return pts


def route(geo, edge, fan=0):
    """Return (points, start, end) for one FK edge, drawn parent -> child.

    Five cases, in the order they are tested: self reference, child strictly to
    the right, child strictly to the left, vertically adjacent in the same
    column, and same column with boxes in between (routed around the side).
    `fan` spreads same-column edges that share a side so they do not overlap.
    """
    pg, cg = geo[edge["parent"]], geo[edge["child"]]
    p_right, c_right = pg["x"] + pg["w"], cg["x"] + cg["w"]

    if edge["parent"] == edge["child"]:  # self reference: loop off the right edge
        start = (p_right, pg["y"] + pg["h"] * 0.35)
        end = (p_right, pg["y"] + pg["h"] * 0.68)
        bulge = start[0] + 100
        return bezier(start, (bulge, start[1]), (bulge, end[1]), end), start, end

    if cg["x"] >= p_right:  # child to the right
        start = (p_right, pg["y"] + pg["h"] / 2)
        end = (cg["x"], cg["y"] + cg["h"] / 2)
        dx = max(50.0, (end[0] - start[0]) * 0.45)
        return (
            bezier(start, (start[0] + dx, start[1]), (end[0] - dx, end[1]), end),
            start,
            end,
        )

    if c_right <= pg["x"]:  # child to the left
        start = (pg["x"], pg["y"] + pg["h"] / 2)
        end = (c_right, cg["y"] + cg["h"] / 2)
        dx = max(40.0, (start[0] - end[0]) * 0.45)
        return (
            bezier(start, (start[0] - dx, start[1]), (end[0] + dx, end[1]), end),
            start,
            end,
        )

    p_col, p_pos = SLOT[edge["parent"]]
    c_col, c_pos = SLOT[edge["child"]]
    gap = abs(c_pos - p_pos)

    if p_col == c_col and gap == 1:  # neighbours: drop straight down the column
        if c_pos > p_pos:
            start = (pg["x"] + pg["w"] / 2, pg["y"] + pg["h"])
            end = (cg["x"] + cg["w"] / 2, cg["y"])
        else:
            start = (pg["x"] + pg["w"] / 2, pg["y"])
            end = (cg["x"] + cg["w"] / 2, cg["y"] + cg["h"])
        return bezier(start, start, end, end, steps=12), start, end

    # Same column, boxes in between: swing around whichever side has room.
    if p_col == LAST_COL:
        offset = 26 + fan * 22
        start = (p_right, pg["y"] + pg["h"] / 2)
        end = (c_right, cg["y"] + cg["h"] / 2)
        channel = max(start[0], end[0]) + offset
    else:
        offset = 26 + min(gap, 4) * 11
        start = (pg["x"], pg["y"] + pg["h"] / 2)
        end = (cg["x"], cg["y"] + cg["h"] / 2)
        channel = min(start[0], end[0]) - offset
    return bezier(start, (channel, start[1]), (channel, end[1]), end), start, end


def with_fan(edges):
    """Assign each around-the-side edge a lane so they do not overlap."""
    lane: dict[str, int] = {}
    out = []
    for edge in edges:
        p_col, p_pos = SLOT[edge["parent"]]
        c_col, c_pos = SLOT[edge["child"]]
        fan = 0
        if (
            edge["parent"] != edge["child"]
            and p_col == c_col
            and abs(c_pos - p_pos) > 1
        ):
            fan = lane.get(edge["parent"], 0)
            lane[edge["parent"]] = fan + 1
        out.append((edge, fan))
    return out


def load_font(names, size):
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def draw_png(boxes, edges, geo, width, height, dest: Path, scale=2):
    S = scale
    img = Image.new("RGB", (width * S, height * S), (252, 252, 253))
    d = ImageDraw.Draw(img)

    f_title = load_font(["segoeuib.ttf", "arialbd.ttf"], 30 * S)
    f_sub = load_font(["segoeui.ttf", "arial.ttf"], 14 * S)
    f_box = load_font(["segoeuib.ttf", "arialbd.ttf"], 14 * S)
    f_boxsub = load_font(["segoeui.ttf", "arial.ttf"], 11 * S)
    f_col = load_font(["consola.ttf", "cour.ttf"], 12 * S)
    f_small = load_font(["segoeui.ttf", "arial.ttf"], 10 * S)
    f_card = load_font(["segoeuib.ttf", "arialbd.ttf"], 11 * S)

    def R(v):
        return v * S

    # Title
    d.text(
        (R(MARGIN), R(34)),
        "BMSICL  report_gen  —  entity relationship diagram",
        font=f_title,
        fill=(24, 32, 46),
    )
    d.text(
        (R(MARGIN), R(76)),
        f"{len(SHOWN) - 1} tables in the report_gen Django app, all prefixed rg_ · {len(edges)} foreign keys · "
        "generated from the live model registry by scripts/export_schema.py",
        font=f_sub,
        fill=(104, 112, 128),
    )

    # Edges first, so boxes sit on top of them.
    for edge, fan in with_fan(edges):
        pts, start, end = route(geo, edge, fan)
        colour = EDGE_COLOR[group_of(edge["parent"])]
        if edge["parent"] == "authentication_user":
            colour = EDGE_COLOR["external"]
        scaled = [(R(x), R(y)) for x, y in pts]
        d.line(scaled, fill=colour, width=max(1, int(1.7 * S)), joint="curve")

        # Arrowhead at the child end.
        (x1, y1), (x0, y0) = scaled[-1], scaled[-6]
        ang = math.atan2(y1 - y0, x1 - x0)
        size = 8 * S
        d.polygon(
            [
                (x1, y1),
                (x1 - size * math.cos(ang - 0.42), y1 - size * math.sin(ang - 0.42)),
                (x1 - size * math.cos(ang + 0.42), y1 - size * math.sin(ang + 0.42)),
            ],
            fill=colour,
        )
        # Cardinality: 1 at the parent, N at the child.
        d.text(
            (R(start[0]) + 6 * S, R(start[1]) - 17 * S), "1", font=f_card, fill=colour
        )
        d.text((R(end[0]) - 20 * S, R(end[1]) - 18 * S), "N", font=f_card, fill=colour)

    # Boxes
    for table, g in geo.items():
        box = boxes[table]
        fill, stroke = GROUP_COLOR[group_of(table)]
        x, y, w, h = R(g["x"]), R(g["y"]), R(g["w"]), R(g["h"])
        d.rounded_rectangle(
            [x, y, x + w, y + h],
            radius=10 * S,
            fill=(255, 255, 255),
            outline=stroke,
            width=max(1, int(1.6 * S)),
        )
        d.rounded_rectangle(
            [x, y, x + w, y + R(HEADER_H)], radius=10 * S, fill=fill, outline=None
        )
        d.rectangle([x, y + R(HEADER_H) - 10 * S, x + w, y + R(HEADER_H)], fill=fill)
        d.line(
            [x, y + R(HEADER_H), x + w, y + R(HEADER_H)],
            fill=stroke,
            width=max(1, int(1.6 * S)),
        )

        d.text((x + 14 * S, y + 8 * S), table, font=f_box, fill=(24, 32, 46))
        d.text(
            (x + 14 * S, y + 27 * S), box["model"], font=f_boxsub, fill=(96, 104, 120)
        )

        cy = y + R(HEADER_H) + 6 * S
        for row in box["rows"]:
            marker = "PK" if row["pk"] else ("FK" if row["fk"] else "")
            mcol = (
                (58, 122, 84)
                if row["pk"]
                else ((91, 133, 184) if row["fk"] else (150, 155, 165))
            )
            if marker:
                d.text((x + 14 * S, cy), marker, font=f_small, fill=mcol)
            name_col = (24, 32, 46) if (row["pk"] or row["fk"]) else (64, 72, 86)
            d.text((x + 40 * S, cy - 1 * S), row["column"], font=f_col, fill=name_col)
            tw = d.textlength(row["type"], font=f_small)
            d.text(
                (x + w - 14 * S - tw, cy + 1 * S),
                row["type"],
                font=f_small,
                fill=(150, 155, 165),
            )
            cy += R(ROW_H)

        if box["extra"]:
            d.line(
                [x + 12 * S, cy + 2 * S, x + w - 12 * S, cy + 2 * S],
                fill=(224, 228, 235),
                width=max(1, S),
            )
            d.text(
                (x + 40 * S, cy + 6 * S),
                f"+{box['extra']} more columns",
                font=f_small,
                fill=(150, 155, 165),
            )

    # Legend
    ly = height - MARGIN - LEGEND_H + 10
    d.text((R(MARGIN), R(ly)), "Groups", font=f_card, fill=(96, 104, 120))
    lx = MARGIN + 62
    for key, label in [
        ("masters", "Masters"),
        ("core", "Core register"),
        ("progress", "Progress"),
        ("finance", "Finance"),
        ("ingest", "Ingest & audit"),
        ("external", "authentication app"),
    ]:
        fill, stroke = GROUP_COLOR[key]
        d.rounded_rectangle(
            [R(lx), R(ly) - 1 * S, R(lx) + 13 * S, R(ly) + 12 * S],
            radius=3 * S,
            fill=fill,
            outline=stroke,
            width=max(1, S),
        )
        d.text((R(lx) + 19 * S, R(ly)), label, font=f_small, fill=(96, 104, 120))
        lx += 24 + int(d.textlength(label, font=f_small) / S) + 22

    d.text(
        (R(MARGIN), R(ly + 24)),
        "Arrows point from the parent (1) to the child (N). PK = primary key, FK = foreign key. "
        "Boxes show identity, foreign keys and the columns that drive behaviour; the full column list is in the Excel workbook.",
        font=f_small,
        fill=(140, 146, 158),
    )

    img = img.resize((width, height), Image.LANCZOS)
    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest, "PNG")
    return dest


def draw_svg(boxes, edges, geo, width, height, dest: Path):
    def rgb(t):
        return "rgb(%d,%d,%d)" % t

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="Segoe UI, system-ui, sans-serif">',
        f'<rect width="{width}" height="{height}" fill="#fcfcfd"/>',
        f'<text x="{MARGIN}" y="{58}" font-size="30" font-weight="700" fill="#18202e">'
        "BMSICL report_gen — entity relationship diagram</text>",
        f'<text x="{MARGIN}" y="{88}" font-size="14" fill="#687080">'
        f"{len(SHOWN) - 1} tables in the report_gen Django app, all prefixed rg_ · {len(edges)} foreign keys · "
        "generated from the live model registry by scripts/export_schema.py</text>",
    ]

    for edge, fan in with_fan(edges):
        pts, start, end = route(geo, edge, fan)
        colour = EDGE_COLOR[group_of(edge["parent"])]
        if edge["parent"] == "authentication_user":
            colour = EDGE_COLOR["external"]
        path = "M " + " L ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        out.append(
            f'<path d="{path}" fill="none" stroke="{rgb(colour)}" stroke-width="1.7"/>'
        )
        (x1, y1), (x0, y0) = pts[-1], pts[-6]
        ang = math.atan2(y1 - y0, x1 - x0)
        tri = " ".join(
            f"{px:.1f},{py:.1f}"
            for px, py in [
                (x1, y1),
                (x1 - 8 * math.cos(ang - 0.42), y1 - 8 * math.sin(ang - 0.42)),
                (x1 - 8 * math.cos(ang + 0.42), y1 - 8 * math.sin(ang + 0.42)),
            ]
        )
        out.append(f'<polygon points="{tri}" fill="{rgb(colour)}"/>')
        out.append(
            f'<text x="{start[0] + 6:.1f}" y="{start[1] - 6:.1f}" font-size="11" '
            f'font-weight="700" fill="{rgb(colour)}">1</text>'
        )
        out.append(
            f'<text x="{end[0] - 19:.1f}" y="{end[1] - 7:.1f}" font-size="11" '
            f'font-weight="700" fill="{rgb(colour)}">N</text>'
        )

    for table, g in geo.items():
        box = boxes[table]
        fill, stroke = GROUP_COLOR[group_of(table)]
        x, y, w, h = g["x"], g["y"], g["w"], g["h"]
        out.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="#ffffff" '
            f'stroke="{rgb(stroke)}" stroke-width="1.6"/>'
        )
        out.append(
            f'<path d="M {x} {y + 10} a 10 10 0 0 1 10 -10 h {w - 20} a 10 10 0 0 1 10 10 '
            f'v {HEADER_H - 10} h -{w} Z" fill="{rgb(fill)}"/>'
        )
        out.append(
            f'<line x1="{x}" y1="{y + HEADER_H}" x2="{x + w}" y2="{y + HEADER_H}" '
            f'stroke="{rgb(stroke)}" stroke-width="1.6"/>'
        )
        out.append(
            f'<text x="{x + 14}" y="{y + 21}" font-size="14" font-weight="700" fill="#18202e">{table}</text>'
        )
        out.append(
            f'<text x="{x + 14}" y="{y + 37}" font-size="11" fill="#606878">{box["model"]}</text>'
        )

        cy = y + HEADER_H + 16
        for row in box["rows"]:
            marker = "PK" if row["pk"] else ("FK" if row["fk"] else "")
            mcol = (
                "rgb(58,122,84)"
                if row["pk"]
                else ("rgb(91,133,184)" if row["fk"] else "#969ba5")
            )
            if marker:
                out.append(
                    f'<text x="{x + 14}" y="{cy}" font-size="10" fill="{mcol}">{marker}</text>'
                )
            ncol = "#18202e" if (row["pk"] or row["fk"]) else "#404856"
            out.append(
                f'<text x="{x + 40}" y="{cy}" font-size="12" font-family="Consolas, ui-monospace, monospace" '
                f'fill="{ncol}">{row["column"]}</text>'
            )
            out.append(
                f'<text x="{x + w - 14}" y="{cy}" font-size="10" text-anchor="end" fill="#969ba5">{row["type"]}</text>'
            )
            cy += ROW_H

        if box["extra"]:
            out.append(
                f'<line x1="{x + 12}" y1="{cy - 8}" x2="{x + w - 12}" y2="{cy - 8}" stroke="#e0e4eb"/>'
            )
            out.append(
                f'<text x="{x + 40}" y="{cy + 8}" font-size="10" fill="#969ba5">'
                f"+{box['extra']} more columns</text>"
            )

    ly = height - MARGIN - LEGEND_H + 20
    out.append(
        f'<text x="{MARGIN}" y="{ly}" font-size="11" font-weight="700" fill="#606878">Groups</text>'
    )
    lx = MARGIN + 62
    for key, label in [
        ("masters", "Masters"),
        ("core", "Core register"),
        ("progress", "Progress"),
        ("finance", "Finance"),
        ("ingest", "Ingest &amp; audit"),
        ("external", "authentication app"),
    ]:
        fill, stroke = GROUP_COLOR[key]
        out.append(
            f'<rect x="{lx}" y="{ly - 10}" width="13" height="13" rx="3" fill="{rgb(fill)}" '
            f'stroke="{rgb(stroke)}"/>'
        )
        out.append(
            f'<text x="{lx + 19}" y="{ly}" font-size="10" fill="#606878">{label}</text>'
        )
        lx += 24 + int(len(label) * 5.6) + 22
    out.append(
        f'<text x="{MARGIN}" y="{ly + 24}" font-size="10" fill="#8c929e">'
        "Arrows point from the parent (1) to the child (N). PK = primary key, FK = foreign key. "
        "Boxes show identity, foreign keys and the columns that drive behaviour; the full column list is in the Excel workbook.</text>"
    )
    out.append("</svg>")

    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("\n".join(out), encoding="utf-8")
    return dest


def write_mermaid(tables, columns, relations, dest: Path):
    by_table: dict[str, list[dict]] = {}
    for c in columns:
        by_table.setdefault(c["table"], []).append(c)

    lines = [
        "%% BMSICL report_gen ER diagram",
        "%% Generated by backend-bmsicl-software/scripts/export_schema.py — do not edit by hand.",
        "erDiagram",
    ]
    for t in tables:
        table = t["table"]
        lines.append(f"    {table} {{")
        for c in by_table[table]:
            key = "PK" if c["pk"] else ("FK" if c["fk_target"] else "")
            typ = (
                c["db_type"]
                .replace(" ", "_")
                .replace("(", "_")
                .replace(")", "")
                .replace(",", "_")
            )
            lines.append(f"        {typ} {c['column']}{(' ' + key) if key else ''}")
        lines.append("    }")
    lines.append("    authentication_user {")
    lines.append("        bigint id PK")
    lines.append("        varchar username")
    lines.append("        varchar role")
    lines.append("    }")
    for r in relations:
        left = "||--o{" if r["nullable"] == "no" else "|o--o{"
        label = r["from_column"]
        lines.append(f"    {r['to_table']} {left} {r['from_table']} : {label}")

    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return dest


# --------------------------------------------------------------------------


def main():
    tables, columns, relations, constraints, enums = collect()

    xlsx = build_workbook(
        tables, columns, relations, constraints, enums, DOCS / "report_gen-schema.xlsx"
    )
    boxes, edges = er_model(columns, relations)
    geo, width, height = place(boxes)
    png = draw_png(boxes, edges, geo, width, height, DOCS / "report_gen-er-diagram.png")
    svg = draw_svg(boxes, edges, geo, width, height, DOCS / "report_gen-er-diagram.svg")
    mmd = write_mermaid(tables, columns, relations, DOCS / "report_gen-er-diagram.mmd")

    print(
        f"tables={len(tables)} columns={len(columns)} fks={len(relations)} constraints={len(constraints)} enums={len(enums)}"
    )
    for path in (xlsx, png, svg, mmd):
        print(f"  wrote {path.relative_to(REPO_ROOT)}  ({path.stat().st_size:,} bytes)")
    print(f"  diagram canvas: {width} x {height}")


if __name__ == "__main__":
    main()
