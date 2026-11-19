"""Priority 3: Project View "Save My View" (filters, sort, direction, district)."""

from django.test import TestCase, override_settings

from authentication.models import User
from report_gen.column_layouts import clean_project_view
from report_gen.models import ReportColumnLayout

API = "/api/app/report-gen"

NO_TOOLBAR = override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)

VIEW = {
    "filters": {"facility_type": "HWC||PHC", "block": "Sadar"},
    "sort": "district",
    "dir": "desc",
    "district": "Araria||Banka",
}


def _user(name, role=User.Role.EDITOR, **extra):
    return User.objects.create_user(
        username=name, email=f"{name}@example.com", password="pass12345", role=role, **extra
    )


@NO_TOOLBAR
class ProjectViewApiTests(TestCase):
    def setUp(self):
        self.a = _user("pv-a")
        self.b = _user("pv-b")  # same role as A
        self.reader = _user("pv-reader", User.Role.READER)
        self.admin = _user("pv-admin", User.Role.ADMIN)
        self.blocked = _user("pv-blocked", can_access_reports=False)

    def post(self, user, body, path="project-view/"):
        self.client.force_login(user)
        return self.client.post(f"{API}/{path}", data=body, content_type="application/json")

    def get(self, user):
        self.client.force_login(user)
        return self.client.get(f"{API}/project-view/")

    def row(self, user):
        return ReportColumnLayout.objects.filter(user=user, code="project-master").first()

    # --- saving only on an explicit save -------------------------------------------------
    def test_nothing_is_saved_until_the_login_saves(self):
        self.assertIsNone(self.get(self.a).json()["view"])
        self.assertEqual(ReportColumnLayout.objects.count(), 0)  # reading creates nothing

    def test_save_then_restore(self):
        response = self.post(self.a, VIEW)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["view"], VIEW)
        self.assertEqual(self.get(self.a).json()["view"], VIEW)

    def test_a_later_save_replaces_the_view_without_adding_rows(self):
        self.post(self.a, VIEW)
        self.post(self.a, {**VIEW, "sort": "block", "dir": "asc", "district": ""})
        self.assertEqual(ReportColumnLayout.objects.filter(user=self.a).count(), 1)
        self.assertEqual(self.get(self.a).json()["view"]["sort"], "block")

    def test_a_rejected_save_leaves_the_saved_view_untouched(self):
        self.post(self.a, VIEW)
        for bad in (
            {"filters": {"not_a_column": "x"}},
            {"filters": {"block": 5}},
            {"filters": "x"},
            {"sort": "not_a_column"},
            {"district": 3},
        ):
            self.assertEqual(self.post(self.a, bad).status_code, 400, bad)
        self.assertEqual(self.get(self.a).json()["view"], VIEW)

    def test_search_page_and_highlighted_row_are_never_stored(self):
        self.post(self.a, {**VIEW, "q": "temp search", "page": 4, "sel": 12, "pageInput": 4})
        stored = self.row(self.a).filters
        self.assertEqual(set(stored), {"filters", "sort", "dir", "district"})
        self.assertEqual(self.get(self.a).json()["view"], VIEW)

    def test_direction_is_normalised_and_needs_a_sort(self):
        self.assertEqual(clean_project_view({"sort": "block", "dir": "weird"})["dir"], "asc")
        self.assertEqual(clean_project_view({"dir": "desc"})["dir"], "asc")
        self.assertEqual(clean_project_view({"sort": "block", "dir": "desc"})["dir"], "desc")

    def test_empty_values_are_dropped(self):
        view = clean_project_view({"filters": {"block": "", "facility_type": "HWC"}})
        self.assertEqual(view["filters"], {"facility_type": "HWC"})

    def test_large_real_world_selections_can_be_saved(self):
        # e.g. most of the ~788 agencies picked in one column filter (~18,000 characters)
        agencies = "||".join(f"Agency name number {i:04d}" for i in range(700))
        self.assertGreater(len(agencies), 15000)
        view = {"filters": {"agency": agencies}, "district": "||".join(["Araria"] * 38)}
        response = self.post(self.a, view)
        self.assertEqual(response.status_code, 200, response.content[:200])
        self.assertEqual(self.get(self.a).json()["view"]["filters"]["agency"], agencies)

    def test_oversized_values_are_refused(self):
        self.assertEqual(self.post(self.a, {"filters": {"block": "x" * 20001}}).status_code, 400)
        self.assertEqual(self.post(self.a, {"district": "x" * 20001}).status_code, 400)
        too_big = {key: "x" * 19000 for key in ("block", "agency", "location", "fund")}
        self.assertEqual(self.post(self.a, {"filters": too_big}).status_code, 400)  # total cap
        self.assertEqual(ReportColumnLayout.objects.count(), 0)

    # --- isolation ----------------------------------------------------------------------
    def test_views_are_private_to_each_login(self):
        self.post(self.a, VIEW)
        self.post(self.b, {"filters": {"block": "Other"}})
        self.assertEqual(self.get(self.a).json()["view"], VIEW)
        self.assertEqual(self.get(self.b).json()["view"]["filters"], {"block": "Other"})
        self.assertIsNone(self.get(self.reader).json()["view"])
        self.assertIsNone(self.get(self.admin).json()["view"])

    def test_saving_a_view_never_touches_a_global_row_or_columns(self):
        global_row = ReportColumnLayout.objects.create(
            code="project-master", column_keys=["district", "block"], hidden_keys=["block"]
        )
        mine = ReportColumnLayout.objects.create(
            user=self.a, code="project-master", column_keys=["block", "district"]
        )
        self.post(self.a, VIEW)
        global_row.refresh_from_db()
        mine.refresh_from_db()
        self.assertEqual((global_row.column_keys, global_row.hidden_keys, global_row.filters), (["district", "block"], ["block"], {}))
        self.assertEqual(mine.column_keys, ["block", "district"])  # layout kept
        self.assertEqual(mine.filters, VIEW)
        self.assertEqual(ReportColumnLayout.objects.count(), 2)

    def test_a_row_holding_only_a_view_does_not_hide_the_global_columns(self):
        ReportColumnLayout.objects.create(code="project-master", column_keys=["fund", "district"])
        self.post(self.b, VIEW)  # B has a row now, with no columns
        self.client.force_login(self.b)
        keys = self.client.get(f"{API}/column-layouts/project-master/").json()["column_keys"]
        self.assertEqual(keys[:2], ["sl_no", "fund"])

    # --- reset / clear ------------------------------------------------------------------
    def test_reset_removes_only_my_view(self):
        self.post(self.a, VIEW)
        self.post(self.b, VIEW)
        self.assertEqual(self.post(self.a, {}, "project-view/reset/").status_code, 200)
        self.assertIsNone(self.get(self.a).json()["view"])
        self.assertIsNone(self.row(self.a))  # the row only held the view
        self.assertEqual(self.get(self.b).json()["view"], VIEW)

    def test_reset_keeps_my_column_layout(self):
        ReportColumnLayout.objects.create(
            user=self.a, code="project-master", column_keys=["block", "district"], filters=VIEW
        )
        self.post(self.a, {}, "project-view/reset/")
        row = self.row(self.a)
        self.assertEqual((row.column_keys, row.filters), (["block", "district"], {}))

    def test_saving_an_empty_view_clears_it_and_reset_is_repeatable(self):
        self.post(self.a, VIEW)
        self.assertIsNone(self.post(self.a, {"filters": {}, "sort": "", "district": ""}).json()["view"])
        self.assertIsNone(self.row(self.a))
        self.assertEqual(self.post(self.a, {}, "project-view/reset/").status_code, 200)

    def test_admin_reset_of_a_login_also_removes_its_saved_view(self):
        self.post(self.a, VIEW)
        self.client.force_login(self.admin)
        response = self.client.post(
            f"{API}/column-layouts/project-master/reset/",
            data={"user_id": self.a.id},
            content_type="application/json",
        )
        self.assertEqual(response.json()["deleted"], 1)
        self.assertIsNone(self.get(self.a).json()["view"])

    # --- permissions --------------------------------------------------------------------
    def test_every_role_with_reports_access_can_save_its_own_view(self):
        for user in (self.a, self.reader, self.admin):
            self.assertEqual(self.post(user, VIEW).status_code, 200, user.role)
            self.assertEqual(self.get(user).json()["view"], VIEW)

    def test_login_without_reports_access_is_refused(self):
        self.assertEqual(self.post(self.blocked, VIEW).status_code, 403)
        self.assertEqual(self.get(self.blocked).status_code, 403)
        self.assertEqual(self.post(self.blocked, {}, "project-view/reset/").status_code, 403)
        self.assertEqual(ReportColumnLayout.objects.count(), 0)

    def test_anonymous_is_refused(self):
        self.client.logout()
        response = self.client.post(f"{API}/project-view/", data=VIEW, content_type="application/json")
        self.assertNotEqual(response.status_code, 200)
        self.assertEqual(ReportColumnLayout.objects.count(), 0)

    def test_a_user_id_in_the_body_is_ignored(self):
        self.post(self.a, {**VIEW, "user_id": self.b.id})
        self.assertIsNotNone(self.row(self.a))
        self.assertIsNone(self.row(self.b))


