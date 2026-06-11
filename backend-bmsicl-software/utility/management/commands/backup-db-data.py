import os
import subprocess
from datetime import datetime

import pytz
from django.conf import settings
from django.core.management.base import BaseCommand

from core_engine.apps import log
from core_engine.models import Workflows
from BMSICL.aws_connector.s3DataReports import S3DataReports
from BMSICL.constants import WorkflowStatus, WorkflowTypes
from utility.exception_handler import RuntimeErrorInternalOnly
from egress_services.egress_services import InternalNotification


class Command(BaseCommand):
    """
    USAGE - python manage.py backup-db-data
    """

    def __init__(self):
        # no space necessary to make the working of linux commands easy
        self.current_datetime = datetime.now(
            pytz.timezone(settings.TIME_ZONE)
        ).strftime("%Y-%m-%d_%H:%M:%S")
        self.filename = f"db_backup_{self.current_datetime}.sql"
        self.path_to_sql_file = f"/tmp/{self.filename}"
        self.root_folder = "databaseBackup"
        super().__init__()

    def handle(self, *args, **options):
        log.info("Starting database backup")
        wf_obj: Workflows = Workflows.add_workflow_entry(
            wf_type=WorkflowTypes.BACKUP_DB
        )

        try:
            self.dump_database()
            self.upload_to_cloud()
            log.info("database backup completed")
            wf_obj.update_workflow_entry(status=WorkflowStatus.COMPLETED)
        except Exception as e:
            wf_obj.update_workflow_entry(status=WorkflowStatus.FAILED, exceptions=e)
            RuntimeErrorInternalOnly(InternalNotification.Text.DB_BKP_FAIL, [e])
        finally:
            log.info("Removing db backup file from docker container")
            if os.path.exists(self.path_to_sql_file):
                os.remove(self.path_to_sql_file)

        return

    def upload_to_cloud(self):
        s3client = S3DataReports()
        s3client.upload_large_file(
            f"{self.root_folder}/{self.filename}", self.path_to_sql_file
        )
        return

    def dump_database(self):
        try:
            log.info("Dumping DB backup to local filesystem")
            command = [
                "pg_dump",
                "-h",
                settings.DATABASES["default"]["HOST"],
                "-p",
                settings.DATABASES["default"]["PORT"],
                "-U",
                settings.DATABASES["default"]["USER"],
                "-d",
                settings.DATABASES["default"]["NAME"],
                "-f",
                self.path_to_sql_file,
            ]
            password = settings.DATABASES["default"]["PASSWORD"]
            env = {"PGPASSWORD": password}
            result = subprocess.run(command, env=env, capture_output=True, text=True)
            if result.returncode == 0:
                log.info("Database dumped successfully!")
            else:
                raise RuntimeError(
                    "An error occurred while backing up database:", result.stderr
                )

            return
        except Exception as e:
            raise RuntimeError(e)
