# The preview used to add the sheet-by column (and District for child sheets) on its
# own. It now shows only the saved columns, so saved reports list them explicitly and
# keep the same output. They go last, where the preview used to put them.

from django.db import migrations

CHILD_SHEET_KEYS = {"block", "constituency", "subdivision", "panchayat"}


def _forced_keys(sheet_by):
    if not sheet_by:
        return []
    return [sheet_by, "district"] if sheet_by in CHILD_SHEET_KEYS else [sheet_by]


def _with_keys(columns, keys):
    current = list(columns) if isinstance(columns, list) else []
    return current + [key for key in keys if key not in current]


def add_sheet_columns(apps, schema_editor):
    InteractivePreset = apps.get_model("report_gen", "InteractivePreset")
    ReportColumnLayout = apps.get_model("report_gen", "ReportColumnLayout")
    for preset in InteractivePreset.objects.exclude(sheet_by=""):
        keys = _forced_keys(preset.sheet_by)
        columns = _with_keys(preset.columns, keys)
        if columns != preset.columns:
            preset.columns = columns
            preset.save(update_fields=["columns"])
        # A saved layout overrides the report's own column list when it is opened.
        layouts = ReportColumnLayout.objects.filter(code=f"interactive-preset-{preset.id}")
        for layout in layouts:
            if not layout.column_keys:
                continue
            layout.column_keys = _with_keys(layout.column_keys, keys)
            layout.hidden_keys = [key for key in layout.hidden_keys or [] if key not in keys]
            layout.save(update_fields=["column_keys", "hidden_keys"])


class Migration(migrations.Migration):

    dependencies = [
        ("report_gen", "0079_project_status_eight"),
    ]

    operations = [
        # Not reversible: an added column cannot be told apart from one saved by a user.
        migrations.RunPython(add_sheet_columns, migrations.RunPython.noop),
    ]
