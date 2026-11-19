from __future__ import annotations

PINNED_KEYS = {"sl_no"}
INTERACTIVE_PRESET_PREFIX = "interactive-preset-"
# Project View and the Interactive Report (its saved reports too) are personal.
PERSONAL_CODES = {"project-master", "interactive"}


def apply_column_items(items: list, keys: list[str] | None) -> list:
    """Order columns: pinned → saved keys → missing defaults at their natural neighbors."""
    if not items:
        return []
    lookup = {}
    default_order = []
    for item in items:
        key = item["key"] if isinstance(item, dict) else item[0]
        lookup[key] = item
        default_order.append(key)

    ordered_keys: list[str] = []
    seen: set[str] = set()
    for key in PINNED_KEYS:
        if key in lookup and key not in seen:
            ordered_keys.append(key)
            seen.add(key)
    for key in keys or []:
        if key in lookup and key not in seen:
            ordered_keys.append(key)
            seen.add(key)

    # New columns land after the nearest earlier default neighbor already placed,
    # so adding a field does not dump it at the end of a saved layout.
    for index, key in enumerate(default_order):
        if key in seen:
            continue
        insert_at = len(ordered_keys)
        for prior in reversed(default_order[:index]):
            if prior in seen:
                insert_at = ordered_keys.index(prior) + 1
                break
        else:
            insert_at = len([k for k in ordered_keys if k in PINNED_KEYS])
        ordered_keys.insert(insert_at, key)
        seen.add(key)

    return [lookup[key] for key in ordered_keys]


def apply_column_pairs(pairs: list[tuple[str, str]], keys: list[str] | None):
    items = apply_column_items([(key, label) for key, label in pairs], keys)
    return [(item[0], item[1]) for item in items]


def is_personal_code(code: str) -> bool:
    """Reports whose layout is saved per login; every other report stays global."""
    code = (code or "").strip()
    return code in PERSONAL_CODES or parse_interactive_preset_id(code) is not None


def _layout_user(user=None):
    """The login whose layout applies: the given user, else the current request's."""
    if user is None:
        from .audit import get_current_user

        user = get_current_user()
    return user if getattr(user, "is_authenticated", False) else None


def _has_columns(row) -> bool:
    keys = getattr(row, "column_keys", None)
    return isinstance(keys, list) and any(str(key or "").strip() for key in keys)


def _pick_row(code: str, own: dict, default: dict):
    """Personal row (when it holds a layout) → global default row → None (built-in)."""
    if is_personal_code(code):
        row = own.get(code)
        if row is not None and _has_columns(row):
            return row
    return default.get(code)


def resolve_layout_rows(user=None) -> dict:
    """code -> the row supplying that report's layout for ``user`` (no row = built-in)."""
    from .models import ReportColumnLayout

    user = _layout_user(user)
    default = {
        row.code: row for row in ReportColumnLayout.objects.filter(user__isnull=True)
    }
    own = {}
    if user is not None:
        own = {row.code: row for row in ReportColumnLayout.objects.filter(user=user)}
    picked = {code: _pick_row(code, own, default) for code in {*default, *own}}
    return {code: row for code, row in picked.items() if row is not None}


def _layout_row(code: str, user=None):
    from .models import ReportColumnLayout

    code = (code or "").strip()
    user = _layout_user(user) if is_personal_code(code) else None
    own = {}
    if user is not None:
        row = ReportColumnLayout.objects.filter(user=user, code=code).first()
        if row is not None:
            own[code] = row
    default = {}
    row = ReportColumnLayout.objects.filter(user__isnull=True, code=code).first()
    if row is not None:
        default[code] = row
    return _pick_row(code, own, default)


def saved_keys(code: str) -> list[str]:
    row = _layout_row(code)
    if not row or not isinstance(row.column_keys, list):
        return []
    return [str(key) for key in row.column_keys if str(key or "").strip()]


def saved_hidden_keys(code: str) -> list[str]:
    row = _layout_row(code)
    if not row or not isinstance(row.hidden_keys, list):
        return []
    return [str(key) for key in row.hidden_keys if str(key or "").strip()]


def _filter_hidden(items: list, hidden: set[str]) -> list:
    if not hidden:
        return items
    filtered = []
    for item in items:
        key = item["key"] if isinstance(item, dict) else item[0]
        if key in PINNED_KEYS or key not in hidden:
            filtered.append(item)
    return filtered


