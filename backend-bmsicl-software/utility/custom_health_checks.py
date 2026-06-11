from django.conf import settings
from health_check.backends import BaseHealthCheckBackend


class DebugValue(BaseHealthCheckBackend):
    critical_service = False

    def check_status(self):
        if settings.DEBUG is True:
            self.add_error(
                "Misconfiguration. Value is {}. It must be set to False in PROD".format(
                    settings.DEBUG
                )
            )

    def identifier(self):
        return self.__class__.__name__  # Display name on the endpoint.
