from django.db.migrations.loader import MigrationLoader
from django.test import SimpleTestCase, override_settings


# Read the real migration files even when test settings switch migrations off.
@override_settings(MIGRATION_MODULES={})
class MigrationGraphTests(SimpleTestCase):
    def test_report_gen_has_one_latest_migration(self):
        """Two branches adding the same migration number on the same parent
        leave two latest migrations, and `migrate` stops on the conflict.
        The branch merged second must renumber its migration."""
        loader = MigrationLoader(None, ignore_no_migrations=True)

        self.assertEqual(loader.detect_conflicts().get("report_gen"), None)
