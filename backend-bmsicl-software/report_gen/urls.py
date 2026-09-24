from django.urls import path

from . import master_crud, master_grid, views

app_name = "report_gen"

urlpatterns = [
    path("stored-file/", views.stored_file, name="stored_file"),
    path("stored-file/<path:token>/", views.stored_file, name="stored_file_legacy"),
    path("definitions/", views.definitions, name="definitions"),
    path("stats/", views.stats, name="stats"),
    path("progress/", views.progress_overview, name="progress_overview"),
    path("financial/", views.financial_overview, name="financial_overview"),
    path("financial-reports/", views.financial_reports, name="financial_reports"),
    path(
        "financial-reports/<int:report_id>/",
        views.financial_report_item,
        name="financial_report_item",
    ),
    path(
        "financial-reports/<int:report_id>/delete/",
        views.financial_report_delete,
        name="financial_report_delete",
    ),
    path("financial-forecasts/", views.financial_forecasts, name="financial_forecasts"),
    path(
        "financial-forecasts/<int:forecast_id>/",
        views.financial_forecast_item,
        name="financial_forecast_item",
    ),
    path(
        "financial-forecasts/<int:forecast_id>/delete/",
        views.financial_forecast_delete,
        name="financial_forecast_delete",
    ),
    path("seed/", views.seed, name="seed"),
    path("names/official-geo/", views.official_geo, name="official_geo"),
    path(
        "names/agencies/<int:pk>/status-events/",
        views.agency_status_events,
        name="agency_status_events",
    ),
    path("names/<str:kind>/", views.names_collection, name="names_collection"),
    path(
        "names/<str:kind>/delete-unused/",
        views.names_unused_delete,
        name="names_unused_delete",
    ),
    path(
        "names/<str:kind>/<int:pk>/delete/",
        views.names_item_delete,
        name="names_item_delete",
    ),
    path("names/<str:kind>/<int:pk>/", views.names_item, name="names_item"),
    path("districts/", views.district_summary, name="district_summary"),
    path("filters/", views.filter_options, name="filter_options"),
    path("projects/", views.project_list, name="project_list"),
    path(
        "project-master/",
        master_grid.project_master_list,
        name="project_master_list",
    ),
    path(
        "project-master/create/",
        master_crud.project_master_create,
        name="project_master_create",
    ),
    path(
        "project-master/<int:project_id>/",
        master_crud.project_master_update,
        name="project_master_update",
    ),
    path(
        "project-master/<int:project_id>/delete/",
        master_crud.project_master_delete,
        name="project_master_delete",
    ),
    path("projects/create/", views.project_create, name="project_create"),
    path(
        "projects/<int:project_id>/delete/",
        views.project_delete,
        name="project_delete",
    ),
    path(
        "projects/<int:project_id>/loa-file/",
        views.project_loa_file,
        name="project_loa_file",
    ),
    path(
        "projects/<int:project_id>/loa-file/delete/",
        views.project_loa_file_delete,
        name="project_loa_file_delete",
    ),
    path("projects/facets/", views.project_facets, name="project_facets"),
    path("projects/export/", views.project_export, name="project_export"),
    path(
        "projects/<int:project_id>/progressions/",
        views.project_progressions,
        name="project_progressions",
    ),
    path(
        "projects/<int:project_id>/financial-reports/",
        views.project_financial_reports,
        name="project_financial_reports",
    ),
    path(
        "projects/<int:project_id>/financial-forecasts/",
        views.project_financial_forecasts,
        name="project_financial_forecasts",
    ),
    path(
        "projects/<int:project_id>/progressions/<int:progression_id>/",
        views.project_progression_item,
        name="project_progression_item",
    ),
    path(
        "projects/<int:project_id>/progressions/<int:progression_id>/delete/",
        views.project_progression_delete,
        name="project_progression_delete",
    ),
    path(
        "projects/<int:project_id>/progressions/<int:progression_id>/photos/",
        views.project_progression_photos,
        name="project_progression_photos",
    ),
    path(
        "projects/<int:project_id>/progressions/<int:progression_id>/photos/<int:photo_id>/delete/",
        views.project_progression_photo_delete,
        name="project_progression_photo_delete",
    ),
    path(
        "projects/<int:project_id>/progressions/<int:progression_id>/files/",
        views.project_progression_files,
        name="project_progression_files",
    ),
    path(
        "projects/<int:project_id>/progressions/<int:progression_id>/files/<int:file_id>/delete/",
        views.project_progression_file_delete,
        name="project_progression_file_delete",
    ),
    path(
        "projects/<int:project_id>/lifecycle/",
        views.project_lifecycle_bundle,
        name="project_lifecycle_bundle",
    ),
    path(
        "projects/<int:project_id>/lifecycle/<slug:kind>/reuse-options/",
        views.project_lifecycle_reuse_options,
        name="project_lifecycle_reuse_options",
    ),
    path(
        "projects/<int:project_id>/lifecycle/<slug:kind>/",
        views.project_lifecycle_collection,
        name="project_lifecycle_collection",
    ),
    path(
        "projects/<int:project_id>/lifecycle/physical-progress/<int:row_id>/photos/",
        views.physical_progress_photos,
        name="physical_progress_photos",
    ),
    path(
        "projects/<int:project_id>/lifecycle/physical-progress/<int:row_id>/photos/<int:photo_id>/delete/",
        views.physical_progress_photo_delete,
        name="physical_progress_photo_delete",
    ),
    path(
        "projects/<int:project_id>/lifecycle/project-events/<int:row_id>/images/",
        views.project_event_images,
        name="project_event_images",
    ),
    path(
        "projects/<int:project_id>/lifecycle/project-events/<int:row_id>/images/<int:image_id>/delete/",
        views.project_event_image_delete,
        name="project_event_image_delete",
    ),
    path(
        "projects/<int:project_id>/lifecycle/<slug:kind>/<int:row_id>/delete/",
        views.project_lifecycle_delete,
        name="project_lifecycle_delete",
    ),
    path(
        "projects/<int:project_id>/lifecycle/<slug:kind>/<int:row_id>/",
        views.project_lifecycle_item,
        name="project_lifecycle_item",
    ),
    path("projects/<int:project_id>/", views.project_update, name="project_update"),
    path("activity/", views.activity_list, name="activity_list"),
    path("activity/<int:event_id>/undo/", views.activity_undo, name="activity_undo"),
    path("audits/", views.record_audit_list, name="record_audit_list"),
    path(
        "audits/<int:audit_id>/restore/",
        views.record_audit_restore,
        name="record_audit_restore",
    ),
    path("ingest/", views.ingest_upload, name="ingest_upload"),
    path("ingest/template/", views.ingest_template, name="ingest_template"),
    path("ingest/clear/", views.ingest_clear, name="ingest_clear"),
    path("cleanup/", views.cleanup_profile, name="cleanup_profile"),
    path("cleanup/merge/", views.cleanup_merge, name="cleanup_merge"),
    path(
        "ingest/<int:batch_id>/file/", views.ingest_file, name="ingest_file"
    ),
    path(
        "ingest/<int:batch_id>/", views.ingest_batch_detail, name="ingest_batch_detail"
    ),
    path("ingest/<int:batch_id>/map/", views.ingest_remap, name="ingest_remap"),
    path("ingest/<int:batch_id>/apply/", views.ingest_apply, name="ingest_apply"),
    path("preview/<str:code>/", views.report_preview, name="report_preview"),
    path("preview/<str:code>/export/", views.preview_export, name="preview_export"),
    path("interactive/", views.interactive_meta_view, name="interactive_meta"),
    path(
        "interactive/setup/",
        views.interactive_setup,
        name="interactive_setup",
    ),
    path(
        "interactive/preview/",
        views.interactive_preview,
        name="interactive_preview",
    ),
    path(
        "interactive/export/",
        views.interactive_export,
        name="interactive_export",
    ),
    path(
        "interactive/presets/",
        views.interactive_presets,
        name="interactive_presets",
    ),
    path(
        "interactive/presets/<int:preset_id>/",
        views.interactive_preset_item,
        name="interactive_preset_item",
    ),
    path(
        "interactive/presets/<int:preset_id>/delete/",
        views.interactive_preset_delete,
        name="interactive_preset_delete",
    ),
    path("presentations/", views.presentations_meta_view, name="presentations_meta"),
    path(
        "presentations/setup/",
        views.presentations_setup,
        name="presentations_setup",
    ),
    path(
        "presentations/photos/",
        views.presentations_photos,
        name="presentations_photos",
    ),
    path(
        "presentations/preview/",
        views.presentations_preview,
        name="presentations_preview",
    ),
    path(
        "presentations/export/",
        views.presentations_export,
        name="presentations_export",
    ),
    path(
        "presentations/presets/",
        views.presentations_presets,
        name="presentations_presets",
    ),
    path(
        "presentations/presets/<int:preset_id>/",
        views.presentations_preset_item,
        name="presentations_preset_item",
    ),
    path(
        "presentations/presets/<int:preset_id>/delete/",
        views.presentations_preset_delete,
        name="presentations_preset_delete",
    ),
    path("column-layouts/", views.column_layouts, name="column_layouts"),
    path(
        "column-layouts/<str:code>/",
        views.column_layout_item,
        name="column_layout_item",
    ),
    path("software-settings/", views.software_settings, name="software_settings"),
    path("agency-types/", views.agency_types, name="agency_types"),
    path(
        "agency-types/<int:pk>/",
        views.agency_type_item,
        name="agency_type_item",
    ),
    path(
        "agency-types/<int:pk>/delete/",
        views.agency_type_delete,
        name="agency_type_delete",
    ),
    path("consultant-types/", views.consultant_types, name="consultant_types"),
    path(
        "consultant-types/<int:pk>/",
        views.consultant_type_item,
        name="consultant_type_item",
    ),
    path(
        "consultant-types/<int:pk>/delete/",
        views.consultant_type_delete,
        name="consultant_type_delete",
    ),
    path("event-types/", views.event_types, name="event_types"),
    path(
        "event-types/<int:pk>/",
        views.event_type_item,
        name="event_type_item",
    ),
    path(
        "event-types/<int:pk>/delete/",
        views.event_type_delete,
        name="event_type_delete",
    ),
    path("fact-types/", views.fact_types, name="fact_types"),
    path("fact-types/<int:pk>/", views.fact_type_item, name="fact_type_item"),
    path(
        "fact-types/<int:pk>/delete/",
        views.fact_type_delete,
        name="fact_type_delete",
    ),
    path("units/", views.units, name="units"),
    path("units/<int:pk>/", views.unit_item, name="unit_item"),
    path("units/<int:pk>/delete/", views.unit_delete, name="unit_delete"),
    path(
        "issue-categories/",
        views.issue_categories,
        name="issue_categories",
    ),
    path(
        "issue-categories/<int:pk>/",
        views.issue_category_item,
        name="issue_category_item",
    ),
    path(
        "issue-categories/<int:pk>/delete/",
        views.issue_category_delete,
        name="issue_category_delete",
    ),
    path(
        "agencies/picker/",
        views.tender_agency_picker,
        name="tender_agency_picker",
    ),
    path("generate/", views.generate, name="generate"),
    path("runs/", views.run_list, name="run_list"),
    path("runs/<int:run_id>/download/", views.run_download, name="run_download"),
]
