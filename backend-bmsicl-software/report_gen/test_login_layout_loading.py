"""Phase 2: loading a login's layout (personal → global default → built-in)."""

import io

from django.test import TestCase, override_settings
from openpyxl import load_workbook

from authentication.models import User
from report_gen.column_layouts import (
    _layout_row,
    default_column_pairs,
    resolve_layout_rows,
    saved_hidden_keys,
    saved_keys,
)
from report_gen.interactive import raw_interactive_columns
from report_gen.models import (
    District,
    InteractivePreset,
    Project,
    ReportColumnLayout,
)

API = "/api/app/report-gen"

# Same switch the existing API tests use: the dev debug toolbar breaks test requests.
NO_TOOLBAR = override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)


def _user(name, role=User.Role.EDITOR):
    return User.objects.create_user(
        username=name, email=f"{name}@example.com", password="pass12345", role=role
    )


def _layout(user, code, keys, hidden=None, filters=None):
    return ReportColumnLayout.objects.create(
        user=user,
        code=code,
        column_keys=keys,
        hidden_keys=hidden or [],
        filters=filters or {},
    )


def _default_keys(code):
    return [key for key, _label in default_column_pairs(code)]


def _order(code, *front):
    """A full saved layout, as the editor saves it: ``front`` first, rest in default order."""
    defaults = _default_keys(code)
    rest = [key for key in defaults if key not in front and key != "sl_no"]
    pinned = ["sl_no"] if "sl_no" in defaults else []
    return [*pinned, *front, *rest]


@NO_TOOLBAR
class LayoutLoadingTests(TestCase):
    """Project View layout through the column-layouts API."""

    def setUp(self):
        self.a = _user("load-a")
        self.b = _user("load-b")  # same role as A
        self.c = _user("load-c")  # never saves anything

    def _item(self, user, code="project-master"):
        self.client.force_login(user)
        response = self.client.get(f"{API}/column-layouts/{code}/")
        self.assertEqual(response.status_code, 200)
        return response.json()

    def _listed(self, user, code):
        self.client.force_login(user)
        items = self.client.get(f"{API}/column-layouts/").json()["items"]
        return next(item for item in items if item["code"] == code)

    def test_personal_layout_is_loaded(self):
        _layout(None, "project-master", _order("project-master", "location"))
        _layout(self.a, "project-master", _order("project-master", "fund"))
        keys = self._item(self.a)["column_keys"]
        self.assertEqual(keys[:2], ["sl_no", "fund"])
        # A's own layout wins: the global default's "location first" is not applied.
        self.assertGreater(keys.index("location"), keys.index("district"))

    def test_global_default_is_used_when_login_has_no_layout(self):
        _layout(None, "project-master", _order("project-master", "fund"))
        self.assertEqual(self._item(self.c)["column_keys"][:2], ["sl_no", "fund"])

    def test_built_in_default_when_no_row_exists(self):
        self.assertEqual(
            self._item(self.c)["column_keys"], _default_keys("project-master")
        )

    def test_two_same_role_logins_are_isolated(self):
        _layout(None, "project-master", _order("project-master", "location"))
        _layout(self.a, "project-master", _order("project-master", "fund"))
        _layout(self.b, "project-master", _order("project-master", "ward_no"))
        a = self._item(self.a)["column_keys"]
        b = self._item(self.b)["column_keys"]
        c = self._item(self.c)["column_keys"]
        # C has nothing personal, so it gets the global default, not A's or B's.
        self.assertEqual((a[1], b[1], c[1]), ("fund", "ward_no", "location"))

    def test_list_endpoint_applies_the_same_rule(self):
        _layout(None, "project-master", _order("project-master", "location"))
        _layout(self.a, "project-master", _order("project-master", "fund"))
        a = self._listed(self.a, "project-master")["column_keys"]
        c = self._listed(self.c, "project-master")["column_keys"]
        self.assertEqual((a[1], c[1]), ("fund", "location"))

    def test_row_with_only_filters_falls_back_to_global_columns(self):
        _layout(None, "project-master", _order("project-master", "fund"))
        _layout(self.a, "project-master", [], filters={"sort": "district"})
        self.assertEqual(self._item(self.a)["column_keys"][:2], ["sl_no", "fund"])

    def test_hidden_columns_come_from_the_row_that_supplies_the_order(self):
        _layout(None, "project-master", _order("project-master", "fund"), hidden=["block"])
        _layout(self.a, "project-master", _order("project-master"), hidden=["ward_no"])
        self.assertEqual(self._item(self.a)["hidden_keys"], ["ward_no"])
        self.assertEqual(self._item(self.b)["hidden_keys"], ["block"])

    def test_abs_layout_stays_global(self):
        first, second = [key for key in _default_keys("ABS") if key != "sl_no"][:2]
        _layout(None, "ABS", _order("ABS", second))
        _layout(self.a, "ABS", _order("ABS", first))  # ignored: ABS is not personal
        keys = self._item(self.a, "ABS")["column_keys"]
        self.assertLess(keys.index(second), keys.index(first))

    def test_saved_report_layout_is_personal_to_each_login(self):
        preset = InteractivePreset.objects.create(
            title="Shared report",
            columns=["district", "project_name", "fund"],
            is_global=True,
            created_by=self.c,
        )
        code = f"interactive-preset-{preset.id}"
        _layout(self.a, code, ["fund", "project_name", "district"])
        self.assertEqual(
            self._item(self.a, code)["column_keys"], ["fund", "project_name", "district"]
        )
        self.assertEqual(
            self._item(self.b, code)["column_keys"], ["district", "project_name", "fund"]
        )

    def test_loading_never_changes_rows(self):
        g = _layout(None, "project-master", _order("project-master", "fund"))
        p = _layout(self.a, "project-master", _order("project-master"))
        self._item(self.a)
        self._item(self.b)
        self._listed(self.c, "project-master")
        self.assertEqual(ReportColumnLayout.objects.count(), 2)
        g.refresh_from_db()
        p.refresh_from_db()
        self.assertIsNone(g.user_id)
        self.assertEqual(p.column_keys, _order("project-master"))


