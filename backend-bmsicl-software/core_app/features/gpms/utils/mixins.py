from django.conf import settings
from django.db import models

from utility.models import BaseModel


class ActiveModel(BaseModel):
    is_active = models.BooleanField(default=True)

    class Meta:
        abstract = True


class UserAuditModel(ActiveModel):
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="%(class)s_created",
    )

    class Meta:
        abstract = True


class SubmittableModel(UserAuditModel):
    status = models.CharField(max_length=30, default="draft")
    submitted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        abstract = True
