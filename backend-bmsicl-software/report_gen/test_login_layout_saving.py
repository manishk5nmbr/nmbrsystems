"""Phase 3: saving, permissions, admin inspection, reset and saved-report layouts."""

from django.test import TestCase, override_settings

from authentication.models import User
from report_gen.column_layouts import default_column_pairs
from report_gen.models import InteractivePreset, ReportColumnLayout

API = "/api/app/report-gen"

NO_TOOLBAR = override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)


def _user(name, role=User.Role.EDITOR, **extra):
    return User.objects.create_user(
        username=name, email=f"{name}@example.com", password="pass12345", role=role, **extra
    )


def _keys(code):
    return [key for key, _label in default_column_pairs(code)]


def _order(code, *front):
    """A full layout as the editor saves it: ``front`` first, the rest in default order."""
    defaults = _keys(code)
    rest = [key for key in defaults if key not in front and key != "sl_no"]
    pinned = ["sl_no"] if "sl_no" in defaults else []
    return [*pinned, *front, *rest]


class _Base(TestCase):
    def setUp(self):
        self.su = _user("p3-su", User.Role.SU)
        self.admin = _user("p3-admin", User.Role.ADMIN)
        self.a = _user("p3-a")  # Engineer
        self.b = _user("p3-b")  # Engineer, same role as A
        self.reader = _user("p3-reader", User.Role.READER)
        self.blocked = _user("p3-blocked", can_access_reports=False)

    def save(self, user, code, front=(), hidden=(), **extra):
        self.client.force_login(user)
        body = {"column_keys": _order(code, *front), "hidden_keys": list(hidden), **extra}
        return self.client.post(
            f"{API}/column-layouts/{code}/", data=body, content_type="application/json"
        )

    def get(self, user, code, query=""):
        self.client.force_login(user)
        return self.client.get(f"{API}/column-layouts/{code}/{query}")

    def reset(self, user, code, body):
        self.client.force_login(user)
        return self.client.post(
            f"{API}/column-layouts/{code}/reset/", data=body, content_type="application/json"
        )

    def personal(self, user, code="project-master"):
        return ReportColumnLayout.objects.filter(user=user, code=code).first()

    def global_row(self, code="project-master"):
        return ReportColumnLayout.objects.filter(user__isnull=True, code=code).first()


