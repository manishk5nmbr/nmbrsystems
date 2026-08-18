# routers.py
from django.conf import settings

from BMSICL.constants import CustomExceptions


class ReadOnlyRouter:
    def db_for_read(self, model, **hints):
        return "default"

    def db_for_write(self, model, **hints):
        # if settings.DB_READ_ONLY: # enable in future when db has to be migrated
        #     raise Exception(CustomExceptions.SERVICE_UNDER_MTN)
        return "default"

    def allow_relation(self, obj1, obj2, **hints):
        return True

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        return not settings.DB_READ_ONLY
