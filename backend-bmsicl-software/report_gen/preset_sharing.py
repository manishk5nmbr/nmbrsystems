"""Who sees and manages saved Interactive Excel / PPT reports.

- My Reports: presets the user created.
- Global Reports: presets any owner published with ``is_global``.
- Admins (state level) see every user's presets.
"""

from authentication.access import is_state_level, owns_record
from django.db.models import Q


def visible_presets(qs, user):
    if is_state_level(user):
        return qs
    return qs.filter(Q(created_by=user) | Q(is_global=True))


def can_manage_preset(user, row) -> bool:
    return owns_record(user, row.created_by_id)


def sharing_fields(row, user) -> dict:
    return {
        "is_global": bool(row.is_global),
        "owner_id": row.created_by_id,
        "is_mine": bool(row.created_by_id) and row.created_by_id == user.id,
        "can_manage": can_manage_preset(user, row),
    }
