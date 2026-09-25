"""Full-row snapshots before update/delete, plus Super User restore.

One rg_record_audits table is used instead of a copy of every live table.
That keeps a complete original row, survives later column changes, and restore
is a single path. Field-level activity events stay in rg_activity_events.
"""

from __future__ import annotations

from contextvars import ContextVar
from datetime import date, datetime
from decimal import Decimal

from django.db import models
from django.db.models.signals import pre_delete, pre_save
from django.utils import timezone

_current_user: ContextVar = ContextVar("rg_audit_user", default=None)
_capturing: ContextVar = ContextVar("rg_audit_capturing", default=False)

SKIP_AUDIT_MODELS = {
    "RecordAudit",
    "ActivityEvent",
    "ImportBatch",
    "ImportIssue",
    "ReportRun",
    "ReportColumnLayout",
}


class RecordAuditAction(models.TextChoices):
    UPDATE = "update", "Update"
    DELETE = "delete", "Delete"


class RecordAudit(models.Model):
    table_name = models.CharField(max_length=80, db_index=True)
    model_label = models.CharField(max_length=80)
    record_id = models.PositiveIntegerField(db_index=True)
    action = models.CharField(max_length=16, choices=RecordAuditAction.choices)
    snapshot = models.JSONField(default=dict)
    actor = models.ForeignKey(
        "authentication.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rg_record_audits",
    )
    created_on = models.DateTimeField(auto_now_add=True)
    restored_on = models.DateTimeField(null=True, blank=True)
    restored_by = models.ForeignKey(
        "authentication.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rg_record_restores",
    )

    class Meta:
        db_table = "rg_record_audits"
        ordering = ["-id"]
        indexes = [
            models.Index(
                fields=["table_name", "record_id", "-id"],
                name="rg_audit_record_idx",
            ),
        ]

    def __str__(self):
        return f"{self.table_name}#{self.record_id} {self.action}"


def set_current_user(user):
    return _current_user.set(user if getattr(user, "is_authenticated", False) else None)


def reset_current_user(token):
    _current_user.reset(token)


def get_current_user():
    return _current_user.get()


def stamp_user_fields(instance):
    user = get_current_user()
    if not user:
        return
    if hasattr(instance, "created_by_id") and not instance.created_by_id:
        instance.created_by = user
    if hasattr(instance, "updated_by_id"):
        instance.updated_by = user


def snapshot_instance(instance) -> dict:
    data = {}
    for field in instance._meta.concrete_fields:
        raw = getattr(instance, field.attname)
        data[field.attname] = _json_safe(raw)
    return data


def _json_safe(value):
    if value is None:
        return None
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if hasattr(value, "name") and not isinstance(value, (str, bytes)):
        return value.name or ""
    return value


def write_audit(instance, action: str):
    if _capturing.get():
        return None
    token = _capturing.set(True)
    try:
        return RecordAudit.objects.create(
            table_name=instance._meta.db_table,
            model_label=instance._meta.label_lower,
            record_id=instance.pk,
            action=action,
            snapshot=snapshot_instance(instance),
            actor=get_current_user(),
        )
    finally:
        _capturing.reset(token)


def should_audit(sender) -> bool:
    if sender._meta.app_label != "report_gen":
        return False
    if sender._meta.proxy or sender._meta.abstract:
        return False
    return sender.__name__ not in SKIP_AUDIT_MODELS


def _on_pre_save(sender, instance, **kwargs):
    if not should_audit(sender) or getattr(instance, "_skip_audit", False):
        return
    if not instance.pk:
        return
    try:
        previous = sender.objects.get(pk=instance.pk)
    except sender.DoesNotExist:
        return
    write_audit(previous, RecordAuditAction.UPDATE)


def _on_pre_delete(sender, instance, **kwargs):
    if not should_audit(sender) or getattr(instance, "_skip_audit", False):
        return
    if not instance.pk:
        return
    write_audit(instance, RecordAuditAction.DELETE)


def connect_audit_signals():
    pre_save.connect(_on_pre_save, dispatch_uid="rg_record_audit_pre_save")
    pre_delete.connect(_on_pre_delete, dispatch_uid="rg_record_audit_pre_delete")


def apply_snapshot(instance, snapshot: dict):
    from django.db.models.fields.files import FileField

    for field in instance._meta.concrete_fields:
        if field.primary_key or field.attname not in snapshot:
            continue
        value = snapshot[field.attname]
        if isinstance(field, FileField):
            setattr(instance, field.attname, value or "")
            continue
        if value in (None, ""):
            setattr(instance, field.attname, None if field.null else value)
            continue
        setattr(instance, field.attname, value)


def restore_audit(audit: RecordAudit, actor=None):
    from django.apps import apps

    from .activity import record_activity
    from .models import ActivitySource

    try:
        model = apps.get_model(audit.model_label)
    except LookupError:
        raise ValueError(
            f"{audit.table_name} no longer exists; this snapshot is kept for reference only"
        )
    snapshot = audit.snapshot or {}
    existing = model.objects.filter(pk=audit.record_id).first()
    token = _capturing.set(True)
    try:
        if existing:
            write_audit(existing, RecordAuditAction.UPDATE)
            apply_snapshot(existing, snapshot)
            existing._skip_audit = True
            existing.save()
            restored = existing
        else:
            restored = model(pk=audit.record_id)
            apply_snapshot(restored, snapshot)
            restored._skip_audit = True
            restored.save()
    finally:
        _capturing.reset(token)

    audit.restored_on = timezone.now()
    audit.restored_by = actor if getattr(actor, "is_authenticated", False) else None
    audit.save(update_fields=["restored_on", "restored_by"])
    record_activity(
        actor=actor,
        source=ActivitySource.UNDO,
        entity_type=audit.table_name,
        entity_id=audit.record_id,
        entity_label=audit.model_label,
        field="",
        old_value=audit.action,
        new_value="restored",
        meta={"action": "restore", "audit_id": audit.id},
    )
    return restored


def serialize_audit(audit: RecordAudit) -> dict:
    actor = audit.actor
    restored_by = audit.restored_by
    return {
        "id": audit.id,
        "table_name": audit.table_name,
        "model_label": audit.model_label,
        "record_id": audit.record_id,
        "action": audit.action,
        "snapshot": audit.snapshot,
        "actor_id": audit.actor_id,
        "actor_name": (actor.get_full_name() or actor.username) if actor else "",
        "created_on": audit.created_on.isoformat() if audit.created_on else None,
        "restored_on": audit.restored_on.isoformat() if audit.restored_on else None,
        "restored_by_id": audit.restored_by_id,
        "restored_by_name": (
            (restored_by.get_full_name() or restored_by.username) if restored_by else ""
        ),
    }

