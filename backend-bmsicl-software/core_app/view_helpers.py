import json
from datetime import date, datetime
from decimal import Decimal

from django.http import JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime


def method_not_allowed():
    return JsonResponse({"error": "Invalid request method"}, status=405)


def parse_request_body(request):
    if request.content_type and "application/json" in request.content_type:
        try:
            return json.loads(request.body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return None
    return request.POST


def serialize_datetime(value):
    if value is None:
        return None
    if timezone.is_naive(value):
        value = timezone.make_aware(value)
    return value.isoformat()


DISPLAY_DATE_FORMAT = "%d/%m/%Y"
DISPLAY_DATETIME_FORMAT = "%d/%m/%Y %H:%M"
_DATE_PARSE_FORMATS = (
    "%d/%m/%Y",
    "%Y-%m-%d",
    "%d-%m-%Y",
    "%d.%m.%Y",
    "%d/%m/%y",
    "%d-%m-%y",
)


def serialize_date(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        value = value.date()
    return value.strftime(DISPLAY_DATE_FORMAT)


def serialize_decimal(value):
    if value is None:
        return None
    return str(value)


def parse_bool(value, default=None):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).lower() in ["true", "1", "yes"]


def parse_decimal(value):
    if value in (None, ""):
        return None
    return Decimal(str(value))


def parse_int(value):
    if value in (None, ""):
        return None
    return int(value)


def aware_datetime(value):
    if value is None:
        return None
    if isinstance(value, str):
        parsed = parse_datetime(value)
        if parsed is None:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        value = parsed
    if timezone.is_naive(value):
        value = timezone.make_aware(value)
    return value


def parse_date_value(value):
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    for fmt in _DATE_PARSE_FORMATS:
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue
    parsed = parse_date(text)
    if parsed:
        return parsed
    return datetime.fromisoformat(text).date()


def base_timestamps(obj):
    return {
        "created_date": serialize_datetime(obj.created_date),
        "updated_date": serialize_datetime(obj.updated_date),
    }


def active_model_fields(obj):
    data = base_timestamps(obj)
    data.update({"id": obj.id, "is_active": obj.is_active})
    return data