@NO_TOOLBAR
class SavePersonalLayoutTests(_Base):
    def test_every_role_with_reports_access_saves_its_own_layout(self):
        for user in (self.su, self.admin, self.a, self.reader):
            response = self.save(user, "project-master", front=("fund",))
            self.assertEqual(response.status_code, 200, f"{user.role}: {response.content}")
            row = self.personal(user)
            self.assertIsNotNone(row, user.role)
            self.assertEqual(row.column_keys[:2], ["sl_no", "fund"])
            self.assertEqual(response.json()["source"], "personal")
        self.assertEqual(ReportColumnLayout.objects.filter(user__isnull=True).count(), 0)

    def test_login_without_reports_access_cannot_save(self):
        response = self.save(self.blocked, "project-master", front=("fund",))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(ReportColumnLayout.objects.count(), 0)

    def test_anonymous_cannot_save(self):
        self.client.logout()
        response = self.client.post(
            f"{API}/column-layouts/project-master/",
            data={"column_keys": _order("project-master")},
            content_type="application/json",
        )
        self.assertNotEqual(response.status_code, 200)
        self.assertEqual(ReportColumnLayout.objects.count(), 0)

    def test_same_role_logins_do_not_affect_each_other(self):
        self.save(self.a, "project-master", front=("fund",))
        self.save(self.b, "project-master", front=("ward_no",))
        self.assertEqual(self.personal(self.a).column_keys[:2], ["sl_no", "fund"])
        self.assertEqual(self.personal(self.b).column_keys[:2], ["sl_no", "ward_no"])
        # A changes again: B is untouched.
        self.save(self.a, "project-master", front=("location",))
        self.assertEqual(self.personal(self.a).column_keys[:2], ["sl_no", "location"])
        self.assertEqual(self.personal(self.b).column_keys[:2], ["sl_no", "ward_no"])
        self.assertEqual(self.get(self.b, "project-master").json()["column_keys"][1], "ward_no")

    def test_saving_repeatedly_keeps_a_single_row(self):
        for front in (("fund",), ("ward_no",), ("location",)):
            self.assertEqual(self.save(self.a, "project-master", front=front).status_code, 200)
        self.assertEqual(
            ReportColumnLayout.objects.filter(user=self.a, code="project-master").count(), 1
        )
        self.assertEqual(self.personal(self.a).column_keys[1], "location")

    def test_user_id_in_the_body_is_ignored(self):
        response = self.save(self.a, "project-master", front=("fund",), user_id=self.b.id)
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(self.personal(self.a))
        self.assertIsNone(self.personal(self.b))

    def test_interactive_layout_is_personal_too(self):
        self.save(self.a, "interactive", front=("fund",), hidden=("ward_no",))
        self.save(self.su, "interactive", front=("location",))
        a = self.personal(self.a, "interactive")
        su = self.personal(self.su, "interactive")
        self.assertEqual(a.hidden_keys, ["ward_no"])
        self.assertEqual((a.column_keys[0], su.column_keys[0]), ("fund", "location"))
        self.assertIsNone(self.personal(self.b, "interactive"))
        self.assertIsNone(self.global_row("interactive"))

    def test_invalid_payloads_save_nothing(self):
        self.client.force_login(self.a)
        for code, body in (
            ("project-master", {"column_keys": []}),
            ("project-master", {"column_keys": ["not_a_real_column"]}),
            # Hiding every column is refused (Project View keeps Sl. No. pinned, so use
            # the Interactive Report, which has no pinned column).
            ("interactive", {"column_keys": _order("interactive"), "hidden_keys": _keys("interactive")}),
        ):
            response = self.client.post(
                f"{API}/column-layouts/{code}/", data=body, content_type="application/json"
            )
            self.assertEqual(response.status_code, 400, (code, list(body)))
        self.assertEqual(ReportColumnLayout.objects.count(), 0)

    def test_saving_never_writes_filters(self):
        ReportColumnLayout.objects.create(
            user=self.a, code="project-master", column_keys=["x"], filters={"sort": "district"}
        )
        self.save(self.a, "project-master", front=("fund",), filters={"sort": "fund"})
        self.assertEqual(self.personal(self.a).filters, {"sort": "district"})


@NO_TOOLBAR
class GlobalRowProtectionTests(_Base):
    def test_personal_saves_never_modify_the_global_default(self):
        original = _order("project-master", "location")
        g = ReportColumnLayout.objects.create(
            code="project-master", column_keys=original, hidden_keys=["block"]
        )
        updated = g.updated_date
        for user in (self.su, self.admin, self.a, self.reader):
            self.save(user, "project-master", front=("fund",))
            self.save(user, "interactive", front=("fund",))
        g.refresh_from_db()
        self.assertEqual((g.column_keys, g.hidden_keys, g.user_id), (original, ["block"], None))
        self.assertIsNone(g.updated_by_id)
        self.assertEqual(g.updated_date, updated)
        self.assertEqual(
            ReportColumnLayout.objects.filter(user__isnull=True, code="project-master").count(), 1
        )
        self.assertIsNone(self.global_row("interactive"))

    def test_users_without_a_personal_row_still_get_the_global_default(self):
        ReportColumnLayout.objects.create(
            code="project-master", column_keys=_order("project-master", "location")
        )
        self.save(self.a, "project-master", front=("fund",))
        self.assertEqual(self.get(self.b, "project-master").json()["column_keys"][1], "location")
        self.assertEqual(self.get(self.a, "project-master").json()["column_keys"][1], "fund")


