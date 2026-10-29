"""Who sees and manages saved Interactive Excel / PPT reports.

- My Reports: presets the user created.
- Global Reports: presets any owner published with ``is_global``.
- Admins (state level) see every user's presets.
- Any user can copy a Global report into their own My Reports (as private).
- The same report (same settings, any title) is listed in Global only once.
"""

import json

from authentication.access import is_state_level, owns_record
from django.db.models import Q

# Settings that define what a saved report produces. Title, description and
# owner are left out, so a renamed copy still counts as the same report.
_SIGNATURE_FIELDS = {
    "InteractivePreset": ("sheet_by", "columns", "setup_filters"),
    "PresentationPreset": ("template", "setup_filters", "settings"),
}
# Fields copied by "Copy to My Reports" (everything except owner and sharing).
_COPY_FIELDS = {
    "InteractivePreset": ("description", "sheet_by", "columns", "setup_filters"),
    "PresentationPreset": (
        "description",
        "template",
        "deck_title",
        "setup_filters",
        "settings",
    ),
}
COPY_SUFFIX = " (copy)"
TITLE_MAX = 160


def preset_signature(row) -> str:
    """Stable fingerprint of a saved report's settings."""
    data = {}
    for name in _SIGNATURE_FIELDS[type(row).__name__]:
        value = getattr(row, name, None)
        if name == "settings" and isinstance(value, dict):
            # Deck title is a name, like the report title.
            value = {key: val for key, val in value.items() if key != "title"}
        data[name] = value
    return json.dumps(data, sort_keys=True, default=str)


def global_duplicate(row):
    """Another Global report with the same settings as ``row``, if any."""
    signature = preset_signature(row)
    others = type(row).objects.filter(is_global=True).exclude(pk=row.pk)
    return next((item for item in others if preset_signature(item) == signature), None)


def owned_duplicate(user, row):
    """The user's own report with the same settings as ``row``, if any."""
    signature = preset_signature(row)
    mine = type(row).objects.filter(created_by=user).exclude(pk=row.pk)
    return next((item for item in mine if preset_signature(item) == signature), None)


def copy_preset(row, user):
    """Private copy of ``row`` owned by ``user``."""
    title = row.title[: TITLE_MAX - len(COPY_SUFFIX)] + COPY_SUFFIX
    fields = {name: getattr(row, name) for name in _COPY_FIELDS[type(row).__name__]}
    return type(row).objects.create(
        title=title, is_global=False, created_by=user, **fields
    )


def my_signatures(rows, user) -> set[str]:
    return {preset_signature(row) for row in rows if row.created_by_id == user.id}


def visible_presets(qs, user):
    if is_state_level(user):
        return qs
    return qs.filter(Q(created_by=user) | Q(is_global=True))


def can_manage_preset(user, row) -> bool:
    return owns_record(user, row.created_by_id)


def sharing_fields(row, user, mine=None) -> dict:
    is_mine = bool(row.created_by_id) and row.created_by_id == user.id
    if mine is None:
        in_my_reports = is_mine or owned_duplicate(user, row) is not None
    else:
        in_my_reports = is_mine or preset_signature(row) in mine
    return {
        "is_global": bool(row.is_global),
        "owner_id": row.created_by_id,
        "is_mine": is_mine,
        "can_manage": can_manage_preset(user, row),
        "in_my_reports": in_my_reports,
    }
