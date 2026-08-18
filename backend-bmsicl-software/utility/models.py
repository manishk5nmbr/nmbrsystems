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


class BaseModelWithLinks(models.Model):
    created_date = models.DateTimeField(auto_now_add=True, help_text="Created timestamp")
    updated_date = models.DateTimeField(auto_now=True, help_text="Last updated timestamp")

    publish_date = models.DateTimeField(blank=True, null=True)
    title = models.CharField(max_length=1024)
    description = models.TextField(blank=True, null=True, max_length=4096)
    is_archived = models.BooleanField(default=False)

    class Meta:
        abstract = True

    def __str__(self):
        return self.title


class BaseAdmin(admin.ModelAdmin):
    """
    Common admin configuration shared by all models.
    """
    list_display = []
    search_fields = []
    list_filter = ['is_archived']

    def __init__(self, model, admin_site):
        # Dynamically populate list_display for all fields
        self.list_display = [field.name for field in model._meta.fields]
        # Optional: dynamically include all Char/Text fields for search
        self.search_fields = [
            f.name for f in model._meta.fields
            if f.get_internal_type() in ['CharField', 'TextField']
        ]
        super().__init__(model, admin_site)