@NO_TOOLBAR
class SharedReportLayoutTests(_Base):
    """ABS, R1 and scheme layouts stay global and Super User only."""

    def test_only_super_user_edits_abs(self):
        for user in (self.admin, self.a, self.reader, self.blocked):
            self.assertEqual(self.save(user, "ABS").status_code, 403, user.role)
        self.assertEqual(ReportColumnLayout.objects.count(), 0)
        first, second = [k for k in _keys("ABS") if k != "sl_no"][:2]
        self.assertEqual(self.save(self.su, "ABS", front=(second,)).status_code, 200)
        row = self.global_row("ABS")
        self.assertIsNotNone(row)
        self.assertEqual(row.column_keys[1], second)
        self.assertEqual(ReportColumnLayout.objects.filter(code="ABS", user__isnull=False).count(), 0)
        # A second save updates the same global row rather than adding one.
        self.save(self.su, "ABS", front=(first,))
        self.assertEqual(ReportColumnLayout.objects.filter(code="ABS").count(), 1)

    def test_only_super_user_edits_r1(self):
        self.assertEqual(self.save(self.a, "R1").status_code, 403)
        self.assertEqual(self.save(self.admin, "R1").status_code, 403)
        self.assertEqual(self.save(self.su, "R1").status_code, 200)
        self.assertIsNotNone(self.global_row("R1"))

    def test_unknown_report(self):
        self.assertEqual(self.save(self.a, "nope").status_code, 403)
        self.assertEqual(self.save(self.su, "nope").status_code, 400)
        # Same answer as for another login's private report, so ids are not revealed.
        self.assertEqual(self.save(self.a, "interactive-preset-999999").status_code, 404)
        self.assertEqual(ReportColumnLayout.objects.count(), 0)

    def test_can_edit_flag_matches_who_may_save(self):
        self.assertTrue(self.get(self.a, "project-master").json()["can_edit"])
        self.assertTrue(self.get(self.reader, "interactive").json()["can_edit"])
        self.assertFalse(self.get(self.a, "ABS").json()["can_edit"])
        self.assertFalse(self.get(self.admin, "ABS").json()["can_edit"])
        self.assertTrue(self.get(self.su, "ABS").json()["can_edit"])


@NO_TOOLBAR
class AdminInspectionTests(_Base):
    def setUp(self):
        super().setUp()
        ReportColumnLayout.objects.create(
            code="project-master", column_keys=_order("project-master", "location")
        )
        self.save(self.a, "project-master", front=("fund",))
        self.save(self.admin, "project-master", front=("ward_no",))

    def test_admin_and_super_user_can_inspect_another_login_read_only(self):
        for viewer in (self.admin, self.su):
            payload = self.get(viewer, "project-master", f"?user_id={self.a.id}").json()
            self.assertEqual(payload["column_keys"][1], "fund")
            self.assertEqual(payload["source"], "personal")
            self.assertTrue(payload["read_only"])
            self.assertFalse(payload["can_edit"])
            self.assertEqual(payload["user_id"], self.a.id)

    def test_inspecting_a_login_without_a_row_shows_the_default_not_the_viewers_layout(self):
        payload = self.get(self.admin, "project-master", f"?user_id={self.b.id}").json()
        self.assertEqual(payload["source"], "global")
        self.assertEqual(payload["column_keys"][1], "location")  # not the admin's ward_no
        payload = self.get(self.admin, "interactive", f"?user_id={self.b.id}").json()
        self.assertEqual(payload["source"], "built-in")

    def test_inspecting_does_not_change_anything(self):
        before = list(ReportColumnLayout.objects.order_by("id").values())
        self.get(self.su, "project-master", f"?user_id={self.a.id}")
        self.get(self.su, "interactive", f"?user_id={self.b.id}")
        self.assertEqual(list(ReportColumnLayout.objects.order_by("id").values()), before)

    def test_a_post_with_user_id_in_the_query_still_only_saves_the_callers_own_row(self):
        self.client.force_login(self.admin)
        self.client.post(
            f"{API}/column-layouts/project-master/?user_id={self.a.id}",
            data={"column_keys": _order("project-master", "block")},
            content_type="application/json",
        )
        self.assertEqual(self.personal(self.a).column_keys[1], "fund")
        self.assertEqual(self.personal(self.admin).column_keys[1], "block")

    def test_other_roles_cannot_inspect_other_logins(self):
        for viewer in (self.a, self.reader, self.blocked):
            response = self.get(viewer, "project-master", f"?user_id={self.admin.id}")
            self.assertEqual(response.status_code, 403, viewer.role)
        own = self.get(self.a, "project-master", f"?user_id={self.a.id}")
        self.assertEqual(own.status_code, 200)
        self.assertNotIn("read_only", own.json())

    def test_bad_user_ids(self):
        self.assertEqual(self.get(self.admin, "project-master", "?user_id=abc").status_code, 400)
        self.assertEqual(self.get(self.admin, "project-master", "?user_id=999999").status_code, 404)

    def test_user_list_is_admin_only_and_shows_saved_layouts(self):
        self.client.force_login(self.admin)
        items = self.client.get(f"{API}/column-layouts/users/").json()["items"]
        by_name = {item["username"]: item for item in items}
        self.assertEqual([x["code"] for x in by_name["p3-a"]["layouts"]], ["project-master"])
        self.assertEqual(by_name["p3-b"]["layouts"], [])
        self.assertIn("p3-su", by_name)
        for viewer in (self.a, self.reader):
            self.client.force_login(viewer)
            self.assertEqual(self.client.get(f"{API}/column-layouts/users/").status_code, 403)


