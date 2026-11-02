import importlib

from django.db import IntegrityError, connection, transaction
from django.test import TestCase

from authentication.models import User
from report_gen.models import ReportColumnLayout


def _user(name, role=User.Role.EDITOR):
    return User.objects.create_user(
        username=name, email=f"{name}@example.com", password="pass12345", role=role
    )


class ColumnLayoutModelTests(TestCase):
    """Phase 1: one personal layout per login per report, one global default per report."""

    def setUp(self):
        self.a = _user("layout-a")
        self.b = _user("layout-b")

    def test_filters_default_to_empty_dict(self):
        row = ReportColumnLayout.objects.create(code="project-master", user=self.a)
        row.refresh_from_db()
        self.assertEqual(row.filters, {})
        self.assertEqual(row.column_keys, [])

    def test_two_logins_can_hold_the_same_report(self):
        ReportColumnLayout.objects.create(code="project-master", user=self.a)
        ReportColumnLayout.objects.create(code="project-master", user=self.b)
        self.assertEqual(
            ReportColumnLayout.objects.filter(code="project-master").count(), 2
        )

    def test_personal_row_can_coexist_with_global_default(self):
        ReportColumnLayout.objects.create(code="interactive")
        ReportColumnLayout.objects.create(code="interactive", user=self.a)
        self.assertEqual(
            ReportColumnLayout.objects.filter(code="interactive", user__isnull=True).count(),
            1,
        )

    def test_one_row_per_login_per_report(self):
        ReportColumnLayout.objects.create(code="project-master", user=self.a)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ReportColumnLayout.objects.create(code="project-master", user=self.a)

    def test_only_one_global_default_per_report(self):
        ReportColumnLayout.objects.create(code="project-master")
        with self.assertRaises(IntegrityError), transaction.atomic():
            ReportColumnLayout.objects.create(code="project-master")

    def test_global_defaults_for_different_reports_are_allowed(self):
        ReportColumnLayout.objects.create(code="project-master")
        ReportColumnLayout.objects.create(code="interactive")

    def test_update_or_create_by_user_keeps_a_single_row(self):
        for keys in (["a"], ["b"], ["c"]):
            ReportColumnLayout.objects.update_or_create(
                user=self.a, code="project-master", defaults={"column_keys": keys}
            )
        rows = ReportColumnLayout.objects.filter(user=self.a, code="project-master")
        self.assertEqual(rows.count(), 1)
        self.assertEqual(rows.get().column_keys, ["c"])


class ColumnLayoutMigrationTests(TestCase):
    def test_migration_sql_is_idempotent_and_keeps_rows(self):
        module = importlib.import_module(
            "report_gen.migrations.0077_reportcolumnlayout_user_filters"
        )
        user = _user("layout-mig")
        global_row = ReportColumnLayout.objects.create(
            code="project-master", column_keys=["district", "project_name"]
        )
        own_row = ReportColumnLayout.objects.create(
            code="project-master", user=user, column_keys=["project_name"]
        )
        with connection.cursor() as cursor:
            # Settle deferred FK checks from the inserts above so ALTER TABLE may run.
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
            for _ in range(2):  # applying it again must be a harmless no-op
                for statement in module.FORWARD_SQL:
                    cursor.execute(statement)
        global_row.refresh_from_db()
        own_row.refresh_from_db()
        self.assertEqual(global_row.column_keys, ["district", "project_name"])
        self.assertIsNone(global_row.user_id)
        self.assertEqual(own_row.user_id, user.id)
        self.assertEqual(ReportColumnLayout.objects.count(), 2)

    def test_table_has_expected_constraints(self):
        with connection.cursor() as cursor:
            cursor.execute(
                "select conname from pg_constraint "
                "where conrelid = 'rg_report_column_layouts'::regclass"
            )
            names = {row[0] for row in cursor.fetchall()}
            cursor.execute(
                "select indexname from pg_indexes where tablename = 'rg_report_column_layouts'"
            )
            indexes = {row[0] for row in cursor.fetchall()}
        self.assertIn("rg_column_layout_user_code_uniq", names)
        self.assertIn("rg_column_layout_default_code_uniq", indexes)
        # code alone must no longer be unique
        self.assertFalse(any(name.endswith("_code_key") for name in names))
