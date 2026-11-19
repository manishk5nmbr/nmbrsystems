from datetime import timedelta
from io import StringIO
from unittest import mock

from authentication.models import User
from django.core.management import call_command
from django.test import TestCase, override_settings

from .audit import RecordAudit
from .models import ActivityEvent, ActivitySource
from .template_activity import EXCEL, PPT, TemplateAction

NO_TOOLBAR = override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)
BASE = "/api/app/report-gen/"
EXCEL_URL = BASE + "interactive/presets/"
PPT_URL = BASE + "presentations/presets/"
EXCEL_PAYLOAD = {"title": "District sheets", "sheet_by": "", "columns": ["district"]}
PPT_PAYLOAD = {"title": "Monthly deck", "template": "custom_deck"}


def template_events(**filters):
    return ActivityEvent.objects.filter(source=ActivitySource.TEMPLATE, **filters).order_by(
        "id"
    )


def actions(entity_type=EXCEL):
    return [e.meta["action"] for e in template_events(entity_type=entity_type)]


@NO_TOOLBAR
class TemplateActivityTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="tva-owner", email="tva-owner@example.com", password="pass12345"
        )
        self.admin = User.objects.create_user(
            username="tva-admin",
            email="tva-admin@example.com",
            password="pass12345",
            role=User.Role.ADMIN,
        )
        self.client.force_login(self.owner)

    def create(self, url=EXCEL_URL, payload=EXCEL_PAYLOAD):
        response = self.client.post(url, payload, content_type="application/json")
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()["item"]["id"]

    def post(self, url, data=None):
        response = self.client.post(url, data or {}, content_type="application/json")
        self.assertIn(response.status_code, (200, 201), response.content)
        return response

    def report(self, **params):
        self.client.force_login(self.admin)
        response = self.client.get(BASE + "template-activity/", params)
        self.client.force_login(self.owner)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    # --- live logging --------------------------------------------------

    def test_create_is_logged_as_private(self):
        pk = self.create()
        event = template_events(entity_type=EXCEL, entity_id=pk).get()
        self.assertEqual(event.meta["action"], TemplateAction.CREATE)
        self.assertFalse(event.meta["is_global"])
        self.assertEqual(event.actor, self.owner)
        self.assertEqual(event.entity_label, "District sheets")

    def test_settings_change_is_an_edit_and_quick_saves_share_a_session(self):
        pk = self.create()
        self.post(f"{EXCEL_URL}{pk}/", {**EXCEL_PAYLOAD, "columns": ["district", "aa_amount"]})
        self.post(f"{EXCEL_URL}{pk}/", {**EXCEL_PAYLOAD, "columns": ["aa_amount"]})
        edits = list(template_events(meta__action=TemplateAction.EDIT))
        self.assertEqual(len(edits), 2)
        self.assertTrue(edits[0].meta["session_start"])
        self.assertFalse(edits[1].meta["session_start"])
        self.assertEqual(edits[0].meta["changed_fields"], ["columns"])
        self.assertEqual(self.report(scope="all")["totals"]["edits"], 1)

    def test_save_after_30_minutes_starts_a_new_session(self):
        pk = self.create()
        self.post(f"{EXCEL_URL}{pk}/", {**EXCEL_PAYLOAD, "columns": ["aa_amount"]})
        first = template_events(meta__action=TemplateAction.EDIT).get()
        ActivityEvent.objects.filter(pk=first.pk).update(
            created_date=first.created_date - timedelta(minutes=31)
        )
        self.post(f"{EXCEL_URL}{pk}/", {**EXCEL_PAYLOAD, "columns": ["district"]})
        last = template_events(meta__action=TemplateAction.EDIT).last()
        self.assertTrue(last.meta["session_start"])

    def test_unchanged_save_writes_nothing(self):
        pk = self.create()
        self.post(f"{EXCEL_URL}{pk}/", EXCEL_PAYLOAD)
        self.assertEqual(actions(), [TemplateAction.CREATE])

    def test_rename_is_kept_but_not_counted(self):
        pk = self.create()
        self.post(f"{EXCEL_URL}{pk}/", {**EXCEL_PAYLOAD, "title": "District sheets v2"})
        rename = template_events(meta__action=TemplateAction.RENAME).get()
        self.assertEqual((rename.old_value, rename.new_value), ("District sheets", "District sheets v2"))
        self.assertEqual(self.report(scope="all")["totals"]["edits"], 0)

    def test_share_counts_as_new_in_global_view_only_the_first_time(self):
        pk = self.create()
        self.post(f"{EXCEL_URL}{pk}/share/", {"is_global": True})
        self.post(f"{EXCEL_URL}{pk}/share/", {"is_global": False})
        self.post(f"{EXCEL_URL}{pk}/share/", {"is_global": True})
        self.assertEqual(
            actions(),
            [TemplateAction.CREATE, TemplateAction.SHARE, TemplateAction.UNSHARE, TemplateAction.SHARE],
        )
        data = self.report()
        self.assertEqual(data["scope"], "global")
        self.assertEqual(data["totals"]["new"], 1)
        self.assertEqual(data["templates"][0]["status"], "Global")

    def test_private_edits_are_left_out_of_global_view(self):
        pk = self.create()
        self.post(f"{EXCEL_URL}{pk}/", {**EXCEL_PAYLOAD, "columns": ["aa_amount"]})
        self.assertEqual(self.report()["totals"]["total"], 0)
        self.assertEqual(self.report(scope="all")["totals"]["total"], 2)

    def test_deleted_template_keeps_its_name(self):
        pk = self.create(PPT_URL, PPT_PAYLOAD)
        self.post(f"{PPT_URL}{pk}/delete/")
        self.assertEqual(actions(PPT), [TemplateAction.CREATE, TemplateAction.DELETE])
        row = self.report(scope="all", kind="ppt")["templates"][0]
        self.assertEqual((row["name"], row["status"], row["type"]), ("Monthly deck", "Deleted", "PPT"))
        self.assertTrue(row["created_on"])

    def test_tracking_failure_never_breaks_the_template_save(self):
        with mock.patch(
            "report_gen.template_activity.write_event", side_effect=RuntimeError("boom")
        ):
            pk = self.create()
            self.post(f"{EXCEL_URL}{pk}/", {**EXCEL_PAYLOAD, "title": "Still saved"})
            self.post(f"{EXCEL_URL}{pk}/delete/")
        self.assertEqual(template_events().count(), 0)

    # --- report and access ---------------------------------------------

    def test_report_counts_by_type_month_and_member(self):
        self.create()
        self.create(PPT_URL, PPT_PAYLOAD)
        data = self.report(scope="all")
        self.assertEqual(data["totals"]["excel"]["new"], 1)
        self.assertEqual(data["totals"]["ppt"]["new"], 1)
        self.assertEqual(len(data["months"]), 12)
        self.assertEqual(data["months"][0]["label"], "Apr")
        self.assertEqual(sum(m["total"] for m in data["months"]), 2)
        member = data["members"][0]
        self.assertEqual((member["name"], member["new"], member["share_pct"]), ("tva-owner", 2, 100))

    def test_history_lists_events_newest_first(self):
        pk = self.create()
        self.post(f"{EXCEL_URL}{pk}/", {**EXCEL_PAYLOAD, "columns": ["aa_amount"]})
        self.client.force_login(self.admin)
        items = self.client.get(f"{BASE}template-activity/{EXCEL}/{pk}/history/").json()["items"]
        self.assertEqual([i["action"] for i in items], [TemplateAction.EDIT, TemplateAction.CREATE])
        self.assertEqual(items[0]["detail"], "Changed: columns")

    def test_page_is_admin_only(self):
        response = self.client.get(BASE + "template-activity/")
        self.assertEqual(response.status_code, 403)

    def test_out_of_range_fy_falls_back_to_current_year(self):
        current = self.report()["fy"]
        for bad in ("10000", "-5", "1999", "99999999999", "abc"):
            with self.subTest(fy=bad):
                self.assertEqual(self.report(fy=bad)["fy"], current)
        self.assertEqual(self.report(fy="2025")["fy"], 2025)

    def test_project_activity_log_hides_template_events(self):
        self.create()
        self.client.force_login(self.admin)
        data = self.client.get(BASE + "activity/").json()
        self.assertEqual(data["count"], 0)
        self.assertEqual(data["events"], [])

    # --- backfill ------------------------------------------------------

    def test_backfill_rebuilds_events_from_the_audit_log_and_is_safe_to_rerun(self):
        pk = self.create()
        self.post(f"{EXCEL_URL}{pk}/", {**EXCEL_PAYLOAD, "columns": ["aa_amount"]})
        self.post(f"{EXCEL_URL}{pk}/share/", {"is_global": True})
        template_events().delete()

        out = StringIO()
        call_command("backfill_template_activity", "--dry-run", stdout=out)
        self.assertIn("Would write", out.getvalue())
        self.assertEqual(template_events().count(), 0)

        call_command("backfill_template_activity", stdout=StringIO())
        rebuilt = [e.meta["action"] for e in template_events()]
        self.assertIn(TemplateAction.EDIT, rebuilt)
        self.assertIn(TemplateAction.SHARE, rebuilt)
        self.assertTrue(all(e.meta.get("backfilled") for e in template_events()))

        count = template_events().count()
        call_command("backfill_template_activity", stdout=StringIO())
        self.assertEqual(template_events().count(), count)

    def test_backfill_after_live_logging_does_not_double_count(self):
        # Deploy first (live logging writes events), backfill later. The first
        # live event is an EDIT, whose audit row is written just before it.
        pk = self.create()
        template_events().delete()
        RecordAudit.objects.all().delete()
        self.post(f"{EXCEL_URL}{pk}/", {**EXCEL_PAYLOAD, "title": "Renamed"})
        self.assertFalse(template_events(meta__has_key="backfilled").exists())
        live = template_events().count()
        call_command("backfill_template_activity", stdout=StringIO())
        self.assertEqual(template_events().count(), live)

    def test_backfill_after_live_create_does_not_double_count(self):
        pk = self.create()
        self.post(f"{EXCEL_URL}{pk}/", {**EXCEL_PAYLOAD, "columns": ["aa_amount"]})
        self.post(f"{EXCEL_URL}{pk}/share/", {"is_global": True})
        live = template_events().count()

        call_command("backfill_template_activity", stdout=StringIO())

        # Those saves are already logged live, so the audit rows are left alone.
        self.assertEqual(template_events().count(), live)
        self.assertEqual(template_events(meta__action=TemplateAction.EDIT).count(), 1)
        self.assertFalse(template_events(meta__has_key="backfilled").exists())
