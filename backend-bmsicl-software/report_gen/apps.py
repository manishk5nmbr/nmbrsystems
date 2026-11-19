from django.apps import AppConfig


class ReportGenConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "report_gen"
    verbose_name = "Report Generation"

    def ready(self):
        from .audit import connect_audit_signals
        from .template_activity import connect_template_signals

        connect_audit_signals()
        connect_template_signals()
