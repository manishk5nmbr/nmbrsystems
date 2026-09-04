from django.contrib import admin
from django.db import models


class BaseModel(models.Model):
    created_date = models.DateTimeField(
        auto_now_add=True, help_text="Created timestamp"
    )
    updated_date = models.DateTimeField(
        auto_now=True, help_text="Last updated timestamp"
    )

    # this needs to be well thought before impl
    # created_by = models.ForeignKey(User, on_delete=models.CASCADE)
    # updated_by = models.CharField(max_length=255, blank=True, null=True)
    # is_deleted = models.CharField(max_length=36, blank=False, null=False, default='0')

    class Meta:
        abstract = True


class BaseModelWithLinks(BaseModel):
    publish_date = models.DateTimeField(blank=True, null=True)
    title = models.CharField(max_length=1024)
    description = models.TextField(blank=True, null=True, max_length=4096)
    is_archived = models.BooleanField(default=False)

    class Meta:
        abstract = True

    def __str__(self):
        return self.title


class TimestampAdmin(admin.ModelAdmin):
    """Append created_date / updated_date on changelists and keep them read-only."""

    def _timestamp_fields(self):
        names = {field.name for field in self.model._meta.fields}
        return [name for name in ("created_date", "updated_date") if name in names]

    def get_list_display(self, request):
        display = list(super().get_list_display(request))
        for name in self._timestamp_fields():
            if name not in display:
                display.append(name)
        return display

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        for name in self._timestamp_fields():
            if name not in fields:
                fields.append(name)
        return fields


class BaseAdmin(TimestampAdmin):
    """
    Common admin configuration shared by all models.
    """

    list_display = []
    search_fields = []
    list_filter = []

    def __init__(self, model, admin_site):
        if "list_display" not in type(self).__dict__:
            self.list_display = [field.name for field in model._meta.fields]
        if "search_fields" not in type(self).__dict__:
            self.search_fields = [
                f.name
                for f in model._meta.fields
                if f.get_internal_type() in ["CharField", "TextField"]
            ]
        super().__init__(model, admin_site)