@NO_TOOLBAR
class ResetLayoutTests(_Base):
    def setUp(self):
        super().setUp()
        self.global_layout = ReportColumnLayout.objects.create(
            code="project-master", column_keys=_order("project-master", "location")
        )
        self.save(self.a, "project-master", front=("fund",))
        self.save(self.a, "interactive", front=("fund",))
        self.save(self.b, "project-master", front=("ward_no",))

    def test_reset_deletes_only_the_selected_users_row(self):
        response = self.reset(self.admin, "project-master", {"user_id": self.a.id})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["deleted"], 1)
        self.assertIsNone(self.personal(self.a))
        self.assertIsNotNone(self.personal(self.a, "interactive"))  # other report kept
        self.assertEqual(self.personal(self.b).column_keys[1], "ward_no")  # other user kept
        self.assertEqual(self.global_row().column_keys[1], "location")  # global kept
        # A now falls back to the global default.
        payload = self.get(self.a, "project-master").json()
        self.assertEqual((payload["source"], payload["column_keys"][1]), ("global", "location"))

    def test_super_user_can_reset_and_reset_is_repeatable(self):
        self.assertEqual(self.reset(self.su, "project-master", {"user_id": self.b.id}).json()["deleted"], 1)
        self.assertEqual(self.reset(self.su, "project-master", {"user_id": self.b.id}).json()["deleted"], 0)
        self.assertIsNotNone(self.global_row())

    def test_other_roles_cannot_reset(self):
        for user in (self.a, self.reader, self.blocked):
            response = self.reset(user, "project-master", {"user_id": self.b.id})
            self.assertEqual(response.status_code, 403, user.role)
        self.assertIsNotNone(self.personal(self.b))

    def test_reset_rejects_bad_requests_and_cannot_reach_the_global_row(self):
        for body in ({}, {"user_id": None}, {"user_id": ""}, {"user_id": True}, {"user_id": "x"}):
            self.assertEqual(self.reset(self.admin, "project-master", body).status_code, 400, body)
        self.assertEqual(self.reset(self.admin, "project-master", {"user_id": 999999}).status_code, 404)
        self.assertEqual(self.reset(self.admin, "ABS", {"user_id": self.a.id}).status_code, 400)
        self.assertEqual(self.reset(self.admin, "nope", {"user_id": self.a.id}).status_code, 400)
        self.assertIsNotNone(self.global_row())
        self.assertEqual(ReportColumnLayout.objects.count(), 4)

    def test_reset_of_a_saved_report_layout_leaves_the_report_alone(self):
        preset = InteractivePreset.objects.create(
            title="R", columns=["district", "project_name"], is_global=True, created_by=self.b
        )
        code = f"interactive-preset-{preset.id}"
        self.save(self.a, code)
        self.reset(self.admin, code, {"user_id": self.a.id})
        self.assertIsNone(self.personal(self.a, code))
        preset.refresh_from_db()
        self.assertEqual(preset.columns, ["district", "project_name"])