class LayoutResolverTests(TestCase):
    """The resolver used outside a request (export/preview helpers, scripts)."""

    def setUp(self):
        self.a = _user("res-a")
        self.b = _user("res-b")

    def test_no_current_user_gets_global_then_built_in(self):
        self.assertEqual(saved_keys("project-master"), [])
        _layout(None, "project-master", ["fund", "district"])
        _layout(self.a, "project-master", ["district", "fund"])
        self.assertEqual(saved_keys("project-master"), ["fund", "district"])

    def test_explicit_user_selects_that_users_row(self):
        _layout(None, "interactive", ["fund", "district"])
        _layout(self.a, "interactive", ["district", "fund"])
        self.assertEqual(_layout_row("interactive", user=self.a).user_id, self.a.id)
        self.assertIsNone(_layout_row("interactive", user=self.b).user_id)

    def test_batch_resolver_matches_single_resolver(self):
        _layout(None, "project-master", ["fund", "district"])
        _layout(None, "interactive", ["fund", "district"])
        _layout(None, "ABS", ["x"])
        _layout(self.a, "project-master", ["district", "fund"])
        _layout(self.a, "ABS", ["y"])
        rows = resolve_layout_rows(self.a)
        for code in ("project-master", "interactive", "ABS"):
            self.assertEqual(rows[code].pk, _layout_row(code, user=self.a).pk, code)
        self.assertEqual(rows["project-master"].user_id, self.a.id)
        self.assertIsNone(rows["interactive"].user_id)
        self.assertIsNone(rows["ABS"].user_id)  # non-personal report: global only

    def test_hidden_keys_use_the_same_row_as_keys(self):
        _layout(None, "project-master", ["fund", "district"], hidden=["block"])
        _layout(self.a, "project-master", [], hidden=["ward_no"])  # no columns saved
        self.assertEqual(_layout_row("project-master", user=self.a).hidden_keys, ["block"])
        self.assertEqual(saved_hidden_keys("project-master"), ["block"])


