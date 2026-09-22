"""Authenticated file streaming. Storage paths never go in the browser."""

from pathlib import Path
from urllib.parse import quote

from django.apps import apps
from django.core import signing
from django.db.models.fields.files import FileField
from django.http import FileResponse, JsonResponse
from django.urls import reverse

SALT = "rg-stored-file"


def file_token(instance, field_name: str) -> str:
    return signing.dumps(
        {
            "app": instance._meta.app_label,
            "model": instance._meta.model_name,
            "pk": instance.pk,
            "field": field_name,
        },
        salt=SALT,
        compress=True,
    )


def stored_file_present(field) -> bool:
    """True only when the FileField name points at a file that exists on storage."""
    if not field:
        return False
    try:
        name = field.name
    except ValueError:
        return False
    if not name:
        return False
    try:
        return bool(field.storage.exists(name))
    except (OSError, ValueError):
        return False


def stored_file_url(request, field, *, require_present: bool = False) -> str:
    if not field:
        return ""
    try:
        if not field.name:
            return ""
    except ValueError:
        return ""
    if require_present and not stored_file_present(field):
        return ""
    instance = getattr(field, "instance", None)
    field_name = getattr(getattr(field, "field", None), "name", "")
    if not instance or not getattr(instance, "pk", None) or not field_name:
        return ""
    return stored_file_url_for(request, instance, field_name)


def stored_file_url_for(request, instance, field_name: str) -> str:
    if not instance or not getattr(instance, "pk", None) or not field_name:
        return ""
    token = quote(file_token(instance, field_name), safe="")
    return f"{reverse('report_gen:stored_file')}?t={token}"


def load_token(token: str) -> dict:
    return signing.loads(token, salt=SALT)


def display_name_for(instance, field_name: str, stored) -> str:
    for attr in (f"{field_name}_name", "original_name"):
        value = getattr(instance, attr, "") or ""
        if value:
            return Path(str(value)).name
    try:
        return Path(stored.name).name
    except ValueError:
        return "file"


def _project_of(instance):
    pid = getattr(instance, "project_id", None)
    if pid:
        return getattr(instance, "project", None)
    for rel in ("progress", "progression"):
        parent = getattr(instance, rel, None)
        if parent is None:
            continue
        if getattr(parent, "project_id", None):
            return getattr(parent, "project", None)
    return None


def user_can_read(user, instance) -> bool:
    from authentication.access import can_access_district, can_view

    if not can_view(user):
        return False
    project = _project_of(instance)
    if project is not None:
        return can_access_district(user, getattr(project, "district_id", None))
    return True


def resolve_stored_file(user, token: str):
    try:
        payload = load_token(token)
    except signing.BadSignature as exc:
        raise ValueError("Invalid file link") from exc
    try:
        model = apps.get_model(payload["app"], payload["model"])
    except LookupError as exc:
        raise ValueError("Unknown file") from exc
    field_name = str(payload.get("field") or "")
    try:
        field = model._meta.get_field(field_name)
    except Exception as exc:
        raise ValueError("Unknown file") from exc
    if not isinstance(field, FileField):
        raise ValueError("Unknown file")
    instance = model.objects.filter(pk=payload.get("pk")).first()
    if not instance:
        raise ValueError("File not found")
    if not user_can_read(user, instance):
        raise PermissionError("Not allowed")
    stored = getattr(instance, field_name, None)
    if not stored:
        raise ValueError("File not found")
    return instance, field_name, stored


def _safe_filename(name: str) -> str:
    cleaned = "".join(ch for ch in str(name) if ch not in '"\\\r\n')[:180].strip()
    return cleaned or "file"


def file_response(instance, field_name, stored):
    from django.conf import settings

    name = _safe_filename(display_name_for(instance, field_name, stored))
    handle = None
    try:
        handle = stored.open("rb")
    except (FileNotFoundError, OSError):
        disk = Path(settings.MEDIA_ROOT) / str(getattr(stored, "name", "") or "")
        if disk.is_file():
            handle = disk.open("rb")
        else:
            raise ValueError("File not found")
    response = FileResponse(
        handle,
        as_attachment=False,
        filename=name,
    )
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    response["Content-Disposition"] = (
        f"inline; filename=\"{name}\"; filename*=UTF-8''{quote(name)}"
    )
    return response


def error_response(message: str, status: int):
    return JsonResponse({"error": message}, status=status)
