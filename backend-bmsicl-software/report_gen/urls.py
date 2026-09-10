from django.urls import path

from . import views

app_name = "report_gen"

urlpatterns = [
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
    path("projects/<int:project_id>/", views.project_update, name="project_update"),
    path("activity/", views.activity_list, name="activity_list"),
    path("activity/<int:event_id>/undo/", views.activity_undo, name="activity_undo"),
    path("ingest/", views.ingest_upload, name="ingest_upload"),
    path("ingest/template/", views.ingest_template, name="ingest_template"),
    path("ingest/clear/", views.ingest_clear, name="ingest_clear"),
    path("cleanup/", views.cleanup_profile, name="cleanup_profile"),
    path("cleanup/merge/", views.cleanup_merge, name="cleanup_merge"),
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
    path("generate/", views.generate, name="generate"),
    path("runs/", views.run_list, name="run_list"),
    path("runs/<int:run_id>/download/", views.run_download, name="run_download"),
]
