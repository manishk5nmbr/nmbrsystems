from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from authentication.models import User, UserAccess

SOFTWARE_MODULES = [
    {"key": "dashboard", "name": "Dashboard"},
    {"key": "projects", "name": "Projects"},
    {"key": "ingest", "name": "Data Management"},
    {"key": "interactive", "name": "Interactive Excel Report"},
    {"key": "abstract", "name": "Abstract Summary"},
    {"key": "presentations", "name": "Interactive PPT Reports"},
]

DEFAULT_MODULES = [item["key"] for item in SOFTWARE_MODULES]
ASSIGNABLE_MODULES = set(DEFAULT_MODULES)


def is_state_level(user) -> bool:
    if not user or not getattr(user, "is_authenticated", False):
        return False
    role = getattr(user, "role", None)
    return role in {User.Role.SU, User.Role.ADMIN} or getattr(user, "is_superuser", False)


def default_operations(user) -> dict[str, bool]:
    if is_state_level(user):
        return {"can_view": True, "can_add": True, "can_edit": True, "can_delete": True}
    if getattr(user, "role", None) == User.Role.EDITOR:
        return {"can_view": True, "can_add": True, "can_edit": True, "can_delete": False}
    return {"can_view": True, "can_add": False, "can_edit": False, "can_delete": False}


def ensure_access(user) -> UserAccess:
    access, created = UserAccess.objects.get_or_create(
        user=user,
        defaults={
            "all_districts": is_state_level(user),
            **default_operations(user),
            "modules": list(DEFAULT_MODULES),
        },
    )
    if created:
        return access
    return access


def parse_scope_district(request) -> int | None:
    if request is None:
        return None
    raw = request.GET.get("scope_district")
    if raw in (None, "", "all"):
        return None
    from core_app.view_helpers import parse_int

    return parse_int(raw)


def allowed_district_ids(user) -> list[int] | None:
    if is_state_level(user):
        return None
    if not user or not getattr(user, "is_authenticated", False):
        return []
    access = ensure_access(user)
    if access.all_districts:
        return None
    district_ids = list(access.districts.values_list("id", flat=True))
    # Engineers created before district assignments are configured must still be
    # able to use the register. Once an administrator assigns districts, the
    # same account is automatically restricted to that explicit scope.
    return district_ids or None


def district_scope_ids(request=None, user=None) -> list[int] | None:
    user = user or getattr(request, "user", None)
    allowed = allowed_district_ids(user)
    selected = parse_scope_district(request)
    if selected:
        if allowed is not None and selected not in allowed:
            return []
        return [selected]
    return allowed


def apply_project_scope(qs, request=None, user=None, field="district_id"):
    user = user or getattr(request, "user", None)
    if user and not can_view(user):
        return qs.none()
    ids = district_scope_ids(request, user)
    if ids is None:
        return qs
    if not ids:
        return qs.none()
    return qs.filter(**{f"{field}__in": ids})


def apply_district_scope(qs, request=None, user=None):
    user = user or getattr(request, "user", None)
    if user and not can_view(user):
        return qs.none()
    ids = district_scope_ids(request, user)
    if ids is None:
        return qs
    if not ids:
        return qs.none()
    return qs.filter(pk__in=ids)


def can_access_district(user, district_id) -> bool:
    if not district_id:
        return is_state_level(user)
    allowed = allowed_district_ids(user)
    if allowed is None:
        return True
    return int(district_id) in allowed


def can_view(user) -> bool:
    if is_state_level(user):
        return True
    if not user or not getattr(user, "is_authenticated", False):
        return False
    return bool(ensure_access(user).can_view)


def can_add(user) -> bool:
    if is_state_level(user):
        return True
    if not user or not getattr(user, "is_authenticated", False):
        return False
    return bool(ensure_access(user).can_add)


def can_edit(user) -> bool:
    if is_state_level(user):
        return True
    if not user or not getattr(user, "is_authenticated", False):
        return False
    return bool(ensure_access(user).can_edit)


