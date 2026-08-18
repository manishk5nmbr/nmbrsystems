from django.apps import AppConfig
from health_check.plugins import plugin_dir

from utility.logging.logging import LogProject

from .custom_health_checks import *

app_name = "utility"
log = LogProject.init_logger(app_name)


class UtilityConfig(AppConfig):
    name = app_name

    def ready(self):
        """
        This function is required to load custom health checks.
        """
        plugin_dir.register(DebugValue)