def ordered_column_dicts(code: str, items: list[dict], *, include_hidden: bool = False):
    ordered = apply_column_items(items, saved_keys(code))
    if include_hidden:
        return ordered
    return _filter_hidden(ordered, set(saved_hidden_keys(code)))


def ordered_column_pairs(code: str, pairs: list[tuple[str, str]], *, include_hidden: bool = False):
    ordered = apply_column_pairs(pairs, saved_keys(code))
    if include_hidden:
        return ordered
    return _filter_hidden(ordered, set(saved_hidden_keys(code)))


def master_register_pairs() -> list[tuple[str, str]]:
    from .views import MASTER_EXPORT_COLUMNS

    return list(MASTER_EXPORT_COLUMNS)


def interactive_preset_code(preset_id: int) -> str:
    return f"{INTERACTIVE_PRESET_PREFIX}{int(preset_id)}"


def parse_interactive_preset_id(code: str) -> int | None:
    text = (code or "").strip()
    if not text.startswith(INTERACTIVE_PRESET_PREFIX):
        return None
    raw = text[len(INTERACTIVE_PRESET_PREFIX) :]
    if not raw.isdigit():
        return None
    return int(raw)


def _interactive_preset_pairs(preset, code: str = "") -> list[tuple[str, str]]:
    from .interactive import raw_interactive_columns

    lookup = {col["key"]: col["label"] for col in raw_interactive_columns()}
    pairs = []
    seen = set()
    # Prefer the saved layout order so hidden columns remain editable in Column Sequence.
    for key in list(saved_keys(code) or []) + list(preset.columns or []):
        key = str(key or "").strip()
        if not key or key not in lookup or key in seen:
            continue
        pairs.append((key, lookup[key]))
        seen.add(key)
    if not pairs:
        return [(col["key"], col["label"]) for col in raw_interactive_columns()]
    return pairs


def default_column_pairs(code: str) -> list[tuple[str, str]]:
    code = (code or "").strip()
    if code == "project-master":
        return [
            ("sl_no", "Sl. No."),
            *master_register_pairs(),
            ("created_date", "Created"),
            ("updated_date", "Updated"),
        ]
    if code == "interactive":
        from .interactive import raw_interactive_columns

        return [(col["key"], col["label"]) for col in raw_interactive_columns()]
    preset_id = parse_interactive_preset_id(code)
    if preset_id is not None:
        from .models import InteractivePreset

        preset = InteractivePreset.objects.filter(pk=preset_id).first()
        if not preset:
            return []
        return _interactive_preset_pairs(preset, code)
    if code in {"ABS", "ABSTRACT"}:
        from .abstract import COST_COLUMNS

        return list(COST_COLUMNS)
    if code == "R1":
        from .generators import R1_COLUMNS, UI_DATE_COLUMNS

        return [*list(R1_COLUMNS), *list(UI_DATE_COLUMNS)]
    from .generators import SCHEME_COLUMNS, SCHEME_EXTRACTS, UI_DATE_COLUMNS

    if code in SCHEME_EXTRACTS:
        return [*list(SCHEME_COLUMNS), *list(UI_DATE_COLUMNS)]
    return []


def report_specs(user) -> list[dict]:
    """Layout targets ``user`` may see; saved reports follow ``visible_presets``."""
    from .abstract import ABS_NAME
    from .models import InteractivePreset
    from .preset_sharing import visible_presets

    specs = [
        {"code": "project-master", "name": "Projects", "group": "Register"},
        {
            "code": "interactive",
            "name": "Interactive Excel Report",
            "group": "Report Templates",
        },
        {"code": "ABS", "name": ABS_NAME, "group": "Report Templates"},
    ]
    for preset in visible_presets(InteractivePreset.objects.order_by("title", "id"), user):
        specs.append(
            {
                "code": interactive_preset_code(preset.id),
                "name": preset.title,
                "group": "Report Templates",
            }
        )
    return specs


