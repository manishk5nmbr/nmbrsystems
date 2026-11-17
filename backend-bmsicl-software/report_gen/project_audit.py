"""Full-row before update/delete, plus Super User restore.

One rg_project_audits table is used instead of a copy of every live project table.
That keeps a complete original row, survives later column changes, and restore
is a single path. Field-level activity events stay in rg_activity_events.
"""

from __future__ import annotations
from contextvars import ContextVar
from django.db import models
from django.utils import timezone

_current_user: ContextVar = ContextVar("rg_audit_user", default=None)

ACTION_CHOICES = [
    ("create", "Create"),
    ("update", "Update"),
    ("delete", "Delete"),
]    

class ProjectAudit(models.Model):
    label = models.CharField(max_length=200,null=False,blank=False)
    project_id = models.PositiveIntegerField(db_index=True)
    columns = models.TextField(blank=True, null=True)
    old_columns_val = models.TextField(blank=True, null=True)
    new_columns_val = models.TextField(blank=True, null=True)
    action = models.CharField(max_length=20,choices=ACTION_CHOICES,)
    updated_on = models.DateTimeField(null=True, blank=True)
    updated_by = models.ForeignKey(
        "authentication.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rg_projects_audit",
    )

    class Meta:
        db_table = "rg_projects_audit"
        ordering = ["-id"]
        indexes = [
            models.Index(
                fields=["project_id", "-id"],
                name="rg_audit_projects_idx",
            ),
        ]

    def __str__(self):
        return f"{self.project_id} {self.action}"

def set_current_user(user):
    return _current_user.set(user if getattr(user, "is_authenticated", False) else None)


def reset_current_user(token):
    _current_user.reset(token)


def get_current_user():
    return _current_user.get()

def serialize_project_audit(project_audit: ProjectAudit) -> dict:
    updated = project_audit.updated_by
    updated_on = project_audit.updated_on

    formatted_date = (
        timezone.localtime(updated_on).strftime("%d-%m-%Y %H:%M:%S")
        if updated_on
        else None
    )
    return {
        "id": project_audit.id,
        "action": project_audit.action,
        "columns":project_audit.columns,
        "new_columns_val": project_audit.new_columns_val,
        "old_columns_val": project_audit.old_columns_val,
        "updated_by": (
            (updated.get_full_name() or updated.username) if updated else ""
        ),
        "updated_on": formatted_date,
    }