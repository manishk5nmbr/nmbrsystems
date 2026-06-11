from django.apps import AppConfig

from utility.logging.logging import LogProject

app_name = "authentication"
log = LogProject.init_logger(app_name)


class AuthenticationConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = app_name