def serialize_layout(
    code: str,
    saved: list[str] | None = None,
    saved_hidden: list[str] | None = None,
    *,
    user,
) -> dict | None:
    spec = next((item for item in report_specs(user) if item["code"] == code), None)
    defaults = default_column_pairs(code)
    if not spec or not defaults:
        return None
    keys = saved if saved is not None else saved_keys(code)
    columns = apply_column_pairs(defaults, keys)
    ordered_keys = [key for key, _label in columns]
    hidden = saved_hidden if saved_hidden is not None else saved_hidden_keys(code)
    hidden_set = {
        key
        for key in hidden
        if key in ordered_keys and key not in PINNED_KEYS
    }
    return {
        "code": spec["code"],
        "name": spec["name"],
        "group": spec["group"],
        "column_keys": ordered_keys,
        "hidden_keys": [key for key in ordered_keys if key in hidden_set],
        "columns": [
            {
                "key": key,
                "label": label,
                "pinned": key in PINNED_KEYS,
                "visible": key not in hidden_set,
            }
            for key, label in columns
        ],
    }


def validate_column_keys(code: str, keys) -> list[str]:
    defaults = default_column_pairs(code)
    if not defaults:
        raise ValueError("Unknown report")
    allowed = {key for key, _label in defaults}
    cleaned = []
    seen = set()
    for raw in keys or []:
        key = str(raw or "").strip()
        if not key or key not in allowed or key in seen:
            continue
        cleaned.append(key)
        seen.add(key)
    if not cleaned:
        raise ValueError("Select at least one column")
    return [key for key, _label in apply_column_pairs(defaults, cleaned)]


def validate_hidden_keys(code: str, keys, ordered_keys: list[str]) -> list[str]:
    allowed = {key for key in ordered_keys if key not in PINNED_KEYS}
    cleaned = []
    seen = set()
    for raw in keys or []:
        key = str(raw or "").strip()
        if not key or key not in allowed or key in seen:
            continue
        cleaned.append(key)
        seen.add(key)
    visible = [key for key in ordered_keys if key not in seen]
    if not visible:
        raise ValueError("Keep at least one column visible")
    return cleaned


def sync_interactive_preset_columns(
    code: str, keys: list[str], hidden: list[str] | None = None, user=None
) -> None:
    """Keep a saved Interactive report's columns in sync with its creator's layout edits.

    The report is shared, so only its creator may change it this way. Anyone else saving
    their own layout for it leaves the report untouched.
    """
    preset_id = parse_interactive_preset_id(code)
    if preset_id is None:
        return
    from .models import InteractivePreset

    preset = InteractivePreset.objects.filter(pk=preset_id).first()
    if not preset:
        return
    if (
        user is None
        or not getattr(user, "is_authenticated", False)
        or preset.created_by_id is None
        or preset.created_by_id != user.id
    ):
        return
    hidden_set = set(hidden or [])
    # Persist full order on the layout; only visible columns go on the saved report.
    ordered = [key for key in keys if key not in PINNED_KEYS]
    visible = [key for key in ordered if key not in hidden_set]
    if not visible:
        return
    preset.columns = visible
    preset.save()


def sync_preset_layout(preset, user) -> None:
    """Make ``user``'s layout of a saved report show the columns the report was saved with.

    The layout wins when the report is opened, so it has to follow a save. Unticked columns
    stay on it as hidden, and other logins keep their own layouts.
    """
    from .models import ReportColumnLayout

    code = interactive_preset_code(preset.id)
    row = _layout_row(code, user)
    if row is None or not _has_columns(row):
        return
    columns = list(preset.columns or [])
    keys = [*row.column_keys, *[key for key in columns if key not in row.column_keys]]
    ReportColumnLayout.objects.update_or_create(
        user=user,
        code=code,
        defaults={
            "column_keys": keys,
            "hidden_keys": [
                key for key in keys if key not in columns and key not in PINNED_KEYS
            ],
            "updated_by": user,
        },
    )


# --- Project View "Save My View": saved column filters, sort and district ------------

PROJECT_VIEW_CODE = "project-master"
PROJECT_VIEW_MAX_FILTERS = 80
# A multi-select keeps every chosen value ("A||B||…"): all 788 agencies are ~18,000
# characters, so allow that per value, and bound the whole saved view.
PROJECT_VIEW_MAX_TEXT = 20000
PROJECT_VIEW_MAX_TOTAL = 60000


