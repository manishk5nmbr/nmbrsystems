from __future__ import annotations

PINNED_KEYS = {"sl_no"}
INTERACTIVE_PRESET_PREFIX = "interactive-preset-"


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


def _layout_row(code: str):
    from .models import ReportColumnLayout

    return ReportColumnLayout.objects.filter(code=code).first()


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
    if code == "projects":
        from .views import PROJECT_EXPORT_COLUMNS

        return [
            ("sl_no", "Sl. No."),
            *list(PROJECT_EXPORT_COLUMNS),
            ("created_date", "Created"),
            ("updated_date", "Updated"),
        ]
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


def report_specs() -> list[dict]:
    from .abstract import ABS_NAME
    from .models import InteractivePreset

    specs = [
        {"code": "project-master", "name": "Projects", "group": "Register"},
        {
            "code": "interactive",
            "name": "Interactive Report",
            "group": "Report Templates",
        },
        {"code": "ABS", "name": ABS_NAME, "group": "Report Templates"},
    ]
    for preset in InteractivePreset.objects.order_by("title", "id"):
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
) -> dict | None:
    spec = next((item for item in report_specs() if item["code"] == code), None)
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


def sync_interactive_preset_columns(code: str, keys: list[str], hidden: list[str] | None = None) -> None:
    """Keep saved interactive report column order in sync with the layout editor."""
    preset_id = parse_interactive_preset_id(code)
    if preset_id is None:
        return
    from .models import InteractivePreset

    preset = InteractivePreset.objects.filter(pk=preset_id).first()
    if not preset:
        return
    hidden_set = set(hidden or [])
    # Persist full order on the layout; only visible columns go on the saved report.
    ordered = [key for key in keys if key not in PINNED_KEYS]
    visible = [key for key in ordered if key not in hidden_set]
    if not visible:
        return
    preset.columns = visible
    preset.save()
