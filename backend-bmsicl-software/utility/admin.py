from django.contrib import admin
from django.db.migrations.recorder import MigrationRecorder


@admin.register(MigrationRecorder.Migration)
class MigrationAdmin(admin.ModelAdmin):
    list_display = ["app", "name", "applied"]