def clean_project_view(payload) -> dict:
    """Validate a Project View preference.

    Only column filters, sort, sort direction and district are kept. Search text, the
    page number, the highlighted row or anything else in the payload is ignored, so it can
    never be stored. Raises ``ValueError`` for malformed or unknown values.
    """
    data = payload if isinstance(payload, dict) else {}
    allowed = {key for key, _label in default_column_pairs(PROJECT_VIEW_CODE)}

    raw_filters = data.get("filters")
    if raw_filters is None:
        raw_filters = {}
    if not isinstance(raw_filters, dict):
        raise ValueError("filters must be an object")
    filters = {}
    for key, value in raw_filters.items():
        key = str(key)
        if key not in allowed:
            raise ValueError(f"Unknown filter column: {key}")
        if not isinstance(value, str):
            raise ValueError("Filter values must be text")
        if not value:
            continue
        if len(value) > PROJECT_VIEW_MAX_TEXT:
            raise ValueError("A filter value is too long")
        filters[key] = value
    if len(filters) > PROJECT_VIEW_MAX_FILTERS:
        raise ValueError("Too many column filters")

    sort = data.get("sort")
    sort = "" if sort is None else sort
    if not isinstance(sort, str):
        raise ValueError("sort must be text")
    sort = sort.strip()
    if sort and sort not in allowed:
        raise ValueError("Unknown sort column")
    direction = "desc" if sort and data.get("dir") == "desc" else "asc"

    district = data.get("district")
    district = "" if district is None else district
    if not isinstance(district, str):
        raise ValueError("district must be text")
    district = district.strip()
    if len(district) > PROJECT_VIEW_MAX_TEXT:
        raise ValueError("district is too long")
    if sum(map(len, filters.values())) + len(district) > PROJECT_VIEW_MAX_TOTAL:
        raise ValueError("This view is too large to save")

    view = {"filters": filters, "sort": sort, "dir": direction, "district": district}
    # Column widths and text wrapping are stored only when set, so a view without them
    # keeps the exact shape it always had.
    view.update(_clean_project_layout(data, allowed))
    return view


PROJECT_VIEW_MIN_WIDTH = 40
PROJECT_VIEW_MAX_WIDTH = 1200


def _clean_project_layout(data: dict, allowed: set) -> dict:
    """Validate saved column widths (px) and text wrapping (whole table / chosen columns)."""
    out = {}

    raw_widths = data.get("widths")
    if raw_widths is None:
        raw_widths = {}
    if not isinstance(raw_widths, dict):
        raise ValueError("widths must be an object")
    widths = {}
    for key, value in raw_widths.items():
        key = str(key)
        if key not in allowed:
            raise ValueError(f"Unknown width column: {key}")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("Column widths must be numbers")
        if not PROJECT_VIEW_MIN_WIDTH <= value <= PROJECT_VIEW_MAX_WIDTH:
            raise ValueError("A column width is out of range")
        widths[key] = int(round(value))
    if widths:
        out["widths"] = widths

    wrap_all = data.get("wrap_all")
    if wrap_all is not None and not isinstance(wrap_all, bool):
        raise ValueError("wrap_all must be true or false")
    if wrap_all:
        out["wrap_all"] = True

    raw_wrap = data.get("wrap_cols")
    if raw_wrap is None:
        raw_wrap = []
    if not isinstance(raw_wrap, list):
        raise ValueError("wrap_cols must be a list")
    wrap_cols = []
    for key in raw_wrap:
        if not isinstance(key, str) or key not in allowed:
            raise ValueError("Unknown wrap column")
        if key not in wrap_cols:
            wrap_cols.append(key)
    # Wrapping the whole table already covers every column.
    if wrap_cols and not wrap_all:
        out["wrap_cols"] = wrap_cols
    return out


def project_view_is_empty(view: dict) -> bool:
    return not (
        view.get("filters")
        or view.get("sort")
        or view.get("district")
        or view.get("widths")
        or view.get("wrap_all")
        or view.get("wrap_cols")
    )


def project_view_payload(row):
    """The saved view stored on a layout row, or None when nothing is saved."""
    stored = getattr(row, "filters", None)
    if not isinstance(stored, dict) or not stored:
        return None
    view = {
        "filters": stored.get("filters") if isinstance(stored.get("filters"), dict) else {},
        "sort": stored.get("sort") or "",
        "dir": "desc" if stored.get("dir") == "desc" else "asc",
        "district": stored.get("district") or "",
    }
    # Stored layout was validated on save; re-clean so a damaged row cannot leak bad values.
    try:
        view.update(_clean_project_layout(stored, {k for k, _l in default_column_pairs(PROJECT_VIEW_CODE)}))
    except ValueError:
        pass
    return None if project_view_is_empty(view) else view
