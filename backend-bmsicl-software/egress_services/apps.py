from django.apps import AppConfig

from utility.logging.logging import LogProject

app_name = "egress_services"
log = LogProject.init_logger(app_name)


class WhatsappserviceConfig(AppConfig):
    name = app_name