@NO_TOOLBAR
class SavedReportTests(_Base):
    """Saved-report access follows master's My/Global rules; column layouts stay per login."""

    def setUp(self):
        super().setUp()
        self.preset = InteractivePreset.objects.create(
            title="Mine",
            columns=["district", "project_name", "fund"],
            sheet_by="",
            is_global=True,
            created_by=self.a,
        )
        self.private = InteractivePreset.objects.create(
            title="Private", columns=["district", "fund"], sheet_by="", created_by=self.a
        )
        self.orphan = InteractivePreset.objects.create(
            title="No creator",
            columns=["district", "fund"],
            sheet_by="",
            is_global=True,
            created_by=None,
        )

    def update(self, user, preset, columns=("district",)):
        self.client.force_login(user)
        return self.client.post(
            f"{API}/interactive/presets/{preset.id}/",
            data={"title": "Changed", "sheet_by": "", "columns": list(columns), "setup_filters": {}},
            content_type="application/json",
        )

    def delete(self, user, preset):
        self.client.force_login(user)
        return self.client.post(f"{API}/interactive/presets/{preset.id}/delete/")

    def listed(self, user):
        self.client.force_login(user)
        return {i["id"]: i for i in self.client.get(f"{API}/interactive/presets/").json()["items"]}

    def test_master_visibility_rules_are_unchanged(self):
        shared = {self.preset.id, self.orphan.id}
        self.assertEqual(set(self.listed(self.a)), shared | {self.private.id})
        for user in (self.b, self.reader):
            self.assertEqual(set(self.listed(user)), shared, user.role)
        for user in (self.admin, self.su):
            self.assertEqual(set(self.listed(user)), shared | {self.private.id}, user.role)

    def test_master_manage_rules_are_unchanged(self):
        self.assertTrue(self.listed(self.a)[self.preset.id]["can_manage"])
        self.assertFalse(self.listed(self.b)[self.preset.id]["can_manage"])
        for user in (self.b, self.reader):
            self.assertEqual(self.update(user, self.preset).status_code, 403, user.role)
            self.assertEqual(self.delete(user, self.preset).status_code, 403, user.role)
            self.assertEqual(self.update(user, self.orphan).status_code, 403, user.role)
        self.preset.refresh_from_db()
        self.assertEqual(self.preset.title, "Mine")
        # Admin and Super User manage every saved report on master.
        self.assertEqual(self.update(self.su, self.preset).status_code, 200)
        # (different settings: master refuses two identical Global reports)
        self.assertEqual(self.update(self.admin, self.orphan, ["fund"]).status_code, 200)
        self.assertEqual(self.delete(self.a, self.preset).status_code, 200)

    def test_a_private_report_layout_cannot_be_read_or_saved_by_others(self):
        code = f"interactive-preset-{self.private.id}"
        self.assertEqual(self.get(self.b, code).status_code, 404)
        response = self.client.post(
            f"{API}/column-layouts/{code}/",
            data={"column_keys": ["fund", "district"], "hidden_keys": []},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 404)
        self.assertIsNone(self.personal(self.b, code))
        self.assertEqual(self.get(self.a, code).status_code, 200)

    def test_layout_sync_only_when_the_saver_is_the_creator(self):
        code = f"interactive-preset-{self.preset.id}"
        # B (not the creator) saves a personal layout hiding "fund": the report is untouched.
        self.client.force_login(self.b)
        self.client.post(
            f"{API}/column-layouts/{code}/",
            data={"column_keys": ["fund", "project_name", "district"], "hidden_keys": ["fund"]},
            content_type="application/json",
        )
        self.assertEqual(self.personal(self.b, code).hidden_keys, ["fund"])
        self.preset.refresh_from_db()
        self.assertEqual(self.preset.columns, ["district", "project_name", "fund"])
        # The creator doing the same changes the report.
        self.client.force_login(self.a)
        self.client.post(
            f"{API}/column-layouts/{code}/",
            data={"column_keys": ["project_name", "district", "fund"], "hidden_keys": ["fund"]},
            content_type="application/json",
        )
        self.preset.refresh_from_db()
        self.assertEqual(self.preset.columns, ["project_name", "district"])
        # A Super User's personal column order is personal too: the report is left alone.
        self.client.force_login(self.su)
        self.client.post(
            f"{API}/column-layouts/{code}/",
            data={"column_keys": ["fund", "district", "project_name"], "hidden_keys": []},
            content_type="application/json",
        )
        self.preset.refresh_from_db()
        self.assertEqual(self.preset.columns, ["project_name", "district"])
        self.assertIsNotNone(self.personal(self.su, code))
