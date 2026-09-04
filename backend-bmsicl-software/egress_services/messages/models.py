from django.contrib import admin
from django.db import models

from egress_services.dispatchers import EgressCodes
from utility.models import BaseModel, TimestampAdmin


class Messages(BaseModel):
    id = models.AutoField(primary_key=True, editable=False)

    user_id = models.CharField(blank=True, null=True, max_length=50)
    receiver_addr = models.CharField(blank=False, null=False, max_length=254)

    api_type = models.SmallIntegerField(
        blank=False, null=False, help_text="IN/OUT wrt server."
    )
    message_type = models.CharField(
        blank=False, null=False, max_length=20, help_text="text/image/video etc."
    )
    content = models.CharField(blank=False, null=False, max_length=1000)

    delivery_service_id = models.CharField(
        blank=False, null=False, max_length=15, help_text="Server's Egress ID"
    )
    delivery_service_code = models.CharField(
        blank=False,
        null=False,
        max_length=30,
        help_text="Delivery Service Code",
        default=EgressCodes.WHA,
    )

    status = models.CharField(blank=False, null=False, max_length=50)
    status_msg = models.CharField(
        blank=True,
        null=True,
        max_length=1000,
        help_text="To save any error message if present.",
    )

    def natural_key(self):
        return self.id

    def __str__(self):
        return "{}".format(self.id)

    class Meta:
        db_table = "messages"


class NotificationContent(admin.SimpleListFilter):
    title = "Notification Content"  # Displayed in filter sidebar
    parameter_name = "notification_content"  # URL parameter

    def lookups(self, request, model_admin):
        return (
            ("EXPIRY_REMINDER_BIZ", "EXPIRY_REMINDER_BIZ"),
            ("EXPIRY_REMINDER_PERSONAL", "EXPIRY_REMINDER_PERSONAL"),
            ("EXPIRY_PURGE_BIZ", "EXPIRY_PURGE_BIZ"),
            ("EXPIRY_PURGE_PERS_EVENT", "EXPIRY_PURGE_PERS_EVENT"),
            ("SELFIE_QC_FAIL", "SELFIE_QC_FAIL"),
            ("ALBUM_ADD_EDITOR", "ALBUM_ADD_EDITOR"),
            ("JOIN_BIZ_BY_OWNER", "JOIN_BIZ_BY_OWNER"),
        )

    def queryset(self, request, queryset):
        if not self.value():
            return queryset

        return queryset.filter(content=self.value())


@admin.register(Messages)
class MessagesAdmin(TimestampAdmin):
    list_display = [
        "id",
        "user_id",
        "api_type",
        "message_type",
        "content",
        "delivery_service_code",
        "status",
        "status_msg",
        "created_date",
        "receiver_addr",
        "delivery_service_id",
    ]
    list_filter = [
        NotificationContent,
        "api_type",
        "message_type",
        "delivery_service_code",
        # "receiver_addr", # never show it. too huge.
        "status",
        "created_date",
    ]

    class Meta:
        model = Messages