@NO_TOOLBAR
class InteractiveLayoutPerLoginTests(TestCase):
    """Interactive Report meta, preview and Excel export use the requester's layout."""

    def setUp(self):
        # Admins see every project, so scoping never hides the single test row.
        self.a = _user("int-a", User.Role.ADMIN)
        self.b = _user("int-b", User.Role.ADMIN)
        district = District.objects.create(name_en="Patna")
        Project.objects.create(
            natural_key="int-1", project_name="Layout Test Project", district=district
        )
        labels = {col["key"]: col["label"] for col in raw_interactive_columns()}
        self.label = lambda key: labels[key]
        # A: Fund first and Ward hidden. B: nothing saved, so the global default.
        _layout(None, "interactive", _order("interactive", "district", "project_name", "fund"))
        _layout(
            self.a,
            "interactive",
            _order("interactive", "fund", "project_name", "district"),
            hidden=["ward_no"],
        )

    def _meta_keys(self, user):
        self.client.force_login(user)
        return [col["key"] for col in self.client.get(f"{API}/interactive/").json()["columns"]]

    def _post(self, user, path, columns):
        self.client.force_login(user)
        return self.client.post(
            f"{API}/interactive/{path}/",
            data={"sheet_by": "", "columns": columns},
            content_type="application/json",
        )

    def test_meta_column_order_and_hidden_columns_are_per_login(self):
        a = self._meta_keys(self.a)
        b = self._meta_keys(self.b)
        self.assertEqual(a[:3], ["fund", "project_name", "district"])
        self.assertNotIn("ward_no", a)
        self.assertEqual(b[:3], ["district", "project_name", "fund"])
        self.assertIn("ward_no", b)

    def test_preview_keeps_requested_order_and_drops_only_this_logins_hidden(self):
        requested = ["fund", "district", "ward_no", "project_name"]
        a = self._post(self.a, "preview", requested)
        b = self._post(self.b, "preview", requested)
        self.assertEqual(a.status_code, 200, a.content)
        self.assertEqual(b.status_code, 200, b.content)
        a_keys = [col["key"] for col in a.json()["columns"]]
        b_keys = [col["key"] for col in b.json()["columns"]]
        self.assertEqual(a_keys, ["sl_no", "fund", "district", "project_name"])
        self.assertEqual(b_keys, ["sl_no", "fund", "district", "ward_no", "project_name"])

    def _header_labels(self, response):
        workbook = load_workbook(io.BytesIO(response.content))
        found = []
        for sheet in workbook.worksheets:
            for row in sheet.iter_rows(values_only=True):
                cells = [str(cell) for cell in row if cell is not None]
                if self.label("project_name") in cells and self.label("fund") in cells:
                    found.append(cells)
        self.assertTrue(found, "no header row found in the workbook")
        return found[0]

    def test_excel_export_uses_each_logins_layout(self):
        requested = ["fund", "district", "ward_no", "project_name"]
        a = self._post(self.a, "export", requested)
        b = self._post(self.b, "export", requested)
        self.assertEqual(a.status_code, 200, a.content[:300])
        self.assertEqual(b.status_code, 200, b.content[:300])
        a_header = self._header_labels(a)
        b_header = self._header_labels(b)
        self.assertNotIn(self.label("ward_no"), a_header)
        self.assertIn(self.label("ward_no"), b_header)
        for header in (a_header, b_header):  # requested order is kept for both
            self.assertLess(
                header.index(self.label("fund")), header.index(self.label("district"))
            )
            self.assertLess(
                header.index(self.label("district")),
                header.index(self.label("project_name")),
            )