@NO_TOOLBAR
class ProjectViewLayoutTests(TestCase):
    """Column widths and text wrapping saved with "Save My View"."""

    def setUp(self):
        self.a = _user("pvl-a")
        self.client.force_login(self.a)

    def post(self, body):
        return self.client.post(f"{API}/project-view/", data=body, content_type="application/json")

    def get(self):
        return self.client.get(f"{API}/project-view/").json()["view"]

    def test_widths_and_wrap_are_saved_and_restored(self):
        body = {
            **VIEW,
            "widths": {"project_name": 420, "block": 90},
            "wrap_cols": ["project_name"],
        }
        self.assertEqual(self.post(body).status_code, 200)
        view = self.get()
        self.assertEqual(view["widths"], {"project_name": 420, "block": 90})
        self.assertEqual(view["wrap_cols"], ["project_name"])
        self.assertNotIn("wrap_all", view)

    def test_a_view_without_layout_keeps_its_old_shape(self):
        self.post(VIEW)
        self.assertEqual(self.get(), VIEW)

    def test_a_layout_alone_is_a_saveable_view(self):
        self.assertEqual(self.post({"wrap_all": True}).status_code, 200)
        self.assertEqual(self.get()["wrap_all"], True)
        self.assertEqual(self.post({"widths": {"block": 120}}).status_code, 200)
        self.assertEqual(self.get()["widths"], {"block": 120})

    def test_wrap_all_makes_the_column_list_unnecessary(self):
        self.post({"wrap_all": True, "wrap_cols": ["block"]})
        view = self.get()
        self.assertTrue(view["wrap_all"])
        self.assertNotIn("wrap_cols", view)

    def test_bad_layout_values_are_refused_and_nothing_changes(self):
        self.post(VIEW)
        for bad in (
            {"widths": {"not_a_column": 100}},
            {"widths": {"block": "wide"}},
            {"widths": {"block": True}},
            {"widths": {"block": 5}},
            {"widths": {"block": 5000}},
            {"widths": [100]},
            {"wrap_all": "yes"},
            {"wrap_cols": "block"},
            {"wrap_cols": ["not_a_column"]},
            {"wrap_cols": [3]},
        ):
            self.assertEqual(self.post(bad).status_code, 400, bad)
        self.assertEqual(self.get(), VIEW)

    def test_clearing_everything_clears_the_view(self):
        self.post({"widths": {"block": 120}, "wrap_all": True})
        self.assertIsNone(self.post({"widths": {}, "wrap_all": False, "wrap_cols": []}).json()["view"])
        self.assertIsNone(self.get())

    def test_clean_rounds_widths_and_drops_duplicate_wrap_columns(self):
        view = clean_project_view({"widths": {"block": 120.6}, "wrap_cols": ["block", "block"]})
        self.assertEqual(view["widths"], {"block": 121})
        self.assertEqual(view["wrap_cols"], ["block"])