def can_delete(user) -> bool:
    if is_state_level(user):
        return True
    if not user or not getattr(user, "is_authenticated", False):
        return False
    return bool(ensure_access(user).can_delete)


def _within_days(created, days) -> bool:
    if days is None:
        return True
    days = int(days)
    if days == -1:
        return False
    if not created:
        return False
    if timezone.is_naive(created):
        created = timezone.make_aware(created)
    created_local = timezone.localtime(created)
    if days == 0:
        return created_local.date() == timezone.localdate()
    return timezone.now() <= created + timedelta(days=days)


def owns_record(user, owner_id) -> bool:
    if is_state_level(user):
        return True
    if not user or not owner_id:
        return False
    try:
        return int(owner_id) == int(user.id)
    except (TypeError, ValueError):
        return False


def record_mutation_error(user, operation: str, created=None, owner_id=None):
    allowed = can_edit(user) if operation == "edit" else can_delete(user)
    label = "Edit" if operation == "edit" else "Delete"
    if not allowed:
        return f"{label} access required"
    if is_state_level(user):
        return None
    if not owns_record(user, owner_id):
        return f"You can only {operation} records you created"
    days = ensure_access(user).edit_days if operation == "edit" else ensure_access(user).delete_days
    if days == -1:
        return f"{label} is not allowed"
    if not _within_days(created, days):
        return f"The {operation} window has ended"
    return None


def can_edit_record(user, created=None, owner_id=None) -> bool:
    return record_mutation_error(user, "edit", created, owner_id) is None


def can_delete_record(user, created=None, owner_id=None) -> bool:
    return record_mutation_error(user, "delete", created, owner_id) is None


def has_module(user, module: str) -> bool:
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if module == "access":
        return is_state_level(user)
    if module == "configuration":
        return getattr(user, "role", None) == User.Role.SU
    if is_state_level(user):
        return True
    return module in (ensure_access(user).modules or [])


def effective_modules(user) -> list[str]:
    if is_state_level(user):
        modules = list(DEFAULT_MODULES)
        if getattr(user, "role", None) == User.Role.SU:
            modules.append("configuration")
        modules.append("access")
        return modules
    return [key for key in (ensure_access(user).modules or []) if key in ASSIGNABLE_MODULES]


def serialize_access(user) -> dict:
    from report_gen.models import District

    state = is_state_level(user)
    access = ensure_access(user) if user and getattr(user, "is_authenticated", False) else None
    if state:
        districts = list(District.objects.order_by("name_en").values("id", "name_en"))
        ops = {
            "can_view": True,
            "can_add": True,
            "can_edit": True,
            "can_delete": True,
            "edit_always": True,
            "edit_days": None,
            "delete_always": True,
            "delete_days": None,
        }
        modules = effective_modules(user)
    else:
        districts = (
            list(access.districts.order_by("name_en").values("id", "name_en")) if access else []
        )
        ops = {
            "can_view": bool(access.can_view) if access else False,
            "can_add": bool(access.can_add) if access else False,
            "can_edit": bool(access.can_edit) if access else False,
            "can_delete": bool(access.can_delete) if access else False,
            "edit_always": access.edit_days is None if access else True,
            "edit_days": access.edit_days if access else None,
            "delete_always": access.delete_days is None if access else True,
            "delete_days": access.delete_days if access else None,
        }
        modules = effective_modules(user) if access else []
    return {
        "state_level": state,
        "all_districts": state or bool(access and access.all_districts),
        "districts": [{"id": row["id"], "name": row["name_en"]} for row in districts],
        "modules": modules,
        **ops,
    }


def serialize_access_admin(user) -> dict:
    payload = serialize_access(user)
    access = ensure_access(user)
    payload["assigned_district_ids"] = list(access.districts.values_list("id", flat=True))
    payload["assigned_modules"] = [key for key in (access.modules or []) if key in ASSIGNABLE_MODULES]
    return payload
