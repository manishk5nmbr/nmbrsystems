"""Template Version Tracking: who created, edited, shared or deleted a saved
Interactive Excel / PPT report (a "template"), and the yearly report on it.

Events go into the existing ``rg_activity_events`` table with
``source = "template"``. One save can write several events (an edit and a
rename together). Rules:

- edit:    the report's settings changed (``preset_signature`` fields).
           Saves by the same person on the same template within 30 minutes
           are one edit session; only the first carries ``session_start``.
- rename:  title / description / deck title changed. Kept in history, not counted.
- share / unshare: ``is_global`` turned on / off. The first share of a template
           counts as "new" when the report is limited to Global templates,
           because every template is created private.
- create / delete.

``meta.is_global`` is the template's Global status when the event happened, so
the Global-only numbers of a past month never change later.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta

from django.db import transaction
from django.db.models.signals import post_delete, post_save, pre_save
from django.utils import timezone

from .audit import get_current_user, snapshot_instance
from .models import (ActivityEvent, ActivitySource, InteractivePreset,
                     PresentationPreset)

logger = logging.getLogger(__name__)

SESSION_GAP = timedelta(minutes=30)
STALE_AFTER = timedelta(days=90)
FIELD = "template"

EXCEL = "excel_template"
PPT = "ppt_template"

# model name -> (entity_type, label, settings fields, name fields)
#
# KEEP IN SYNC: when a new setting is added to InteractivePreset or
# PresentationPreset, add it to the settings fields here (and to
# preset_sharing._SIGNATURE_FIELDS), or changes to it are not counted as edits.
#
# Tracking uses model signals, so bulk queryset ``.update()`` / ``bulk_create``
# on these models is NOT logged. Save rows one by one (``row.save()``).
TEMPLATE_MODELS = {
    "InteractivePreset": (
        EXCEL,
        "Excel",
        ("sheet_by", "columns", "setup_filters"),
        ("title", "description"),
    ),
    "PresentationPreset": (
        PPT,
        "PPT",
        ("template", "setup_filters", "settings"),
        ("title", "description", "deck_title"),
    ),
}
ENTITY_MODEL = {EXCEL: InteractivePreset, PPT: PresentationPreset}
ENTITY_LABEL = {EXCEL: "Excel", PPT: "PPT"}

FIELD_NAMES = {
    "sheet_by": "sheet split",
    "columns": "columns",
    "setup_filters": "filters",
    "template": "slide design",
    "settings": "slide settings",
    "title": "title",
    "description": "description",
    "deck_title": "deck title",
}


class TemplateAction:
    CREATE = "create"
    EDIT = "edit"
    RENAME = "rename"
    SHARE = "share"
    UNSHARE = "unshare"
    DELETE = "delete"


# --------------------------------------------------------------------------
# Comparing two states of a template
# --------------------------------------------------------------------------


def _norm(name, value):
    if name == "settings" and isinstance(value, dict):
        # The deck title lives in settings but is a name, like the report title.
        value = {key: val for key, val in value.items() if key != "title"}
    return json.dumps(value, sort_keys=True, default=str)


def diff_states(model_name: str, before: dict, after: dict):
    """(changed settings fields, changed name fields, global before, global after)."""
    _etype, _label, settings_fields, name_fields = TEMPLATE_MODELS[model_name]
    changed = [
        f for f in settings_fields if _norm(f, before.get(f)) != _norm(f, after.get(f))
    ]
    renamed = [f for f in name_fields if (before.get(f) or "") != (after.get(f) or "")]
    return changed, renamed, bool(before.get("is_global")), bool(after.get("is_global"))


# --------------------------------------------------------------------------
# Writing events
# --------------------------------------------------------------------------


def _actor_id(actor):
    if actor is None:
        return None
    if getattr(actor, "is_authenticated", False):
        return actor.pk
    return actor if isinstance(actor, int) else None


def _is_session_start(entity_type, entity_id, actor_id, at) -> bool:
    previous = (
        ActivityEvent.objects.filter(
            source=ActivitySource.TEMPLATE,
            entity_type=entity_type,
            entity_id=entity_id,
            actor_id=actor_id,
            meta__action=TemplateAction.EDIT,
            created_date__lte=at,
        )
        .order_by("-created_date", "-id")
        .values_list("created_date", flat=True)
        .first()
    )
    return previous is None or at - previous > SESSION_GAP


def _shared_before(entity_type, entity_id) -> bool:
    return ActivityEvent.objects.filter(
        source=ActivitySource.TEMPLATE,
        entity_type=entity_type,
        entity_id=entity_id,
        meta__action=TemplateAction.SHARE,
    ).exists()


def write_event(
    *,
    entity_type,
    entity_id,
    title,
    action,
    actor=None,
    is_global=False,
    at=None,
    old_value="",
    new_value="",
    extra=None,
):
    """Write one template event. ``at`` back-dates it (used by the backfill)."""
    actor_id = _actor_id(actor)
    when = at or timezone.now()
    meta = {"action": action, "is_global": bool(is_global)}
    if action == TemplateAction.EDIT:
        meta["session_start"] = _is_session_start(entity_type, entity_id, actor_id, when)
    if action == TemplateAction.SHARE:
        meta["first_share"] = not _shared_before(entity_type, entity_id)
    meta.update(extra or {})
    event = ActivityEvent.objects.create(
        actor_id=actor_id,
        source=ActivitySource.TEMPLATE,
        entity_type=entity_type,
        entity_id=entity_id,
        entity_label=(title or "")[:500],
        field=FIELD,
        old_value="" if old_value is None else str(old_value),
        new_value="" if new_value is None else str(new_value),
        meta=meta,
    )
    if at is not None:
        # created_date is auto_now_add, so a back-dated event is set afterwards.
        ActivityEvent.objects.filter(pk=event.pk).update(created_date=at)
        event.created_date = at
    return event


def write_change_events(
    model_name, entity_id, before: dict, after: dict, *, actor=None, at=None, extra=None
):
    """Events for one save that turned ``before`` into ``after``. Returns them."""
    entity_type = TEMPLATE_MODELS[model_name][0]
    changed, renamed, was_global, now_global = diff_states(model_name, before, after)
    title = after.get("title") or before.get("title") or ""
    common = {
        "entity_type": entity_type,
        "entity_id": entity_id,
        "title": title,
        "actor": actor,
        "at": at,
    }
    events = []
    if changed:
        events.append(
            write_event(
                action=TemplateAction.EDIT,
                is_global=was_global or now_global,
                extra={**(extra or {}), "changed_fields": changed},
                **common,
            )
        )
    if renamed:
        events.append(
            write_event(
                action=TemplateAction.RENAME,
                is_global=now_global,
                old_value=before.get("title") or "",
                new_value=after.get("title") or "",
                extra={**(extra or {}), "changed_fields": renamed},
                **common,
            )
        )
    if was_global != now_global:
        events.append(
            write_event(
                action=TemplateAction.SHARE if now_global else TemplateAction.UNSHARE,
                is_global=now_global,
                old_value="Global" if was_global else "Personal",
                new_value="Global" if now_global else "Personal",
                extra=extra,
                **common,
            )
        )
    return events


# --------------------------------------------------------------------------
# Live logging (signals)
# --------------------------------------------------------------------------


# Tracking must never break the template save itself. The tables have no
# ATOMIC_REQUESTS, so the template row is already saved when these run: a
# failure here is logged and swallowed, inside a savepoint so a database error
# cannot poison a surrounding transaction (Django admin, restore).


def _on_pre_save(sender, instance, raw=False, **kwargs):
    if raw or sender.__name__ not in TEMPLATE_MODELS or not instance.pk:
        return
    try:
        previous = sender.objects.filter(pk=instance.pk).first()
        instance._template_before = snapshot_instance(previous) if previous else None
    except Exception:  # noqa: BLE001 - tracking is best effort
        instance._template_before = None
        logger.exception("Template tracking: could not read %s #%s", sender.__name__, instance.pk)


def _on_post_save(sender, instance, created, raw=False, **kwargs):
    if raw or sender.__name__ not in TEMPLATE_MODELS:
        return
    try:
        with transaction.atomic():
            _log_save(sender, instance, created)
    except Exception:  # noqa: BLE001 - tracking is best effort
        logger.exception("Template tracking: could not log save of %s #%s", sender.__name__, instance.pk)


def _on_post_delete(sender, instance, **kwargs):
    if sender.__name__ not in TEMPLATE_MODELS:
        return
    try:
        with transaction.atomic():
            _log_delete(sender, instance)
    except Exception:  # noqa: BLE001 - tracking is best effort
        logger.exception("Template tracking: could not log delete of %s #%s", sender.__name__, instance.pk)


def _log_save(sender, instance, created):
    entity_type = TEMPLATE_MODELS[sender.__name__][0]
    actor = get_current_user() or instance.created_by_id
    if created:
        write_event(
            entity_type=entity_type,
            entity_id=instance.pk,
            title=instance.title,
            action=TemplateAction.CREATE,
            actor=actor,
            is_global=instance.is_global,
        )
        return
    before = getattr(instance, "_template_before", None)
    instance._template_before = None
    if before is None:
        return
    write_change_events(
        sender.__name__, instance.pk, before, snapshot_instance(instance), actor=actor
    )


def _log_delete(sender, instance):
    write_event(
        entity_type=TEMPLATE_MODELS[sender.__name__][0],
        entity_id=instance.pk,
        title=instance.title,
        action=TemplateAction.DELETE,
        actor=get_current_user(),
        is_global=instance.is_global,
        # The row is gone, so keep what the report table needs.
        extra={"created_date": instance.created_date.isoformat()},
    )


def connect_template_signals():
    for model in (InteractivePreset, PresentationPreset):
        uid = f"rg_template_activity_{model.__name__}"
        pre_save.connect(_on_pre_save, sender=model, dispatch_uid=uid + "_pre")
        post_save.connect(_on_post_save, sender=model, dispatch_uid=uid + "_post")
        post_delete.connect(_on_post_delete, sender=model, dispatch_uid=uid + "_del")


# --------------------------------------------------------------------------
# The report
# --------------------------------------------------------------------------

MONTH_LABELS = ["Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "Jan", "Feb", "Mar"]


def fy_start_year(day: date) -> int:
    """Financial year (April to March) that ``day`` falls in, by its start year."""
    return day.year if day.month >= 4 else day.year - 1


def fy_label(start_year: int) -> str:
    return f"FY {start_year}–{str(start_year + 1)[-2:]}"


def _fy_bounds(start_year: int):
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime(start_year, 4, 1), tz)
    end = timezone.make_aware(datetime(start_year + 1, 4, 1), tz)
    return start, end


def counted_kind(event: ActivityEvent, global_only: bool):
    """'edit', 'new' or None: how an event counts in the report."""
    meta = event.meta or {}
    action = meta.get("action")
    if global_only and not meta.get("is_global"):
        return None
    if action == TemplateAction.EDIT and meta.get("session_start"):
        return "edit"
    if global_only:
        # Templates start private; becoming Global is when they are new to the team.
        if action == TemplateAction.SHARE and meta.get("first_share"):
            return "new"
        return None
    if action == TemplateAction.CREATE:
        return "new"
    return None


def _fmt_date(value):
    if not value:
        return ""
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if isinstance(value, datetime):
        value = timezone.localtime(value) if timezone.is_aware(value) else value
        return value.strftime("%d/%m/%Y")
    return value.strftime("%d/%m/%Y")


def _fmt_dt(value):
    if not value:
        return ""
    return timezone.localtime(value).strftime("%d/%m/%Y %H:%M")


def _actor_name(user):
    if not user:
        return ""
    return user.get_full_name() or user.username


def _template_events():
    return ActivityEvent.objects.filter(
        source=ActivitySource.TEMPLATE, entity_type__in=(EXCEL, PPT)
    ).select_related("actor")


def tracking_since():
    first = _template_events().order_by("created_date").values_list(
        "created_date", flat=True
    ).first()
    return timezone.localtime(first) if first else None


def build_report(*, start_year=None, global_only=True, kind=""):
    """Everything the Template Version Tracking page shows for one financial year."""
    today = timezone.localdate()
    start_year = start_year or fy_start_year(today)
    fy_start, fy_end = _fy_bounds(start_year)
    since = tracking_since()
    kinds = {"excel": (EXCEL,), "ppt": (PPT,)}.get(kind, (EXCEL, PPT))

    events = list(
        _template_events()
        .filter(created_date__gte=fy_start, created_date__lt=fy_end)
        .order_by("created_date", "id")
    )
    totals = {
        etype: {"total": 0, "edits": 0, "new": 0} for etype in (EXCEL, PPT)
    }
    months = [{"excel": 0, "ppt": 0} for _ in range(12)]
    per_template = {}
    per_member = {}

    for event in events:
        counted = counted_kind(event, global_only)
        if counted is None:
            continue
        etype = event.entity_type
        local = timezone.localtime(event.created_date)
        bucket = (local.month - 4) % 12
        key = "excel" if etype == EXCEL else "ppt"
        months[bucket][key] += 1
        totals[etype]["total"] += 1
        totals[etype]["edits" if counted == "edit" else "new"] += 1

        row = per_template.setdefault(
            (etype, event.entity_id), {"edits": 0, "new": 0, "last": None, "by": None}
        )
        row["edits" if counted == "edit" else "new"] += 1
        row["last"] = event.created_date
        row["by"] = event.actor

        if event.actor_id:
            member = per_member.setdefault(
                event.actor_id,
                {"name": _actor_name(event.actor), "excel": 0, "ppt": 0, "new": 0, "last": None},
            )
            if counted == "new":
                member["new"] += 1
            else:
                member[key] += 1
            member["last"] = event.created_date

    templates = _template_rows(per_template, kinds)
    members = sorted(
        (
            {
                "id": actor_id,
                "name": m["name"],
                "excel_edits": m["excel"],
                "ppt_edits": m["ppt"],
                "new": m["new"],
                "total": m["excel"] + m["ppt"] + m["new"],
                "last_active": _fmt_date(m["last"]),
            }
            for actor_id, m in per_member.items()
        ),
        key=lambda m: (-m["total"], m["name"].lower()),
    )
    grand = sum(t["total"] for t in totals.values())
    for member in members:
        member["share_pct"] = round(member["total"] * 100 / grand) if grand else 0

    month_rows = []
    for index, label in enumerate(MONTH_LABELS):
        year = start_year if index < 9 else start_year + 1
        month = index + 4 if index < 9 else index - 8
        first_day = date(year, month, 1)
        next_first = date(year + (month == 12), month % 12 + 1, 1)
        month_rows.append(
            {
                "label": label,
                "year": year,
                "month": month,
                "excel": months[index]["excel"],
                "ppt": months[index]["ppt"],
                "total": months[index]["excel"] + months[index]["ppt"],
                "no_history": since is None or next_first <= since.date().replace(day=1),
                "future": first_day > today,
                "to_date": first_day <= today < next_first,
            }
        )

    return {
        "fy": start_year,
        "fy_label": fy_label(start_year),
        "fy_options": _fy_options(since, today),
        "scope": "global" if global_only else "all",
        "kind": kind or "all",
        "tracking_since": _fmt_date(since),
        "totals": {
            "total": grand,
            "edits": sum(t["edits"] for t in totals.values()),
            "new": sum(t["new"] for t in totals.values()),
            "excel": totals[EXCEL],
            "ppt": totals[PPT],
        },
        "touched": len(per_template),
        "global_count": _global_count(),
        "stale_count": _stale_count(today),
        "months": month_rows,
        "templates": templates,
        "members": members,
    }


def _fy_options(since, today):
    first = fy_start_year(since.date()) if since else fy_start_year(today)
    last = fy_start_year(today)
    return [{"value": y, "label": fy_label(y)} for y in range(last, first - 1, -1)]


def _global_count():
    return (
        InteractivePreset.objects.filter(is_global=True).count()
        + PresentationPreset.objects.filter(is_global=True).count()
    )


def _stale_count(today):
    """Global templates with no counted change in the last 90 days."""
    cutoff = timezone.now() - STALE_AFTER
    recent = set(
        _template_events()
        .filter(
            created_date__gte=cutoff,
            meta__action__in=[TemplateAction.CREATE, TemplateAction.EDIT, TemplateAction.SHARE],
        )
        .values_list("entity_type", "entity_id")
    )
    count = 0
    for etype, model in ENTITY_MODEL.items():
        for pk, created in model.objects.filter(is_global=True).values_list("pk", "created_date"):
            if (etype, pk) not in recent and created < cutoff:
                count += 1
    return count


def _template_rows(per_template, kinds):
    rows = []
    live = {}
    for etype, model in ENTITY_MODEL.items():
        ids = [pk for (t, pk) in per_template if t == etype]
        live[etype] = {row.pk: row for row in model.objects.filter(pk__in=ids)}
    deleted = _deleted_info([key for key in per_template if key[1] not in live[key[0]]])
    for (etype, pk), stats in per_template.items():
        if etype not in kinds:
            continue
        row = live[etype].get(pk)
        if row is not None:
            name, created = row.title, row.created_date
            status = "Global" if row.is_global else "Personal"
        else:
            info = deleted.get((etype, pk), {})
            name, created, status = info.get("title", ""), info.get("created"), "Deleted"
        rows.append(
            {
                "id": pk,
                "entity_type": etype,
                "type": ENTITY_LABEL[etype],
                "name": name,
                "edits": stats["edits"],
                "new": stats["new"],
                "created_on": _fmt_date(created),
                "last_updated": _fmt_date(stats["last"]),
                "last_updated_by": _actor_name(stats["by"]),
                "status": status,
            }
        )
    rows.sort(key=lambda r: (-r["edits"], -r["new"], r["name"].lower()))
    return rows


def _deleted_info(keys):
    info = {}
    if not keys:
        return info
    wanted = set(keys)
    for event in _template_events().filter(meta__action=TemplateAction.DELETE):
        key = (event.entity_type, event.entity_id)
        if key in wanted:
            info[key] = {
                "title": event.entity_label,
                "created": (event.meta or {}).get("created_date"),
            }
    for event in _template_events().filter(meta__action=TemplateAction.CREATE):
        key = (event.entity_type, event.entity_id)
        if key in wanted and key not in info:
            info[key] = {"title": event.entity_label, "created": event.created_date}
    return info


ACTION_LABELS = {
    TemplateAction.CREATE: "Created",
    TemplateAction.EDIT: "Edited",
    TemplateAction.RENAME: "Renamed",
    TemplateAction.SHARE: "Shared to Global",
    TemplateAction.UNSHARE: "Made personal",
    TemplateAction.DELETE: "Deleted",
}


def template_history(entity_type, entity_id, *, global_only=True):
    """Every event of one template, newest first, with whether it counts."""
    events = _template_events().filter(entity_type=entity_type, entity_id=entity_id).order_by(
        "-created_date", "-id"
    )
    items = []
    for event in events:
        meta = event.meta or {}
        action = meta.get("action")
        fields = [FIELD_NAMES.get(f, f) for f in meta.get("changed_fields") or []]
        if action == TemplateAction.EDIT:
            detail = "Changed: " + ", ".join(fields)
        elif action == TemplateAction.RENAME:
            detail = (
                f"“{event.old_value}” → “{event.new_value}”"
                if event.old_value != event.new_value
                else "Changed: " + ", ".join(fields)
            )
        elif action in (TemplateAction.SHARE, TemplateAction.UNSHARE):
            detail = f"{event.old_value} → {event.new_value}"
        elif action == TemplateAction.CREATE:
            detail = f"New {ENTITY_LABEL.get(entity_type, '')} template"
        else:
            detail = "Template removed"
        counted = counted_kind(event, global_only)
        items.append(
            {
                "id": event.id,
                "action": action,
                "label": ACTION_LABELS.get(action, action or ""),
                "detail": detail,
                "when": _fmt_dt(event.created_date),
                "who": _actor_name(event.actor),
                "counted": counted is not None,
                "same_session": action == TemplateAction.EDIT and not meta.get("session_start"),
            }
        )
    return items
